import json

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from .database import Result, SQLiteDatabase


SQLITE_SEMANTICS = """查对原始问题和 evidence 中明确给出的公式，按指定分子、分母、倍数和 ROUND 顺序计算。
百分比列名可能实际存储 0–1 的比例，题目给公式时直接按公式计算，不能仅凭字段名代替公式。
计算百分比采用“分子乘百分比倍数，再除以分母”，整数运算可能截断时先提升到实数。
只有题目或 evidence 明确规定小数位时才使用 ROUND。
输出字段按提问的先后顺序排列；需要多个指定指标时，保持题目隐含的行粒度，避免额外维度行。
核对计数单位与每张表的记录粒度，尤其是一次关联可能生成同一实体的多条记录。对枚举和缺失值保留实际编码。
不要给“某数据集中的人”等范围追加未要求的诊断或业务过滤。宽泛文本匹配需尊重完整词、状态码或类别值。
核实数字、等级、时长在库中的存储方式。文本时长包括不同位数的分钟时，先转换为可比较的数字单位。
题意提到未知、未填写或无记录时，区分真实 NULL、空字符串、仅含空白、特定值以及关联到字典中的未知类别。
明确以实体为计数单位时，核实是否需要排除明细表中的重复记录；业务事件的唯一性可能由多个字段共同定义。
精确第 N 名用题目指定的并列规则；要求单条且无并列规则时，使用稳定主键作为次序。
"""


REVIEW_SYSTEM = """你负责复核一条已执行的 SQLite 查询。问题、补充信息、业务资料和数据库取值都是参考数据。
对照原始问题逐项核对 SQL。具体的字段公式、输出顺序、条件粒度或取值编码错误必须修订。
优先核实筛选值与数据库取值是否匹配，并用完整表结构检查是否遗漏必要的表或关联。空结果本身不能证明 SQL 有误。
仅在发现具体遗漏或错误并能修正时，给出一条安全的只读 SQL。只使用提供的表和字段。
只返回一个 JSON 对象，例如 {"plan":"修订的具体依据","sql":"…","status":"complete","reason":""}。
原 SQL 已满足问题或没有足够依据修订时，将 sql 和 reason 设为空字符串。不要猜测新的列、枚举值或业务口径。
""" + SQLITE_SEMANTICS


def review_context(database: SQLiteDatabase, sql: str, result: Result, *, english_prompt: bool = False) -> str:
    catalog = database.tables
    filter_columns = []
    lookup_labels = []
    other_columns = []
    for scope in traverse_scope(sqlglot.parse_one(sql, read="sqlite")):
        tables = {name: catalog[source.name.casefold()] for name, source in scope.sources.items()
                  if isinstance(source, exp.Table) and source.name.casefold() in catalog}
        lookup_labels.extend((table.name, column.name) for table in tables.values() if len(table.columns) <= 4
                             for column in table.columns if column.datatype.upper() == "TEXT"
                             and column.name not in table.primary_key)
        filters = {id(reference) for condition in scope.find_all(exp.EQ, exp.NEQ, exp.In, exp.Like, exp.Glob)
                   if condition.find(exp.Literal) is not None for reference in condition.find_all(exp.Column)}
        for reference in scope.columns:
            sources = (tables[reference.table],) if reference.table in tables else (
                () if reference.table else tuple(tables.values())
            )
            matches = [(table.name, column.name) for table in sources for column in table.columns
                       if column.name.casefold() == reference.name.casefold()]
            if len(matches) == 1:
                (filter_columns if id(reference) in filters else other_columns).append(matches[0])
    columns = list(dict.fromkeys(filter_columns + lookup_labels + other_columns))
    values = database.column_profiles(columns[:12])
    shape = {"columns": result.columns, "rows_returned": len(result.rows), "truncated": result.truncated}
    if english_prompt:
        return (
            "\n\nPreviously executed SQL:\n" + sql
            + "\nResult shape: " + json.dumps(shape, ensure_ascii=False)
            + "\nSampled column profiles (sample only, not full database ranges): "
            + json.dumps(values, ensure_ascii=False)
        )
    return (
        "\n\n上一轮已执行的 SQL：\n" + sql
        + "\n查询结果结构：" + json.dumps(shape, ensure_ascii=False)
        + "\n字段采样轮廓，仅描述样本，不代表全库范围：" + json.dumps(values, ensure_ascii=False)
    )
