import math
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import psycopg

from .catalog import Catalog, Column, Relationship, Table
from .insurance import (
    DEMO_KNOWLEDGE, HIDDEN_COLUMNS, KNOWLEDGE, RELATIONSHIPS, RELINKED_CUSTOMER_CONSTRAINT,
    RELINKED_DATA_NOTE, RELINKED_KNOWLEDGE, TABLES,
)
from .safety import SQLITE_FUNCTIONS, QueryError, check_sql


@dataclass(frozen=True)
class Result:
    columns: tuple[str, ...]
    rows: list[tuple]
    elapsed_ms: float
    truncated: bool = False


class SQLiteDatabase:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.catalog = self._catalog()
        self.tables = self.catalog.table_map()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=2)
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2_000_000)
        if not connection.execute("SELECT sqlite_compileoption_used('ENABLE_MATH_FUNCTIONS')").fetchone()[0]:
            connection.create_function("floor", 1, lambda x: None if x is None else math.floor(float(x)),
                                       deterministic=True)
        return connection

    def _catalog(self) -> Catalog:
        tables = []
        relationships = []
        with closing(self._connect()) as connection:
            names = connection.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
                "AND substr(name,1,7) <> 'sqlite_' ORDER BY name"
            ).fetchall()
            for (name,) in names:
                info = connection.execute("SELECT name,type,pk FROM pragma_table_info(?)", (name,)).fetchall()
                primary = tuple(column for column, _, pk in sorted(info, key=lambda row: row[2]) if pk)
                tables.append(Table(name, tuple(Column(col, dtype or "BLOB") for col, dtype, _ in info), primary))
                for target, col, ref in connection.execute(
                    'SELECT "table","from","to" FROM pragma_foreign_key_list(?)', (name,)
                ):
                    if ref:
                        relationships.append(Relationship(name, col, target, ref))
        return Catalog("sqlite", tuple(tables), tuple(relationships))

    def _authorize(self, action, arg1, arg2, database, source):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if database == "main" and (arg1 or "").casefold() in self.tables:
                return sqlite3.SQLITE_OK
            if database is None and arg2 == "":
                return sqlite3.SQLITE_OK  # SQLite emits a column-less read for some CTEs.
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").casefold() in SQLITE_FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def column_profiles(self, columns: list[tuple[str, str]]) -> dict[str, dict]:
        profiles = {}
        with closing(self._connect()) as connection:
            connection.set_authorizer(self._authorize)
            deadline = time.perf_counter() + .3
            connection.set_progress_handler(lambda: time.perf_counter() >= deadline, 1000)
            for table, column in columns:
                if time.perf_counter() >= deadline:
                    break
                table_id, column_id = ('"' + name.replace('"', '""') + '"' for name in (table, column))
                try:
                    sample = connection.execute(
                        f"SELECT DISTINCT {column_id} FROM {table_id} WHERE {column_id} IS NOT NULL LIMIT 13"
                    ).fetchall()
                except sqlite3.Error:
                    continue
                sampled = [value for (value,) in sample]
                profile = {}
                if 0 < len(sampled) < 13 and all(
                    isinstance(value, (int, float)) or isinstance(value, str) and len(value) <= 80
                    for value in sampled
                ):
                    profile["values"] = sampled
                else:
                    numbers = [value for value in sampled if isinstance(value, (int, float)) and math.isfinite(value)]
                    if numbers:
                        profile["sample_numeric_range"] = [min(numbers), max(numbers)]
                    markers = {"", "-", "--", "?", "n/a", "none", "unknown", "null", "\\n"}
                    text = [value for value in sampled if isinstance(value, str)]
                    if sentinels := [value for value in text if value.strip().casefold() in markers
                                     or value.strip().casefold().startswith(("no ", "not recorded", "unknown "))]:
                        profile["sample_sentinel_values"] = sentinels
                    if durations := [value for value in text if re.fullmatch(r"\d{1,3}:\d{2}(?:\.\d{1,6})?", value)]:
                        profile["sample_time_text"] = durations[:3]
                    if any("," in value for value in text):
                        profile["sample_contains_commas"] = True
                if profile:
                    profiles[f"{table}.{column}"] = profile
        return profiles

    def explain(self, sql: str) -> list[str]:
        sql = check_sql(sql, self.catalog)
        with closing(self._connect()) as connection:
            connection.set_authorizer(self._authorize)
            try:
                return [row[3] for row in connection.execute("EXPLAIN QUERY PLAN " + sql).fetchmany(16)]
            except sqlite3.Error:
                return []

    def execute(self, sql: str, *, timeout: float = 8, limit: int | None = 100,
                prevalidated: bool = False) -> Result:
        if not prevalidated:
            sql = check_sql(sql, self.catalog)
        with closing(self._connect()) as connection:
            connection.set_authorizer(self._authorize)
            started = time.perf_counter()
            connection.set_progress_handler(lambda: time.perf_counter() - started >= timeout, 1000)
            try:
                cursor = connection.execute(sql)
                columns = tuple(item[0] for item in cursor.description)
                if limit is None:
                    records = []
                    size = 0
                    while batch := cursor.fetchmany(512):
                        records.extend(batch)
                        size += sum(len(v) if isinstance(v, (str, bytes)) else 8 for row in batch for v in row)
                        if len(records) > 120_000 or size > 32_000_000:
                            raise QueryError("resource", "SQLite 完整评测结果超过资源限制。")
                else:
                    records = cursor.fetchmany(limit + 1)
            except sqlite3.Error as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT:
                    raise QueryError("timeout", "SQLite 查询超过时间限制。") from error
                if "authoriz" in str(error).lower() or "prohibited" in str(error).lower():
                    raise QueryError("blocked", "SQLite 执行权限拒绝了该操作。") from error
                if "too big" in str(error).lower():
                    raise QueryError("resource", "SQLite 查询结果超过大小限制。") from error
                raise QueryError("execution", str(error)[:320], repairable=True) from error
            truncated = limit is not None and len(records) > limit
            return Result(columns, records if limit is None else records[:limit],
                          (time.perf_counter() - started) * 1000, truncated)


