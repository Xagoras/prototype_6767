"""账号级 LLM 配置：按用户保存、Key 不回显、讲评按账号配置调用并可回退。"""
import json
import uuid

from app.secure_seed import DOCUMENT
from app.services import argument_commentary, llm_provider


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _clear_env(monkeypatch):
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT_SEC"):
        monkeypatch.delenv(key, raising=False)


def _new_user(client, admin_headers, prefix, roles):
    username = f"{prefix}_{uuid.uuid4().hex[:8]}"
    created = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": username,
        "roles": roles, "review_permit": False,
    })
    assert created.status_code == 201, created.text
    return created.json()["user_id"], username


def _task_with_labelers(client, admin_headers, leader_headers, count=1):
    task = client.post("/api/task", headers=leader_headers, json={
        "name": f"LLM配置测试-{uuid.uuid4().hex[:8]}", "document_content": DOCUMENT,
    }).json()
    task_id = task["task_id"]
    users = [_new_user(client, admin_headers, "llm_labeler", ["labeler"]) for _ in range(count)]
    assigned = client.put(f"/api/task/{task_id}/assign", headers=leader_headers, json={
        "label_user_ids": [user_id for user_id, _ in users], "review_user_ids": [],
    })
    assert assigned.status_code == 200, assigned.text
    return task_id, users


def _commentary_payload():
    first = "依法成立的合同，自成立时生效。"
    second = "被告应按照约定给付劳务报酬。"
    return {
        "propositions": [
            {"text": first, "type_code": "GM", "subtype_code": "GM-L",
             "char_start": DOCUMENT.index(first), "char_end": DOCUMENT.index(first) + len(first)},
            {"text": second, "type_code": "SM",
             "char_start": DOCUMENT.index(second), "char_end": DOCUMENT.index(second) + len(second)},
        ],
        "relations": [{"type": "S", "args": [0, 1]}],
    }


def test_llm_config_defaults_and_validation(client, monkeypatch):
    _clear_env(monkeypatch)
    admin = login(client, "admin")
    _, username = _new_user(client, admin, "llm_default", ["labeler"])
    headers = login(client, username)

    view = client.get("/api/llm/config", headers=headers)
    assert view.status_code == 200, view.text
    assert view.json()["configured"] is False
    assert view.json()["source"] == "none"
    assert view.json()["api_key_set"] is False
    assert view.json()["base_url"] == ""

    bad_url = client.put("/api/llm/config", headers=headers, json={
        "base_url": "ftp://example.com/v1", "model": "m",
    })
    assert bad_url.status_code == 422
    blank_model = client.put("/api/llm/config", headers=headers, json={
        "base_url": "https://example.com/v1", "model": "   ",
    })
    assert blank_model.status_code == 422
    bad_timeout = client.put("/api/llm/config", headers=headers, json={
        "base_url": "https://example.com/v1", "model": "m", "timeout_sec": 1,
    })
    assert bad_timeout.status_code == 422

    saved = client.put("/api/llm/config", headers=headers, json={
        "base_url": "  https://example.com/v1/  ", "model": "  demo-model  ", "timeout_sec": 20,
    })
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["configured"] is True
    assert data["source"] == "user"
    assert data["user_saved"] is True
    assert data["base_url"] == "https://example.com/v1"
    assert data["model"] == "demo-model"
    assert data["timeout_sec"] == 20
    assert "api_key" not in data  # 永不回显 Key


