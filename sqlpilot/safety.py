import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

from .catalog import Catalog


class QueryError(Exception):
    def __init__(self, code: str, message: str, *, repairable: bool = False):
        super().__init__(message)
        self.code = code
        self.repairable = repairable


_FUNCTIONS = frozenset("""
abs acos acosh age and any any_value array_agg array_length array_size asin asinh atan atan2 atanh avg
bit_and bit_or bit_xor case cast ceil ceiling char char_length character_length chr coalesce concat concat_ws corr cos
cosh count cume_dist current_date current_time current_timestamp date date_add date_diff date_part date_sub
date_trunc dateadd datediff datetime day decode degrees dense_rank div exists exp extract first first_value floor format
glob greatest group_concat hex if ifnull iif instr intdiv json json_array json_array_length json_extract json_group_array
json_group_object json_object json_quote json_type julianday lag last last_value lead least left length levenshtein
like ln log log10 log2 lower lpad ltrim make_date max md5 median min mod month now nth_value ntile nullif
octet_length or overlay percent_rank percentile_cont percentile_disc position pow power printf radians rank regexp_like
regexp_replace regexp_substr replace reverse right round row_number rpad rtrim sign sin sinh soundex split_part sqrt
stddev stddev_pop stddev_samp str_position str_to_date str_to_time strftime string_agg substr substring sum tan tanh
time time_to_str timestamp to_char to_date to_timestamp total trim trunc ts_or_ds_to_date ts_or_ds_to_datetime ts_or_ds_to_timestamp
typeof unicode unixepoch upper variance var_pop var_samp week year
""".split())

# SQLite's native function names differ from some SQLGlot canonical names.
SQLITE_FUNCTIONS = _FUNCTIONS | {"match", "likely", "likelihood", "unlikely", "quote", "unhex"}

_READ_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)
_BLOCKED = (exp.DDL, exp.DML, exp.Command, exp.Into, exp.Lock, exp.Transaction)


def predicate_columns(expression: exp.Expression, scope: Scope,
                      projections: frozenset[tuple[int, str]] = frozenset()) -> set[tuple[str, str]]:
    columns = set()
    for column in expression.find_all(exp.Column):
        source = scope.sources.get(column.table)
        if isinstance(source, exp.Table):
            columns.add((source.name.casefold(), column.name.casefold()))
        elif isinstance(source, Scope) and isinstance(source.expression, exp.Select):
            pointer = (id(source), column.name)
            if pointer in projections:
                continue
            target = next((item for item in source.expression.selects if item.alias_or_name == column.name), None)
            if target is not None:
                columns.update(predicate_columns(target, source, projections | {pointer}))
    return columns


def check_relationships(tree: exp.Expression, catalog: Catalog) -> None:
    unverified = tuple(relation for relation in catalog.relationships if not relation.verified)
    if not unverified:
        return
    for scope in traverse_scope(tree):
        for condition in scope.find_all(exp.EQ, exp.NullSafeEQ):
            clause = condition.find_ancestor(exp.Join, exp.Where, exp.Having, exp.Select)
            if not isinstance(clause, (exp.Join, exp.Where, exp.Having)):
                continue
            left = predicate_columns(condition.this, scope)
            right = predicate_columns(condition.expression, scope)
            for relation in unverified:
                source = (relation.left.casefold(), relation.left_column.casefold())
                target = (relation.right.casefold(), relation.right_column.casefold())
                if (source in left and target in right) or (target in left and source in right):
                    raise QueryError(
                        "unverified_join",
                        f"{relation.left}.{relation.left_column} 与 {relation.right}.{relation.right_column} "
                        "缺少经过验证的编号映射，无法据此关联。",
                        repairable=True,
                    )


def check_sql(sql: str, catalog: Catalog) -> str:
    if not sql or len(sql) > 24_000:
        raise QueryError("blocked", "SQL 为空或超过长度限制。")
    try:
        trees = [tree for tree in sqlglot.parse(sql, read=catalog.dialect) if tree is not None]
    except SqlglotError as error:
        raise QueryError("syntax", "SQL 无法按目标数据库方言解析。", repairable=True) from error
    if len(trees) != 1 or not isinstance(trees[0], _READ_ROOTS):
        raise QueryError("blocked", "仅允许一条 SELECT 或只读集合查询。")
    tree = trees[0]
    if any(isinstance(node, _BLOCKED) for node in tree.walk()):
        raise QueryError("blocked", "查询含有写入、锁定或其他非只读操作。")
    for func in tree.find_all(exp.Func):
        name = (func.name if isinstance(func, exp.Anonymous) else func.sql_name()).lower()
        if name not in _FUNCTIONS or isinstance(func.parent, exp.Dot):
            raise QueryError("blocked", f"查询函数不在允许集合内：{name[:70]}。")
    tables = catalog.table_map()
    scopes = traverse_scope(tree)
    for scope in scopes:
        for source in scope.sources.values():
            if not isinstance(source, exp.Table):
                continue
            if (not isinstance(source.this, exp.Identifier) or source.catalog
                    or source.db.casefold() not in ("", "public" if catalog.dialect == "postgres" else "main")):
                raise QueryError("blocked", "查询包含外部对象或不允许的 schema。")
            if source.name.casefold() not in tables:
                raise QueryError("unknown_table", "查询引用了数据字典中不存在的表。", repairable=True)
    if catalog.hidden_columns:
        source_names = {name.casefold() for scope in scopes for name in scope.sources}
        for join in tree.find_all(exp.Join):
            if join.method == "NATURAL" or any(column.name.casefold() in catalog.hidden_columns
                                              for column in join.args.get("using") or ()):
                raise QueryError("blocked", "联接条件必须显式使用已开放的业务字段。")
        for column in tree.find_all(exp.Column):
            if column.name.casefold() in catalog.hidden_columns:
                raise QueryError("blocked", "查询引用了受限的个人信息字段。")
            if not column.table and column.name.casefold() in source_names:
                raise QueryError("blocked", "请显式选择字段，源表整行不可作为输出。")
        for star in tree.find_all(exp.Star):
            if not isinstance(star.parent, exp.Count):
                raise QueryError(
                    "blocked",
                    "请在主查询、CTE 和子查询中逐一列出所需的开放字段。COUNT(*) 可用于汇总。",
                    repairable=True,
                )
        mapping = {"public": {table.name: {c.name: c.datatype for c in table.columns}
                              for table in catalog.tables}}
        try:
            qualified = qualify(tree.copy(), dialect=catalog.dialect, schema=mapping, db="public",
                                validate_qualify_columns=True, quote_identifiers=False)
        except SqlglotError as error:
            raise QueryError("unknown_column", "查询引用了未知或有歧义的字段。", repairable=True) from error
        check_relationships(qualified, catalog)
    return sql.strip()