class InsuranceDatabase:
    def __init__(self, params: dict, demo: bool = False):
        self.params = dict(params)
        self.catalog = self._catalog(demo)

    def _connect(self) -> psycopg.Connection:
        params = self.params | {"connect_timeout": 8, "application_name": "sqlpilot_local"}
        if "sslrootcert" in params:
            cert = Path(params["sslrootcert"])
            if cert.is_absolute() and cert.is_relative_to(Path.cwd()):
                params["sslrootcert"] = str(cert.relative_to(Path.cwd()))
        connection = psycopg.connect(**params)
        connection.read_only = True
        return connection

    def _catalog(self, demo: bool) -> Catalog:
        metadata = """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ANY(%s)
            ORDER BY table_name, ordinal_position
        """
        constraints = """
            SELECT con.contype, con.conname, src.relname, a.attname, dst.relname, b.attname
            FROM pg_catalog.pg_constraint AS con
            JOIN pg_catalog.pg_class AS src ON src.oid = con.conrelid
            JOIN pg_catalog.pg_attribute AS a ON a.attrelid = src.oid AND a.attnum = con.conkey[1]
            LEFT JOIN pg_catalog.pg_class AS dst ON dst.oid = con.confrelid
            LEFT JOIN pg_catalog.pg_attribute AS b ON b.attrelid = dst.oid AND b.attnum = con.confkey[1]
            WHERE con.convalidated AND cardinality(con.conkey) = 1
              AND src.relnamespace = 'public'::regnamespace AND src.relname = ANY(%s)
              AND (con.contype = 'p' OR (con.contype = 'f' AND dst.relnamespace = 'public'::regnamespace
                                        AND dst.relname = ANY(%s)))
            ORDER BY src.relname, a.attname
        """
        grouped: dict[str, list[Column]] = {}
        primary = {}
        relationships = []
        relinked = False
        with self._connect() as connection:
            for name, column, typ in connection.execute(metadata, (list(TABLES),)):
                if column not in HIDDEN_COLUMNS:
                    grouped.setdefault(name, []).append(Column(column, typ))
            for kind, name, source, column, target, referenced in connection.execute(constraints, (list(TABLES), list(TABLES))):
                if column in HIDDEN_COLUMNS or referenced in HIDDEN_COLUMNS:
                    continue
                if kind == "p":
                    primary[source] = (column,)
                else:
                    relationships.append(Relationship(source, column, target, referenced))
                    if name == RELINKED_CUSTOMER_CONSTRAINT:
                        relinked = True
        if set(grouped) != set(TABLES):
            raise ValueError("保险库未能发现预期的七张业务表。")
        tables = tuple(Table(name, tuple(columns), primary.get(name, ())) for name, columns in grouped.items())
        if not demo:
            relationships.extend(relation for relation in RELATIONSHIPS if
                                 Relationship(relation.left, relation.left_column, relation.right, relation.right_column)
                                 not in relationships)
        knowledge = DEMO_KNOWLEDGE if demo else RELINKED_KNOWLEDGE if relinked else KNOWLEDGE
        return Catalog("postgres", tables, tuple(relationships), knowledge, HIDDEN_COLUMNS,
                       RELINKED_DATA_NOTE if relinked and not demo else "")

    def execute(self, sql: str, *, timeout: float = 8, limit: int = 100) -> Result:
        sql = check_sql(sql, self.catalog)
        started = time.perf_counter()
        try:
            with self._connect() as connection:
                connection.execute("SET LOCAL search_path = pg_catalog, public")
                connection.execute("SELECT set_config('statement_timeout', %s, true)", (str(int(timeout * 1000)),))
                connection.execute("SET LOCAL lock_timeout = '2s'")
                with connection.cursor(name=f"sqlpilot_{uuid4().hex}") as cursor:
                    cursor.execute(sql)
                    rows = cursor.fetchmany(limit + 1)
                    columns = tuple(column.name for column in cursor.description)
        except (psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable) as error:
            raise QueryError("timeout", "PostgreSQL 查询超时或被锁阻塞。") from error
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction) as error:
            raise QueryError("blocked", "PostgreSQL 拒绝了该操作。") from error
        except psycopg.OperationalError as error:
            raise QueryError("connection", "无法连接保险数据库。请检查服务器和连接配置。") from error
        except psycopg.Error as error:
            detail = getattr(error.diag, "message_primary", None) or "数据库查询失败。"
            repairable = error.sqlstate is not None and error.sqlstate.startswith(("22", "42"))
            raise QueryError("execution", detail[:320], repairable=repairable) from error
        return Result(columns, rows[:limit], (time.perf_counter() - started) * 1000, len(rows) > limit)
