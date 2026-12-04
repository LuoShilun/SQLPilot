import json
import os
import threading
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

from .catalog import Knowledge
from .settings import Settings, WireAPI


LOOPBACK = {"localhost", "127.0.0.1", "::1"}
MODEL_PROFILE_PATTERN = r"^(?:default|[0-9a-f]{32})$"


class ModelConfig(BaseModel):
    model: str = Field(min_length=1, max_length=120)
    intent_model: str = Field(min_length=1, max_length=120)
    base_url: str = Field(max_length=500)
    timeout: float = Field(ge=5, le=180)
    disable_thinking: bool = True
    api_key: str = Field(default="", max_length=4000, repr=False)
    wire_api: WireAPI = "chat_completions"

    @field_validator("base_url")
    @classmethod
    def endpoint(cls, value: str) -> str:
        url = urlsplit(value.strip())
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or not (url.scheme == "https" or (url.scheme == "http" and url.hostname in LOOPBACK))):
            raise ValueError("模型地址须为 HTTPS 或本机 HTTP，且不含账号、密钥或查询参数。")
        return value.strip().rstrip("/")


class ModelProfileConfig(ModelConfig):
    name: str = Field(min_length=1, max_length=80)
    intent_model: str = Field(default="", max_length=120)
    reuse_profile_id: str | None = Field(default=None, pattern=MODEL_PROFILE_PATTERN)

    @field_validator("name", "model", "intent_model", mode="before")
    @classmethod
    def trim_labels(cls, value):
        return value.strip() if isinstance(value, str) else value


class DatabaseConfig(BaseModel):
    host: str = Field(min_length=1, max_length=253, pattern=r"^[^\s,=/]+$")
    port: int = Field(ge=1, le=65535)
    dbname: str = Field(min_length=1, max_length=128)
    user: str = Field(min_length=1, max_length=128)
    password: str = Field(default="", max_length=2000, repr=False)
    sslmode: Literal["verify-ca", "verify-full", "require", "disable"] = "verify-ca"
    sslrootcert: str = Field(default="", max_length=500)
    bird_dir: str = Field(min_length=1, max_length=500)
    demo_dbname: str = Field(default="", max_length=128)


class RagConfig(BaseModel):
    top_k: int = Field(ge=1, le=8)


