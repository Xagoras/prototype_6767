"""可选 LLM Provider：OpenAI 兼容 chat/completions。

配置来源（优先级从高到低）：
1. 用户在界面中为当前账号保存的配置（数据库 user_llm_settings，按账号隔离）；
2. 环境变量 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL / LLM_TIMEOUT_SEC。

任何来源都未配置时不会发起网络请求；仅在用户显式请求「使用 LLM 增强」时调用。
API Key 只在后端使用，不返回前端、不写入讲评结果。
"""
import os

import httpx

DEFAULT_TIMEOUT = 15.0


def _env_timeout() -> float:
    try:
        timeout = float(os.getenv("LLM_TIMEOUT_SEC", "15") or 15)
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    return timeout if timeout > 0 else DEFAULT_TIMEOUT


def env_settings() -> dict:
    """环境变量中的配置（系统级默认）。"""
    return {
        "base_url": os.getenv("LLM_BASE_URL", "").strip().rstrip("/"),
        "api_key": os.getenv("LLM_API_KEY", "").strip(),
        "model": os.getenv("LLM_MODEL", "").strip(),
        "timeout": _env_timeout(),
        "source": "env",
    }


def resolve_settings(user_settings: dict | None = None) -> dict:
    """合并账号配置与环境变量，返回实际生效的配置。

    - 账号保存了 base_url 与 model 时以账号配置为准（source="user"）；
    - 账号未单独填写 api_key 时沿用环境变量里的 Key；
    - 否则回退环境变量（source="env"），都没有则为 "none"。
    """
    env = env_settings()
    user = user_settings or {}
    user_base = str(user.get("base_url") or "").strip().rstrip("/")
    user_model = str(user.get("model") or "").strip()
    if user_base and user_model:
        try:
            timeout = float(user.get("timeout") or DEFAULT_TIMEOUT)
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT
        return {
            "base_url": user_base,
            "model": user_model,
            "api_key": str(user.get("api_key") or "").strip() or env["api_key"],
            "timeout": timeout if timeout > 0 else DEFAULT_TIMEOUT,
            "source": "user",
        }
    configured = bool(env["base_url"] and env["model"])
    return {**env, "source": "env" if configured else "none"}


def is_configured(settings: dict | None = None) -> bool:
    current = settings if settings is not None else resolve_settings()
    return bool(str(current.get("base_url") or "").strip() and str(current.get("model") or "").strip())


def _settings() -> dict:
    """向后兼容：读取环境变量配置。"""
    return env_settings()


def llm_configured() -> bool:
    return is_configured(env_settings())


def chat_completion(messages: list[dict], timeout: float | None = None, settings: dict | None = None) -> str:
    current = settings if settings is not None else env_settings()
    base_url = str(current.get("base_url") or "").strip().rstrip("/")
    model = str(current.get("model") or "").strip()
    if not (base_url and model):
        raise RuntimeError("LLM 未配置")
    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    headers = {"Content-Type": "application/json"}
    api_key = str(current.get("api_key") or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
    }
    effective_timeout = timeout or current.get("timeout") or DEFAULT_TIMEOUT
    with httpx.Client(timeout=effective_timeout) as client:
        response = client.post(url, headers=headers, json=body)
        response.raise_for_status()
        data = response.json()
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("LLM 返回格式无效") from exc
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM 返回内容为空")
    return content
