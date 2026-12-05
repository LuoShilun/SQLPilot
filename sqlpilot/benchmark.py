import argparse
import hashlib
import json
import math
import platform
import random
import sqlite3
import statistics
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Event
from typing import Callable

from .catalog import Knowledge
from .database import SQLiteDatabase
from .model import Model
from .pipeline import Pilot
from .safety import QueryError
from .settings import Settings


class BenchmarkCancelled(Exception):
    pass


def check_cancel(cancel: Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise BenchmarkCancelled()


def read_dataset(dataset: Path) -> tuple[list[dict], str, dict]:
    source_bytes = (dataset / "mini_dev_sqlite.jsonl").read_bytes()
    dataset_hash = hashlib.sha256(source_bytes).hexdigest()
    source_path = dataset / "source.json"
    provenance = json.loads(source_path.read_text(encoding="utf-8")) if source_path.is_file() else {}
    if provenance.get("questions_sha256", dataset_hash) != dataset_hash:
        raise ValueError("BIRD 题目文件校验失败。")
    rows = [json.loads(line) for line in source_bytes.decode("utf-8").splitlines() if line.strip()]
    ids = {row["question_id"] for row in rows}
    if not rows or len(ids) != len(rows):
        raise ValueError("BIRD 题目文件为空，或存在重复题号。")
    return rows, dataset_hash, provenance


def sample_rows(rows: list[dict], size: int | None, seed: int) -> list[dict]:
    if size is None or size >= len(rows):
        return rows
    strata = defaultdict(list)
    for row in rows:
        strata[(row["db_id"], row["difficulty"])].append(row)
    rng = random.Random(seed)
    groups = list(strata.values())
    for group in groups:
        rng.shuffle(group)
    portions = [size * len(group) / len(rows) for group in groups]
    quotas = [math.floor(portion) for portion in portions]
    for index in sorted(range(len(groups)), key=lambda i: portions[i] - quotas[i], reverse=True)[:size - sum(quotas)]:
        quotas[index] += 1
    return sorted((item for group, count in zip(groups, quotas) for item in group[:count]),
                  key=lambda item: item["question_id"])


def scores_for_ratio(ratio: float) -> tuple[float, float]:
    if ratio <= 0:
        return 0.0, 0.0
    reward = next(value for threshold, value in [(2, 1.25), (1, 1), (.5, .75), (.25, .5), (0, .25)]
                  if ratio >= threshold)
    return math.sqrt(ratio), math.sqrt(reward)


def time_pair(database: SQLiteDatabase, generated: str, gold: str, repeats: int,
              timeout: float, cancel: Event | None = None) -> float:
    ratios = []
    for trial in range(repeats):
        check_cancel(cancel)
        try:
            if trial % 2:
                reference = database.execute(gold, limit=None, timeout=timeout, prevalidated=True)
                predicted = database.execute(generated, limit=None, timeout=timeout, prevalidated=True)
            else:
                predicted = database.execute(generated, limit=None, timeout=timeout, prevalidated=True)
                reference = database.execute(gold, limit=None, timeout=timeout, prevalidated=True)
        except QueryError:
            return 0.0
        ratios.append(reference.elapsed_ms / max(predicted.elapsed_ms, 1e-6))
    mean = statistics.mean(ratios)
    deviation = statistics.pstdev(ratios)
    inliers = [value for value in ratios if abs(value - mean) <= 3 * deviation]
    return statistics.mean(inliers or ratios)


def summarize(records: list[dict]) -> dict:
    count = len(records)
    usable = [r for r in records if r["status"] == "ok"]
    has_efficiency = all(r["ves"] is not None and r["r_ves"] is not None for r in records)
    return {
        "n": count,
        "correct": sum(r["correct"] for r in records),
        "ex_pct": round(100 * sum(r["correct"] for r in records) / count, 2),
        "ves": round(100 * sum(r["ves"] for r in records) / count, 2) if has_efficiency else None,
        "r_ves": round(100 * sum(r["r_ves"] for r in records) / count, 2) if has_efficiency else None,
        "executed": len(usable),
        "repair_triggered": sum(len(r["attempts"]) > 1 for r in records),
        "repair_correct": sum(len(r["attempts"]) > 1 and r["correct"] for r in records),
        "avg_input_tokens": round(statistics.mean(r["input_tokens"] for r in records), 1),
        "avg_pipeline_ms": round(statistics.mean(r["pipeline_ms"] for r in records), 1),
        "statuses": dict(Counter(r["status"] for r in records)),
    }


def evaluate(args: argparse.Namespace, *, settings: Settings | None = None,
             documents: tuple[Knowledge, ...] = (), document_top_k: int = 3,
             document_manifest: list[dict] | None = None,
             progress: Callable[[str, int, int], None] | None = None,
             cancel: Event | None = None, probe: bool = False,
             question_ids: set[int] | None = None, english_prompt: bool = False) -> dict:
    settings = settings or Settings.load()
    dataset = (args.dataset or settings.bird_dir).resolve()
    dataset_rows, dataset_hash, provenance = read_dataset(dataset)
    if question_ids is None:
        rows = sample_rows(dataset_rows, args.limit, args.seed)
    else:
        rows = [row for row in dataset_rows if row["question_id"] in question_ids]
        if not rows or len(rows) != len(question_ids):
            raise ValueError("指定的 BIRD 题号为空，或包含数据集中不存在的题号。")
    if probe and progress:
        progress("prepare", 0, len(rows))
    check_cancel(cancel)
    databases = {}
    for db_id in sorted({row["db_id"] for row in rows}):
        if not db_id.replace("_", "").isalnum():
            raise ValueError(f"Invalid db_id: {db_id!r}")
        databases[db_id] = SQLiteDatabase(dataset / "dev_databases" / db_id / f"{db_id}.sqlite")
    args.output.mkdir(parents=True, exist_ok=True)
    results = args.output / "predictions.jsonl"
    checkpoint = args.output / "checkpoint.jsonl"
    run_config = {
        "mode": args.mode, "model": settings.model, "evidence": args.evidence,
        "intent_model": settings.intent_model if args.mode == "rag" else None,
        "pipeline_revision": "20261205-agent-v7-query-semantics",
        "repairs": args.repairs, "question_hash": dataset_hash, "seed": args.seed,
        "ids": [row["question_id"] for row in rows], "query_timeout_s": args.timeout,
    }
    if document_manifest is not None:
        run_config["rag_documents"] = document_manifest
        run_config["rag_top_k"] = document_top_k
    if english_prompt:
        run_config["prompt_language"] = "en"
    config_path = args.output / "config.json"
    if config_path.is_file() and json.loads(config_path.read_text(encoding="utf-8")) != run_config:
        raise ValueError("Existing checkpoint settings differ. Use a new output directory.")
    config_path.write_text(json.dumps(run_config, indent=2) + "\n", encoding="utf-8")
    cached = {}
    if checkpoint.is_file():
        for line in checkpoint.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["status"] != "model_error":
                cached[record["question_id"]] = record

    def infer(row: dict) -> dict:
        check_cancel(cancel)
        if row["question_id"] in cached:
            return cached[row["question_id"]]
        outcome = engines[row["db_id"]].run(row["question"],
                                            evidence=row["evidence"] if args.evidence else "",
                                            mode=args.mode, repairs=args.repairs,
                                            limit=None, timeout=args.timeout)
        correct = False
        status = outcome.status
        message = outcome.message
        if outcome.status == "ok" and outcome.result is not None:
            try:
                gold = databases[row["db_id"]].execute(row["SQL"], limit=None, timeout=args.timeout,
                                                       prevalidated=True)
                correct = set(outcome.result.rows) == set(gold.rows)
            except QueryError as error:
                status, message = "reference_error", str(error)
        return {
            "question_id": row["question_id"], "db_id": row["db_id"], "difficulty": row["difficulty"],
            "model": outcome.model, "status": status, "message": message, "correct": correct,
            "intent_model": outcome.intent.model if outcome.intent else None,
            "intent_fallback": any(event["stage"] == "intent" and event["state"] == "fallback"
                                   for event in outcome.events),
            "pipeline_ms": round(outcome.elapsed_ms, 2), "input_tokens": outcome.input_tokens,
            "output_tokens": outcome.output_tokens, "linked_tables": outcome.tables,
            "bridge_tables": outcome.bridges, "attempts": [vars(a) for a in outcome.attempts],
            "retrieved_sources": [note["key"] for note in outcome.knowledge],
        }

    model = Model(settings)
    try:
        if probe:
            model.probe(include_intent=args.mode == "rag")
        check_cancel(cancel)
        engines = {db_id: Pilot(database, model, tuple(doc for doc in documents if doc.bird_db_id in ("", db_id)),
                                 document_top_k, english_prompt=english_prompt)
                   for db_id, database in databases.items()}
        records = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool, checkpoint.open("a", encoding="utf-8") as out:
            if progress:
                progress("evaluate", 0, len(rows))
            for offset in range(0, len(rows), 2 * args.workers):
                batch = rows[offset:offset + 2 * args.workers]
                for item in pool.map(infer, batch):
                    check_cancel(cancel)
                    records.append(item)
                    if item["question_id"] not in cached:
                        out.write(json.dumps(item, ensure_ascii=False) + "\n")
                        out.flush()
                    index = len(records)
                    if progress:
                        progress("evaluate", index, len(rows))
                    elif index % 25 == 0 or index == len(rows):
                        print(f"{args.mode} EX {index}/{len(rows)}", flush=True)
    finally:
        model.close()
    if args.repeats and progress:
        progress("timing", 0, len(rows))
    for index, (row, item) in enumerate(zip(rows, records), start=1):
        check_cancel(cancel)
        item["ves"] = None
        item["r_ves"] = None
        if args.repeats:
            ratio = time_pair(databases[row["db_id"]], item["attempts"][-1]["sql"],
                              row["SQL"], args.repeats, args.timeout, cancel) if item["correct"] else 0.0
            item["timing_ratio"] = ratio
            item["ves"], item["r_ves"] = scores_for_ratio(ratio)
            if progress:
                progress("timing", index, len(rows))
            elif index % 50 == 0 or index == len(rows):
                print(f"{args.mode} timing {index}/{len(rows)}", flush=True)
    results.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records), encoding="utf-8")
    summary = summarize(records) | {
        "mode": args.mode, "model": settings.model, "evidence": args.evidence,
        "prompt_language": "en" if english_prompt else "zh",
        "intent_model": settings.intent_model if args.mode == "rag" else None,
        "timing_repeats": args.repeats, "sample_seed": args.seed, "dataset_sha256": dataset_hash,
        "dataset_revision": provenance.get("dataset_revision"), "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version, "platform": platform.platform(),
        "evaluated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "by_difficulty": {label: summarize([r for r in records if r["difficulty"] == label])
                          for label in sorted({r["difficulty"] for r in records})},
    }
    if document_manifest is not None:
        summary["rag_documents"] = document_manifest
        summary["rag_top_k"] = document_top_k
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Text-to-SQL evaluation on BIRD Mini-Dev SQLite.")
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--mode", choices=("baseline", "rag"), default="rag")
    parser.add_argument("--prompt-language", choices=("zh", "en"), default="zh")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--seed", type=int, default=20261123)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--repairs", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=8)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--evidence", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (args.limit is not None and args.limit < 1) or not (1 <= args.workers <= 32) or not (0 <= args.repairs <= 3) or args.repeats < 0 or args.timeout <= 0:
        parser.error("limits must be positive, workers must be 1–32, and repairs must be 0–3")
    print(json.dumps(evaluate(args, english_prompt=args.prompt_language == "en"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
