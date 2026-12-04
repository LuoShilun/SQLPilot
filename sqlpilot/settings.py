import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit


WireAPI = Literal["chat_completions", "responses"]


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        key = key.strip()
        if sep and key.isidentifier() and value.strip():
            os.environ.setdefault(key, value.strip().strip("'").strip('"'))


@dataclass(frozen=True)
class Settings:
    model: str
    base_url: str
    api_key: str = field(repr=False)
    model_timeout: float
    insurance_config: Path
    bird_dir: Path
    disable_thinking: bool = True
    intent_model: str = "qwen-flash"
    wire_api: WireAPI = "chat_completions"

    @property
    def model_configured(self) -> bool:
        return bool(self.api_key) or urlsplit(self.base_url).hostname in {"localhost", "127.0.0.1", "::1"}

    @classmethod
    def load(cls) -> "Settings":
        _load_env_file(Path(".env"))
        base = os.getenv("SQLPILOT_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        dashscope = "dashscope" in base or "maas.aliyuncs.com" in base
        provider_key = os.getenv("DASHSCOPE_API_KEY") if dashscope else os.getenv("OPENAI_API_KEY")
        wire_api = os.getenv("SQLPILOT_WIRE_API", "chat_completions")
        if wire_api not in {"chat_completions", "responses"}:
            raise ValueError("SQLPILOT_WIRE_API 须为 chat_completions 或 responses。")
        return cls(
            model=os.getenv("SQLPILOT_MODEL", "qwen-plus"),
            base_url=base.rstrip("/"),
            api_key=os.getenv("SQLPILOT_API_KEY") or provider_key or "",
            model_timeout=float(os.getenv("SQLPILOT_MODEL_TIMEOUT", "40")),
            insurance_config=Path(os.getenv("SQLPILOT_INSURANCE_CONFIG", ".data/insurance.json")),
            bird_dir=Path(os.getenv("SQLPILOT_BIRD_DIR", ".data/bird-mini-dev")),
            disable_thinking=dashscope and os.getenv("SQLPILOT_ENABLE_THINKING", "0") != "1",
            intent_model=os.getenv("SQLPILOT_INTENT_MODEL", "qwen-flash"),
            wire_api=wire_api,
        )

    def insurance_params(self) -> dict:
        try:
            params = json.loads(self.insurance_config.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise ValueError("缺少保险库连接配置。请检查 SQLPILOT_INSURANCE_CONFIG。") from error
        if not isinstance(params, dict) or not {"host", "dbname", "user", "password"} <= params.keys():
            raise ValueError("保险库配置需包含 host、dbname、user 和 password。")
        return params
