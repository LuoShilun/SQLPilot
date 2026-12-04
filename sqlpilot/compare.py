import argparse
import json
from pathlib import Path

from .benchmark import summarize


def read_records(folder: Path) -> dict[int, dict]:
    path = folder / "predictions.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    records = {row["question_id"]: row for row in rows}
    if len(records) != len(rows):
        raise ValueError(f"Duplicate question ID in {path}")
    return records


def make_comparison(full: Path, baseline: Path, out: Path) -> dict:
    config = json.loads((full / "config.json").read_text(encoding="utf-8"))
    base_config = json.loads((baseline / "config.json").read_text(encoding="utf-8"))
    fields = ("model", "evidence", "question_hash", "query_timeout_s", "pipeline_revision")
    if any(config[key] != base_config[key] for key in fields):
        raise ValueError("Evaluation settings are not comparable.")
    if config["mode"] != "rag" or base_config["mode"] != "baseline":
        raise ValueError("Expected a complete Agent run and a baseline run.")
    all_records = read_records(full)
    base_records = read_records(baseline)
    selected = [all_records[key] for key in base_records]
    both = [(record["correct"], base_records[record["question_id"]]["correct"]) for record in selected]
    result = summarize(selected) | {
        "model": config["model"], "intent_model": config["intent_model"], "evidence": config["evidence"],
        "question_sha256": config["question_hash"], "sample_seed": base_config["seed"],
        "baseline_ex_pct": summarize(list(base_records.values()))["ex_pct"],
        "agent_only_correct": sum(a and not b for a, b in both),
        "baseline_only_correct": sum(b and not a for a, b in both),
        "question_ids": list(base_records),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    return result


if __name__ == "__main__":
    args = argparse.ArgumentParser(description="Compare the same BIRD questions across both configurations.")
    args.add_argument("--full", type=Path, required=True)
    args.add_argument("--baseline", type=Path, required=True)
    args.add_argument("--output", type=Path, required=True)
    options = args.parse_args()
    print(json.dumps(make_comparison(options.full, options.baseline, options.output), indent=2))