class DocumentInput(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    text: str = Field(min_length=1, max_length=60_000)
    scope: Literal["insurance", "insurance_demo", "bird", "all"] = "insurance"
    bird_db_id: str = Field(default="", max_length=64, pattern=r"^[a-zA-Z0-9_]*$")

    @model_validator(mode="after")
    def check_bird_scope(self):
        if self.bird_db_id and self.scope != "bird":
            raise ValueError("仅 BIRD 文档可绑定具体数据库。")
        return self

    @field_validator("name", "text")
    @classmethod
    def nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value or "\0" in value:
            raise ValueError("请输入非空文档内容。")
        return value


def chunks(text: str) -> list[str]:
    sections = text.replace("\r\n", "\n").split("\n---\n")
    return [piece for section in sections for piece in chunk_section(section.strip())]


def chunk_section(text: str) -> list[str]:
    result = []
    start = 0
    while start < len(text):
        end = min(start + 840, len(text))
        if end < len(text):
            marker = text.rfind("\n", start + 540, end)
            if marker >= 0:
                end = marker + 1
        result.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - 90
    return result


class Workspace:
    def __init__(self, base: Settings, path: Path):
        self.base = base
        self.path = path
        self.lock = threading.RLock()

    def read(self) -> dict:
        with self.lock:
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data["revision"] = data.get("revision", 0) + 1
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                prefix=".workspace-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def _profiles(self, data: dict) -> dict:
        return data.get("model_profiles") or {"default": {"name": "现有配置", **data.get("model", {})}}

    def active_profile(self, data: dict) -> str:
        return data.get("active_model_profile", "default")

    def settings(self, data: dict, profile_id: str | None = None) -> Settings:
        model = self._profiles(data)[profile_id or self.active_profile(data)]
        values = {
            "model": model.get("model", self.base.model),
            "intent_model": model.get("intent_model", self.base.intent_model),
            "base_url": model.get("base_url", self.base.base_url),
            "api_key": model.get("api_key", self.base.api_key),
            "disable_thinking": model.get("disable_thinking", self.base.disable_thinking),
            "wire_api": model.get("wire_api", "chat_completions" if "base_url" in model else self.base.wire_api),
            "model_timeout": model.get("timeout", self.base.model_timeout),
            "bird_dir": Path(data.get("bird_dir", self.base.bird_dir)),
        }
        return replace(self.base, **values)

    def postgres(self, data: dict, *, demo: bool = False) -> dict:
        params = data["postgres"].copy() if "postgres" in data else self.base.insurance_params()
        if demo:
            name = data.get("demo_dbname")
            if not name or name == params["dbname"]:
                raise ValueError("请配置与保险源库不同的演示数据库。")
            params["dbname"] = name
        return params

    def save_models(self, config: ModelConfig) -> None:
        self.save_model_profile(config, update_active=True)

    def save_model_profile(self, config: ModelConfig, profile_id: str | None = None, *, update_active=False) -> str:
        with self.lock:
            data = self.read()
            profiles = self._profiles(data)
            if update_active:
                profile_id = self.active_profile(data)
            current = self.settings(data, profile_id) if profile_id else None
            name = (config.name if isinstance(config, ModelProfileConfig) else profiles[profile_id]["name"])
            if any(key != profile_id and profile["name"].casefold() == name.casefold()
                   for key, profile in profiles.items()):
                raise ValueError("已有同名模型配置，请使用其他名称。")
            api_key = config.api_key.strip()
            reuse_id = config.reuse_profile_id if isinstance(config, ModelProfileConfig) else None
            if reuse_id and profile_id:
                raise ValueError("仅新增配置时可以复用其他配置的 API 密钥。")
            previous = self.settings(data, reuse_id) if reuse_id else current
            if not api_key and previous and config.base_url == previous.base_url:
                api_key = previous.api_key
            if not api_key and urlsplit(config.base_url).hostname not in LOOPBACK:
                raise ValueError("请填写此接口的 API 密钥。同一地址的已有配置也可用于复用密钥。")
            profile_id = profile_id or uuid4().hex
            profiles[profile_id] = config.model_dump(exclude={"reuse_profile_id"}) | {
                "name": name, "api_key": api_key, "intent_model": config.intent_model or config.model,
            }
            data["model_profiles"] = profiles
            data.pop("model", None)
            self._write(data)
            return profile_id

    def activate_model_profile(self, profile_id: str) -> None:
        with self.lock:
            data = self.read()
            self.settings(data, profile_id)
            data["active_model_profile"] = profile_id
            self._write(data)

    def model_options(self, data: dict) -> list[dict]:
        options = []
        for profile_id, profile in self._profiles(data).items():
            settings = self.settings(data, profile_id)
            options.append({"id": profile_id, "name": profile["name"], "model": settings.model,
                            "intent_model": settings.intent_model, "base_url": settings.base_url,
                            "timeout": settings.model_timeout, "wire_api": settings.wire_api,
                            "disable_thinking": settings.disable_thinking, "has_key": bool(settings.api_key),
                            "configured": settings.model_configured})
        return options

    def save_databases(self, config: DatabaseConfig) -> None:
        with self.lock:
            data = self.read()
            try:
                old = self.postgres(data)
            except (OSError, ValueError):
                old = {}
            params = config.model_dump(exclude={"bird_dir", "demo_dbname"})
            demo_dbname = config.demo_dbname.strip() if "demo_dbname" in config.model_fields_set else data.get("demo_dbname", "")
            if demo_dbname and demo_dbname == params["dbname"]:
                raise ValueError("演示数据库名须与保险源库不同。")
            same_server = all(old.get(field) == params[field] for field in ("host", "port", "user"))
            if not params["password"] and same_server:
                params["password"] = old.get("password", "")
            if not params["password"]:
                raise ValueError("请为这个 PostgreSQL 账号填写密码。")
            if config.sslmode == "disable" and config.host not in LOOPBACK:
                raise ValueError("远程 PostgreSQL 请使用 TLS。")
            if not params["sslrootcert"]:
                params.pop("sslrootcert")
            data["postgres"] = params
            data["bird_dir"] = config.bird_dir
            data["demo_dbname"] = demo_dbname
            self._write(data)

    def public(self) -> dict:
        data = self.read()
        settings = self.settings(data)
        try:
            db = self.postgres(data)
        except (OSError, ValueError):
            db = {}
        return {
            "model": {"model": settings.model, "intent_model": settings.intent_model,
                      "base_url": settings.base_url, "timeout": settings.model_timeout,
                      "wire_api": settings.wire_api,
                      "disable_thinking": settings.disable_thinking, "has_key": bool(settings.api_key)},
            "model_profiles": self.model_options(data),
            "active_model_profile": self.active_profile(data),
            "postgres": {key: db.get(key) for key in ("host", "port", "dbname", "user", "sslmode", "sslrootcert")}
                        | {"has_password": bool(db.get("password"))},
            "bird_dir": str(settings.bird_dir),
            "demo_dbname": data.get("demo_dbname", ""),
            "rag": {"top_k": data.get("rag_top_k", 3), "documents": [
                {key: value for key, value in doc.items() if key != "text"}
                for doc in data.get("documents", [])
            ]},
        }

    def save_rag(self, config: RagConfig) -> None:
        with self.lock:
            data = self.read()
            data["rag_top_k"] = config.top_k
            self._write(data)

    def add_document(self, document: DocumentInput) -> str:
        with self.lock:
            data = self.read()
            docs = data.setdefault("documents", [])
            if len(docs) >= 20:
                raise ValueError("知识库最多保存 20 个文档。")
            id = uuid4().hex
            docs.append(document.model_dump() | {"id": id, "enabled": True, "chunks": len(chunks(document.text))})
            self._write(data)
            return id

    def update_document(self, id: str, enabled: bool | None) -> None:
        with self.lock:
            data = self.read()
            docs = data.get("documents", [])
            for index, document in enumerate(docs):
                if document["id"] == id:
                    if enabled is None:
                        docs.pop(index)
                    else:
                        document["enabled"] = enabled
                    self._write(data)
                    return
            raise KeyError(id)

    def knowledge(self, data: dict, source: str, document_ids: set[str] | None = None,
                  *, db_id: str | None = None) -> tuple[Knowledge, ...]:
        return tuple(
            Knowledge(f"{doc['name']} · 片段 {index}", text, doc["name"], bird_db_id=doc.get("bird_db_id", ""))
            for doc in data.get("documents", [])
            if doc["enabled"] and doc["scope"] in {source, "all"}
            and (document_ids is None or doc["id"] in document_ids)
            and (db_id is None or doc.get("bird_db_id", "") in ("", db_id))
            for index, text in enumerate(chunks(doc["text"]), 1)
        )
