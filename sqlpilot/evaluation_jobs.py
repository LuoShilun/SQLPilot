import hashlib
import json
import logging
import threading
import time
from argparse import Namespace
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .benchmark import BenchmarkCancelled, evaluate, read_dataset
from .model import ModelError
from .workspace import MODEL_PROFILE_PATTERN, Workspace


ACTIVE = {"queued", "running", "cancelling"}
log = logging.getLogger(__name__)


class EvaluationRequest(BaseModel):
    mode: Literal["rag", "baseline"] = "rag"
    prompt_language: Literal["zh", "en"] = "zh"
    model: str = Field(default="", max_length=120)
    intent_model: str = Field(default="", max_length=120)
    model_profile_id: str | None = Field(default=None, pattern=MODEL_PROFILE_PATTERN)
    limit: int = Field(default=20, ge=1, le=500)
    seed: int = Field(default=20261123, ge=0, le=2147483647)
    repeats: Literal[0, 3, 5, 10] = 0
    evidence: bool = True
    document_ids: list[str] = Field(default_factory=list, max_length=20)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class EvaluationJobs:
    def __init__(self, folder: Path):
        self.folder = folder
        self.lock = threading.RLock()
        self.active: tuple[dict, threading.Event] | None = None

    def _write(self, run: dict) -> None:
        destination = self.folder / run["id"] / "job.json"
        temp = destination.with_suffix(".tmp")
        temp.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temp.replace(destination)

    def get(self, run_id: str) -> dict:
        with self.lock:
            if self.active and self.active[0]["id"] == run_id:
                return self.active[0].copy()
            path = self.folder / run_id / "job.json"
            run = json.loads(path.read_text(encoding="utf-8"))
            if run["status"] in ACTIVE:
                run["status"] = "interrupted"
                run["message"] = "本地服务已重启。请发起新的评测。"
                self._write(run)
            return run

    def list(self) -> list[dict]:
        folders = sorted(self.folder.glob("*/job.json"), key=lambda path: path.stat().st_mtime_ns, reverse=True)
        return [self.get(path.parent.name) for path in folders[:40]]

    def start(self, request: EvaluationRequest, workspace: Workspace) -> dict:
        data = workspace.read()
        profile_id = request.model_profile_id or workspace.active_profile(data)
        try:
            settings = workspace.settings(data, profile_id)
        except KeyError as error:
            raise ValueError("所选模型配置不存在。") from error
        profile = next(item for item in workspace.model_options(data) if item["id"] == profile_id)
        settings = replace(settings, model=request.model.strip() or settings.model,
                           intent_model=request.intent_model.strip() or settings.intent_model)
        if not settings.model_configured:
            raise ValueError("请在设置页配置模型接口与密钥。")
        eligible = {doc["id"]: doc for doc in data.get("documents", [])
                    if doc["enabled"] and doc["scope"] in {"bird", "all"}}
        selected = set(request.document_ids)
        if selected - eligible.keys():
            raise ValueError("部分所选文档已停用、删除或不适用于 BIRD，请刷新文档列表。")
        if request.mode == "baseline" and selected:
            raise ValueError("请选择完整 Agent 模式以使用 RAG 文档。")
        dataset = settings.bird_dir.resolve()
        rows, question_hash, provenance = read_dataset(dataset)
        if request.limit > len(rows):
            raise ValueError(f"当前数据集只有 {len(rows)} 道题。")
        manifest = [
            {"id": doc["id"], "name": doc["name"], "chunks": doc["chunks"],
             "sha256": hashlib.sha256(doc["text"].encode("utf-8")).hexdigest(),
             "bird_db_id": doc.get("bird_db_id", "")}
            for key, doc in eligible.items() if key in selected
        ]
        docs = workspace.knowledge(data, "bird", selected)
        top_k = data.get("rag_top_k", 3)
        with self.lock:
            if self.active:
                raise RuntimeError("已有评测任务在运行。")
            id = uuid4().hex
            output = self.folder / id
            output.mkdir(parents=True)
            run = {
                "id": id, "status": "queued", "stage": "prepare", "done": 0, "total": request.limit,
                "created_at": now(), "model": settings.model,
                "model_profile": {"id": profile_id, "name": profile["name"], "wire_api": settings.wire_api},
                "intent_model": settings.intent_model if request.mode == "rag" else None,
                "prompt_language": request.prompt_language,
                "mode": request.mode, "seed": request.seed, "repeats": request.repeats, "evidence": request.evidence,
                "dataset_revision": provenance.get("dataset_revision"), "dataset_sha256": question_hash,
                "documents": manifest, "rag_top_k": top_k, "message": "",
            }
            args = Namespace(dataset=dataset, limit=request.limit, seed=request.seed, mode=request.mode,
                             workers=min(6, request.limit), repairs=2, timeout=20, repeats=request.repeats,
                             evidence=request.evidence, output=output)
            cancel = threading.Event()
            self._write(run)
            self.active = (run, cancel)
            worker = threading.Thread(
                target=self._run, args=(run, cancel, args, settings, docs, top_k, manifest), daemon=True,
            )
            try:
                worker.start()
            except RuntimeError:
                self.active = None
                run.update(status="failed", message="无法启动评测任务。")
                self._write(run)
                raise
            return run.copy()

    def _run(self, run, cancel, args, settings, docs, top_k, manifest):
        last_saved = 0.0

        def progress(stage: str, done: int, total: int) -> None:
            nonlocal last_saved
            with self.lock:
                changed_stage = run["stage"] != stage
                if run["status"] != "cancelling":
                    run["status"] = "running"
                run.update(stage=stage, done=done, total=total)
                if changed_stage or done == total or time.monotonic() - last_saved > 1:
                    self._write(run)
                    last_saved = time.monotonic()

        result = {}
        try:
            summary = evaluate(args, settings=settings, documents=docs, document_top_k=top_k,
                               document_manifest=manifest, progress=progress, cancel=cancel, probe=True,
                               english_prompt=run["prompt_language"] == "en")
            result.update(status="completed", summary=summary)
        except BenchmarkCancelled:
            result.update(status="cancelled", message="评测已停止。")
        except ModelError as error:
            prefix = "模型连通性检查失败。" if run["stage"] == "prepare" else ""
            result.update(status="failed", message=prefix + str(error))
        except (OSError, ValueError):
            log.exception("Unable to read BIRD dataset or save benchmark")
            result.update(status="failed", message="无法读取 BIRD 数据集或写入评测文件。")
        except Exception:
            log.exception("BIRD benchmark failed")
            result.update(status="failed", message="评测失败。请检查本机服务日志。")
        finally:
            with self.lock:
                run.update(result, finished_at=now())
                try:
                    self._write(run)
                finally:
                    self.active = None

    def cancel(self, run_id: str) -> dict:
        with self.lock:
            if self.active and self.active[0]["id"] == run_id:
                run, signal = self.active
                signal.set()
                run["status"] = "cancelling"
                run["message"] = "等待已发出的模型请求或 SQL 执行结束。"
                self._write(run)
                return run.copy()
            return self.get(run_id)
