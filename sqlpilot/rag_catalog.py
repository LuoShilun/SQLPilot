"""Export database dictionaries from SQLPilot's read-only catalogs."""

import argparse
from pathlib import Path

from .app import WORKSPACE, bird_ids, connect
from .catalog import Catalog


BIRD_TERMS = {
    "california_schools": "School directory and status: schools. SAT reporting: satscores. Free or reduced-price meal reporting (FRPM): frpm.",
    "card_games": "Card printing and attributes: cards. Sets or editions: sets. Format legality: legalities. Rules clarifications: rulings. Localized card data: foreign_data.",
    "codebase_community": "Questions and answers: posts. Community members: users. Votes, badges and comments have separate tables. Edits and cross-references belong to postHistory and postLinks.",
    "debit_card_specializing": "Card purchase records: transactions_1k. Merchant stations: gasstations. Product categories: products. Customer records: customers. Month-level records: yearmonth.",
    "european_football_2": "Fixtures and scores: Match. Clubs: Team. Football players: Player. Attribute snapshots: Player_Attributes and Team_Attributes. Competition and country: League and Country.",
    "financial": "Accounts: account. People: client. Account-to-client roles: disp. Transactions: trans. Standing orders, loans and issued cards each have separate tables.",
    "formula_1": "Grand Prix events: races. Tracks: circuits. Race finish and points: results. Starting order: qualifying. Championship points tables: driverStandings and constructorStandings. Timing: lapTimes and pitStops.",
    "student_club": "Members: member. Events: event. Participation records: attendance. Budgets, expenses and income have separate tables and distinct reporting grains.",
    "superhero": "Hero identity and categories: superhero. Many-to-many powers: hero_power and superpower. Attribute scores: hero_attribute and attribute. Names for publishers, races and alignments use separate lookup tables.",
    "thrombosis_prediction": "Patient demographics, laboratory records and examination records have separate tables. Use their declared patient keys and keep the visit or test grain when aggregating.",
    "toxicology": "Compounds: molecule. Atoms within compounds: atom. Bond metadata: bond. Atom-to-bond connectivity: connected. Element vocabulary: element.",
}


def render_database(identifier: str, catalog: Catalog, terms: str = "") -> str:
    sections = [f"# {identifier} 数据库字典",
                "来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。"]
    if catalog.data_note:
        sections.append(catalog.data_note)
    if terms:
        sections.extend(["## Domain vocabulary", terms])
    for table in catalog.tables:
        fields = ", ".join(f"{column.name} ({column.datatype})" for column in table.columns)
        sections.extend([f"## {table.name}", f"字段：{fields}。"])
        if table.primary_key:
            sections.append("主键：" + ", ".join(table.primary_key) + "。")
        related = [link for link in catalog.relationships if table.name == link.left]
        for link in related:
            status = "已验证外键" if link.verified else "概念关联，未验证，不可作为联接依据"
            sections.append(f"{link.left}.{link.left_column} → {link.right}.{link.right_column}（{status}）。")
    for item in catalog.knowledge:
        sections.extend([f"## {item.key}", item.text])
    return "\n\n".join(sections) + "\n"


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=Path("docs/rag"))
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    data = WORKSPACE.read()
    settings = WORKSPACE.settings(data)
    sources = [("insurance", ""), ("insurance_demo", "")] if data.get("demo_dbname") else [("insurance", "")]
    sources.extend(("bird", db_id) for db_id in bird_ids(settings))
    for source, db_id in sources:
        name = f"bird-{db_id}" if db_id else source
        catalog = connect(source, db_id, data).catalog
        target = args.output / f"{name}.md"
        target.write_text(render_database(db_id or source, catalog, BIRD_TERMS.get(db_id, "")), encoding="utf-8")
        print(f"{target}: {len(catalog.tables)} tables")


if __name__ == "__main__":
    main()
