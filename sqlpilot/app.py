import hashlib
import json
import threading
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from queue import Empty, Queue
from typing import Literal
from urllib.parse import urlsplit

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path as PathField, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .database import InsuranceDatabase, SQLiteDatabase
from .benchmark import read_dataset
from .evaluation_jobs import EvaluationJobs, EvaluationRequest
from .model import Model, ModelError
from .pipeline import Pilot
from .settings import Settings
from .workspace import (
    DatabaseConfig, DocumentInput, LOOPBACK, MODEL_PROFILE_PATTERN, ModelConfig, ModelProfileConfig, RagConfig, Workspace,
)


ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
WORKSPACE = Workspace(Settings.load(), ROOT / ".data" / "workspace.json")
EVALUATIONS = EvaluationJobs(ROOT / "reports" / "bird-runs")
GATE = threading.BoundedSemaphore(6)

app = FastAPI(title="SQLPilot", version="1.1.0")
app.mount("/static", StaticFiles(directory=WEB), name="static")


def local_settings(request: Request) -> None:
    origin = request.headers.get("origin")
    if (request.client is None or request.client.host not in LOOPBACK or request.url.hostname not in LOOPBACK
            or (origin and (urlsplit(origin).netloc, urlsplit(origin).scheme) !=
                (request.url.netloc, request.url.scheme))):
        raise HTTPException(403, "此功能只能从同源的本机工作台访问。")


settings_api = APIRouter(prefix="/api/settings", dependencies=[Depends(local_settings)])
evaluation_api = APIRouter(prefix="/api/evaluations", dependencies=[Depends(local_settings)])


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/settings"):
        item = error.errors()[0]
        field = str(item["loc"][-1])
        return JSONResponse({"detail": f"请检查设置字段 {field}。"}, status_code=422)
    return await request_validation_exception_handler(request, error)


QuerySource = Literal["insurance", "insurance_demo", "bird"]


class QueryRequest(BaseModel):
    source: QuerySource = "insurance"
    db_id: str = Field(default="", max_length=64, pattern=r"^[a-zA-Z0-9_]*$")
    question: str = Field(min_length=2, max_length=1300)
    mode: Literal["rag", "baseline"] = "rag"
    prompt_language: Literal["zh", "en"] = "zh"
    use_rag: bool = True
    model_profile_id: str | None = Field(default=None, pattern=MODEL_PROFILE_PATTERN)


def bird_ids(settings: Settings) -> list[str]:
    base = settings.bird_dir / "dev_databases"
    return sorted(folder.name for folder in base.glob("*")
                  if folder.name.replace("_", "").isalnum() and (folder / f"{folder.name}.sqlite").is_file())


@lru_cache(maxsize=16)
def insurance_database(serialized: str, demo: bool = False):
    return InsuranceDatabase(json.loads(serialized), demo=demo)


@lru_cache(maxsize=16)
def sqlite_database(path: Path, mtime: int):
    return SQLiteDatabase(path)


def connect(source: str, db_id: str, data: dict):
    try:
        if source in {"insurance", "insurance_demo"}:
            demo = source == "insurance_demo"
            return insurance_database(json.dumps(WORKSPACE.postgres(data, demo=demo), sort_keys=True), demo)
        settings = WORKSPACE.settings(data)
        if db_id not in bird_ids(settings):
            raise HTTPException(404, "BIRD 数据库不存在。")
        path = settings.bird_dir / "dev_databases" / db_id / f"{db_id}.sqlite"
        return sqlite_database(path.resolve(), path.stat().st_mtime_ns)
    except (OSError, ValueError, psycopg.Error) as error:
        raise HTTPException(503, "数据库连接或配置不可用。请检查本机配置和数据库状态。") from error


def execute_query(request: QueryRequest, on_event=None):
    data = WORKSPACE.read()
    try:
        settings = WORKSPACE.settings(data, request.model_profile_id)
    except KeyError as error:
        raise HTTPException(404, "所选模型配置不存在。") from error
    db = connect(request.source, request.db_id, data)
    model = Model(settings)
    docs = (WORKSPACE.knowledge(data, request.source, db_id=request.db_id)
            if request.mode == "rag" and request.use_rag else ())
    try:
        return Pilot(db, model, docs, data.get("rag_top_k", 3),
                     english_prompt=request.prompt_language == "en").run(
            request.question.strip(), mode=request.mode, limit=100, on_event=on_event,
        )
    finally:
        model.close()


@app.get("/")
def home():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "app.js", "settings.js", "evaluations.js"):
        revision = hashlib.sha256((WEB / name).read_bytes()).hexdigest()[:12]
        page = page.replace(f'/static/{name}"', f'/static/{name}?v={revision}"')
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@app.get("/api/health")
def health():
    data = WORKSPACE.read()
    settings = WORKSPACE.settings(data)
    return {"project": "SQLPilot", "model": settings.model, "intent_model": settings.intent_model,
            "model_configured": settings.model_configured,
            "active_model_profile": WORKSPACE.active_profile(data),
            "model_profiles": [{key: profile[key] for key in ("id", "name", "model", "configured")}
                               for profile in WORKSPACE.model_options(data)],
            "insurance_configured": "postgres" in data or settings.insurance_config.is_file(),
            "insurance_demo_configured": bool(data.get("demo_dbname")),
            "bird_databases": bird_ids(settings)}


