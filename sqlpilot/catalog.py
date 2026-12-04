from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    name: str
    datatype: str


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    primary_key: tuple[str, ...] = ()


@dataclass(frozen=True)
class Relationship:
    left: str
    left_column: str
    right: str
    right_column: str
    verified: bool = True


@dataclass(frozen=True)
class Knowledge:
    key: str
    text: str
    keywords: str
    tables: tuple[str, ...] = ()
    bird_db_id: str = ""


@dataclass(frozen=True)
class Catalog:
    dialect: str
    tables: tuple[Table, ...]
    relationships: tuple[Relationship, ...] = ()
    knowledge: tuple[Knowledge, ...] = ()
    hidden_columns: frozenset[str] = frozenset()
    data_note: str = ""

    def table_map(self) -> dict[str, Table]:
        return {table.name.casefold(): table for table in self.tables}

    def render(self, chosen: tuple[str, ...]) -> str:
        wanted = set(chosen)
        lines = []
        for table in self.tables:
            if table.name not in wanted:
                continue
            def quoted(identifier: str) -> str:
                return '"' + identifier.replace('"', '""') + '"'

            columns = ", ".join(f"{quoted(column.name)} {column.datatype}" for column in table.columns)
            primary = f" | PK ({', '.join(table.primary_key)})" if table.primary_key else ""
            lines.append(f"{quoted(table.name)} ({columns}){primary}")
        for relation in self.relationships:
            if relation.left in wanted and relation.right in wanted:
                status = "FK" if relation.verified else "概念关联（未经数据验证）"
                lines.append(f"{status}: {relation.left}.{relation.left_column} → "
                             f"{relation.right}.{relation.right_column}")
        return "\n".join(lines)