def test_llm_config_is_per_account_and_keeps_key(client, monkeypatch):
    _clear_env(monkeypatch)
    admin = login(client, "admin")
    _, username_a = _new_user(client, admin, "llm_user_a", ["labeler"])
    _, username_b = _new_user(client, admin, "llm_user_b", ["labeler"])
    headers_a, headers_b = login(client, username_a), login(client, username_b)

    saved = client.put("/api/llm/config", headers=headers_a, json={
        "base_url": "http://llm.mock/v1", "model": "model-a", "api_key": "sk-secret-A",
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["api_key_set"] is True
    assert "sk-secret-A" not in saved.text
    view_a = client.get("/api/llm/config", headers=headers_a)
    assert view_a.json()["api_key_set"] is True
    assert "sk-secret-A" not in view_a.text

    # 另一账号看不到 A 的配置
    view_b = client.get("/api/llm/config", headers=headers_b)
    assert view_b.json()["configured"] is False
    assert view_b.json()["user_saved"] is False
    assert view_b.json()["base_url"] == ""

    # 再次保存不传 api_key：保持原有 Key，仅更新模型
    updated = client.put("/api/llm/config", headers=headers_a, json={
        "base_url": "http://llm.mock/v1", "model": "model-a2",
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["model"] == "model-a2"
    assert updated.json()["api_key_set"] is True
    # 显式传空串才清空账号自己的 Key
    cleared = client.put("/api/llm/config", headers=headers_a, json={
        "base_url": "http://llm.mock/v1", "model": "model-a2", "api_key": "",
    })
    assert cleared.json()["api_key_set"] is False

    deleted = client.delete("/api/llm/config", headers=headers_a)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["user_saved"] is False
    assert deleted.json()["source"] == "none"
    assert client.get("/api/llm/config", headers=headers_b).json()["configured"] is False


def test_env_fallback_and_key_inheritance(client, monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("LLM_BASE_URL", "http://env.mock/v1")
    monkeypatch.setenv("LLM_MODEL", "env-model")
    monkeypatch.setenv("LLM_API_KEY", "env-key")
    resolved = llm_provider.resolve_settings({
        "base_url": "http://user.mock/v1", "model": "user-model", "api_key": "", "timeout": 10,
    })
    assert resolved["source"] == "user"
    assert resolved["api_key"] == "env-key"  # 账号没填 Key 时沿用环境变量 Key

    admin = login(client, "admin")
    _, username = _new_user(client, admin, "llm_env", ["labeler"])
    headers = login(client, username)
    view = client.get("/api/llm/config", headers=headers).json()
    assert view["source"] == "env"
    assert view["configured"] is True
    assert view["base_url"] == "http://env.mock/v1"
    assert view["model"] == "env-model"
    assert view["api_key_set"] is True
    assert view["user_saved"] is False

    # 账号保存配置后以账号配置为准（接口地址/模型覆盖环境变量）
    saved = client.put("/api/llm/config", headers=headers, json={
        "base_url": "http://user.mock/v1", "model": "user-model",
    }).json()
    assert saved["source"] == "user"
    assert saved["base_url"] == "http://user.mock/v1"
    assert saved["api_key_set"] is True  # 沿用环境变量 Key


def test_commentary_uses_each_accounts_own_config(client, monkeypatch):
    _clear_env(monkeypatch)
    admin = login(client, "admin")
    leader = login(client, "leader")
    task_id, users = _task_with_labelers(client, admin, leader, count=2)
    headers_a = login(client, users[0][1])
    headers_b = login(client, users[1][1])

    client.put("/api/llm/config", headers=headers_a, json={
        "base_url": "http://llm.mock/v1", "model": "mock-model",
        "api_key": "sk-user-key", "timeout_sec": 18,
    })

    captured = {}

    def fake_chat(messages, timeout=None, settings=None):
        captured["settings"] = settings
        captured["messages"] = messages
        return json.dumps({"sections": [
            {"id": "overview", "title": "模型概览", "items": [{"text": "这是模型生成的讲评。", "refs": [1]}]},
        ]}, ensure_ascii=False)

    monkeypatch.setattr(argument_commentary, "_chat_completion", fake_chat)
    payload = _commentary_payload()

    response = client.post(f"/api/label/task/{task_id}/commentary", headers=headers_a,
                           json={"payload": payload, "use_llm": True})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "llm"
    assert data["llm_used"] is True
    assert data["llm_available"] is True
    assert data["llm_model"] == "mock-model"
    assert data["sections"][0]["title"] == "模型概览"
    assert captured["settings"]["base_url"] == "http://llm.mock/v1"
    assert captured["settings"]["model"] == "mock-model"
    assert captured["settings"]["api_key"] == "sk-user-key"
    assert captured["settings"]["timeout"] == 18.0
    assert captured["settings"]["source"] == "user"

    # 另一个未配置的账号：请求不会发往模型，回退模板并说明未配置
    calls = {"count": 0}

    def should_not_call(*args, **kwargs):
        calls["count"] += 1
        raise AssertionError("未配置账号不应调用模型")

    monkeypatch.setattr(argument_commentary, "_chat_completion", should_not_call)
    other = client.post(f"/api/label/task/{task_id}/commentary", headers=headers_b,
                        json={"payload": payload, "use_llm": True})
    assert other.status_code == 200, other.text
    other_data = other.json()
    assert other_data["mode"] == "template"
    assert other_data["llm_used"] is False
    assert other_data["llm_available"] is False
    assert "尚未配置大模型" in other_data["fallback_reason"]
    assert calls["count"] == 0