@app.get("/api/catalog")
def get_catalog(source: QuerySource = "insurance", db_id: str = ""):
    catalog = connect(source, db_id, WORKSPACE.read()).catalog
    return {"dialect": catalog.dialect, "tables": catalog.tables, "relationships": catalog.relationships,
            "data_note": catalog.data_note}


@app.post("/api/query")
def run_query(request: QueryRequest):
    question = request.question.strip()
    if len(question) < 2:
        raise HTTPException(422, "请输入至少两个字符的问题。")
    if not GATE.acquire(blocking=False):
        raise HTTPException(429, "查询已满，请稍后再试。")
    try:
        outcome = execute_query(request)
    finally:
        GATE.release()
    return jsonable_encoder(outcome.public(), custom_encoder={Decimal: str, bytes: lambda _: "(二进制数据)"})


@app.post("/api/query/stream")
def stream_query(request: QueryRequest):
    question = request.question.strip()
    if len(question) < 2:
        raise HTTPException(422, "请输入至少两个字符的问题。")
    if not GATE.acquire(blocking=False):
        raise HTTPException(429, "查询已满，请稍后再试。")
    messages: Queue = Queue()

    def work():
        try:
            outcome = execute_query(
                request,
                on_event=lambda event: messages.put({"type": "event", "event": event}),
            )
            messages.put({"type": "result", "result": outcome.public()})
        except HTTPException as error:
            messages.put({"type": "error", "message": error.detail})
        except Exception:
            messages.put({"type": "error", "message": "查询处理失败。"})
        finally:
            messages.put(None)
            GATE.release()

    try:
        threading.Thread(target=work, daemon=True).start()
    except Exception:
        GATE.release()
        raise

    def stream():
        while True:
            try:
                item = messages.get(timeout=12)
            except Empty:
                item = {"type": "heartbeat"}
            if item is None:
                break
            encoded = jsonable_encoder(item, custom_encoder={Decimal: str, bytes: lambda _: "(二进制数据)"})
            yield json.dumps(encoded, ensure_ascii=False) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/benchmarks")
def benchmarks():
    base = ROOT / "reports"
    summaries = {}
    for key in ("bird-agent-500", "bird-agent-paired", "bird-agent-baseline"):
        path = base / key / "summary.json"
        if path.is_file():
            summaries[key] = json.loads(path.read_text(encoding="utf-8"))
    return summaries


@settings_api.get("")
def read_settings():
    return WORKSPACE.public()


@settings_api.put("/model")
def save_model(config: ModelConfig):
    try:
        WORKSPACE.save_models(config)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return WORKSPACE.public()


def persist_model_profile(config: ModelProfileConfig, profile_id: str | None = None):
    try:
        saved_id = WORKSPACE.save_model_profile(config, profile_id)
    except KeyError as error:
        raise HTTPException(404, "所选模型配置不存在。") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return WORKSPACE.public() | {"saved_model_profile": saved_id}


@settings_api.post("/models", status_code=201)
def create_model_profile(config: ModelProfileConfig):
    return persist_model_profile(config)


@settings_api.put("/models/{profile_id}")
def edit_model_profile(config: ModelProfileConfig, profile_id: str = PathField(pattern=MODEL_PROFILE_PATTERN)):
    return persist_model_profile(config, profile_id)


@settings_api.post("/models/{profile_id}/activate")
def activate_model_profile(profile_id: str = PathField(pattern=MODEL_PROFILE_PATTERN)):
    try:
        WORKSPACE.activate_model_profile(profile_id)
    except KeyError as error:
        raise HTTPException(404, "所选模型配置不存在。") from error
    return WORKSPACE.public()


def probe_model(settings: Settings):
    model = Model(settings)
    try:
        return {"message": "模型连接成功，" + "、".join(model.probe())}
    except ModelError as error:
        raise HTTPException(422, str(error)) from error
    finally:
        model.close()


@settings_api.post("/models/{profile_id}/test")
def test_model_profile(profile_id: str = PathField(pattern=MODEL_PROFILE_PATTERN)):
    try:
        settings = WORKSPACE.settings(WORKSPACE.read(), profile_id)
    except KeyError as error:
        raise HTTPException(404, "所选模型配置不存在。") from error
    return probe_model(settings)


@settings_api.put("/database")
def save_database(config: DatabaseConfig):
    try:
        WORKSPACE.save_databases(config)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    insurance_database.cache_clear()
    sqlite_database.cache_clear()
    return WORKSPACE.public()


@settings_api.put("/rag")
def save_rag(config: RagConfig):
    WORKSPACE.save_rag(config)
    return WORKSPACE.public()


@settings_api.post("/documents", status_code=201)
def add_document(document: DocumentInput):
    try:
        WORKSPACE.add_document(document)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return WORKSPACE.public()


class DocumentState(BaseModel):
    enabled: bool


@settings_api.patch("/documents/{id}")
def enable_document(id: str, state: DocumentState):
    try:
        WORKSPACE.update_document(id, state.enabled)
    except KeyError as error:
        raise HTTPException(404, "文档不存在。") from error
    return WORKSPACE.public()


@settings_api.delete("/documents/{id}")
def remove_document(id: str):
    try:
        WORKSPACE.update_document(id, None)
    except KeyError as error:
        raise HTTPException(404, "文档不存在。") from error
    return WORKSPACE.public()


@settings_api.post("/test/{component}")
def test_settings(component: Literal["model", "postgres", "demo", "bird"]):
    data = WORKSPACE.read()
    settings = WORKSPACE.settings(data)
    try:
        if component == "model":
            return probe_model(settings)
        if component in {"postgres", "demo"}:
            demo = component == "demo"
            if demo and not data.get("demo_dbname"):
                raise HTTPException(422, "请先保存演示数据库名称。")
            catalog = InsuranceDatabase(WORKSPACE.postgres(data, demo=demo), demo=demo).catalog
            if demo:
                return {"message": f"演示库连接成功，读取到 {len(catalog.tables)} 张表和 {len(catalog.relationships)} 条单列外键。"}
            return {"message": f"PostgreSQL 连接成功，读取到 {len(catalog.tables)} 张业务表。"}
        ids = bird_ids(settings)
        if not ids:
            raise HTTPException(422, "目录中没有找到 BIRD 的 dev_databases/<db_id>/<db_id>.sqlite。")
        connect("bird", ids[0], data)
        return {"message": f"已找到 {len(ids)} 个 SQLite 文件，{ids[0]} 可读取。"}
    except ModelError as error:
        raise HTTPException(422, str(error)) from error
    except (OSError, ValueError, psycopg.Error) as error:
        raise HTTPException(422, "PostgreSQL 连接失败，请检查地址、密码与 TLS 证书。") from error


app.include_router(settings_api)


@evaluation_api.get("/options")
def evaluation_options():
    data = WORKSPACE.read()
    settings = WORKSPACE.settings(data)
    try:
        rows, _, provenance = read_dataset(settings.bird_dir)
        dataset = {"questions": len(rows), "databases": len({row["db_id"] for row in rows}),
                   "revision": provenance.get("dataset_revision")}
    except (OSError, ValueError, KeyError, TypeError):
        dataset = None
    return {
        "model": settings.model, "intent_model": settings.intent_model, "configured": settings.model_configured,
        "model_profiles": WORKSPACE.model_options(data), "active_model_profile": WORKSPACE.active_profile(data),
        "dataset": dataset, "rag_top_k": data.get("rag_top_k", 3),
        "documents": [{key: doc[key] for key in ("id", "name", "chunks")}
                      for doc in data.get("documents", []) if doc["enabled"] and doc["scope"] in {"bird", "all"}],
    }


@evaluation_api.get("/runs")
def evaluation_runs():
    return EVALUATIONS.list()


@evaluation_api.post("/runs", status_code=202)
def start_evaluation(request: EvaluationRequest):
    try:
        return EVALUATIONS.start(request, WORKSPACE)
    except ValueError as error:
        raise HTTPException(422, "请检查评测参数或 BIRD 题目文件。" if isinstance(error, json.JSONDecodeError)
                            else str(error)) from error
    except (OSError, KeyError, TypeError) as error:
        raise HTTPException(422, "无法读取 BIRD 评测数据。请检查设置中的数据集目录。") from error
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from error


@evaluation_api.post("/runs/{run_id}/cancel")
def stop_evaluation(run_id: str = PathField(pattern="^[0-9a-f]{32}$")):
    try:
        return EVALUATIONS.cancel(run_id)
    except FileNotFoundError as error:
        raise HTTPException(404, "评测任务不存在。") from error


@evaluation_api.get("/runs/{run_id}/predictions")
def evaluation_predictions(run_id: str = PathField(pattern="^[0-9a-f]{32}$")):
    try:
        run = EVALUATIONS.get(run_id)
    except FileNotFoundError as error:
        raise HTTPException(404, "评测任务不存在。") from error
    path = EVALUATIONS.folder / run_id / "predictions.jsonl"
    if run["status"] != "completed" or not path.is_file():
        raise HTTPException(409, "完整逐题结果将于评测结束后生成。")
    return FileResponse(path, media_type="application/x-ndjson", filename=f"bird-{run_id[:8]}-predictions.jsonl")


app.include_router(evaluation_api)
