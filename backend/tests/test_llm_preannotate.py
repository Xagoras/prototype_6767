"""大模型预标注：输出规范化（原文定位/标签校验/关系重映射）与接口回退。"""
import json
import uuid

from app.secure_seed import DOCUMENT
from app.services import llm_provider, llm_preannotate


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _clear_env(monkeypatch):
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT_SEC"):
        monkeypatch.delenv(key, raising=False)


def _task_with_labeler(client, admin_headers, leader_headers):
    username = f"pre_labeler_{uuid.uuid4().hex[:8]}"
    created = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": username,
        "roles": ["labeler"], "review_permit": False,
    })
    assert created.status_code == 201, created.text
    task = client.post("/api/task", headers=leader_headers, json={
        "name": f"大模型预标注-{uuid.uuid4().hex[:8]}", "document_content": DOCUMENT,
    }).json()
    task_id = task["task_id"]
    assigned = client.put(f"/api/task/{task_id}/assign", headers=leader_headers, json={
        "label_user_ids": [created.json()["user_id"]], "review_user_ids": [],
    })
    assert assigned.status_code == 200, assigned.text
    return task_id, login(client, username)


def test_normalize_llm_suggestions_offsets_labels_and_relations():
    raw = {
        "elements": [
            {"text": "被告应按照约定给付劳务报酬。", "type_code": "SM", "subtype_code": "SM-C",
             "confidence": "high", "reason": "个别规范判断"},
            {"text": "依法成立的合同，自成立时生效。", "type_code": "GM", "subtype_code": "GM-L 法律条文",
             "confidence": "high", "reason": "法条"},
            {"text": "原文中不存在的句子。", "type_code": "SF"},
            {"text": "原告已依约提供劳务", "type_code": "SF", "confidence": "高"},
            {"text": "当事人应当按照约定全面履行自己的义务。", "type_code": "GM", "reason": "无二级标签"},
            {"text": "依法成立的合同，自成立时生效。", "type_code": "SF"},
            {"text": "本院认为，", "type_code": "ZZ"},
        ],
        "relations": [
            {"type": "S", "from_index": 3, "to_index": 0, "confidence": "high", "reason": "因此"},
            {"type": "S", "from_index": 2, "to_index": 4},
            {"type": "S", "from_index": 0, "to_index": 0},
            {"type": "A", "from_index": 0, "to_index": 0},
            {"type": "A", "from_index": 0, "to_index": 3, "confidence": "中"},
            {"type": "X", "from_index": 0, "to_index": 3},
            {"type": "S", "from_index": 3, "to_index": 0},
            {"type": "S", "from_index": 1, "to_index": 3, "confidence": "高", "reason": ""},
        ],
    }
    result = llm_preannotate.normalize_llm_suggestions(DOCUMENT, raw)
    assert result["engine"] == "llm"
    elements = result["elements"]
    assert [item["text"] for item in elements] == [
        "依法成立的合同，自成立时生效。",
        "当事人应当按照约定全面履行自己的义务。",
        "原告已依约提供劳务",
        "被告应按照约定给付劳务报酬。",
    ]
    for item in elements:
        assert DOCUMENT[item["char_start"]:item["char_end"]] == item["text"]
    assert elements[0]["subtype_code"] == "GM-L"        # "GM-L 法律条文" 归一化
    assert elements[1]["subtype_code"] == "GM-O"        # GM 缺失二级标签时归为其他规范判断
    assert "subtype_code" not in elements[2]
    assert elements[2]["confidence"] == "high"          # "高" -> high
    assert elements[3]["type_code"] == "SM" and elements[3]["subtype_code"] == "SM-C"
    assert elements[1]["confidence"] == "medium"        # 缺省置信度

    # 模型按下标 0=被告、1=依法成立、3=原告、4=当事人 给出；排序后：0=依法成立,1=当事人,2=原告,3=被告
    relations = result["relations"]
    assert [(r["type"], r["from_index"], r["to_index"]) for r in relations] == [
        ("S", 2, 3), ("A", 3, 2), ("S", 0, 2),
    ]
    assert relations[1]["confidence"] == "medium"       # "中" -> medium
    assert relations[2]["confidence"] == "high"
    assert relations[2]["reason"] == "大模型建议，请人工确认"


def test_normalize_rejects_unlocatable_or_invalid_output():
    for bad in ([], {"elements": []}, {"elements": [{"text": "不存在的文本", "type_code": "SF"}]},
                {"elements": [{"text": "本院认为，", "type_code": "ZZ"}]}):
        try:
            llm_preannotate.normalize_llm_suggestions(DOCUMENT, bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应拒绝无效输出: {bad!r}")


def test_suggest_with_llm_uses_given_settings(monkeypatch):
    captured = {}

    def fake_chat(messages, timeout=None, settings=None):
        captured["messages"] = messages
        captured["settings"] = settings
        return "```json\n" + json.dumps({"elements": [
            {"text": "本院认为，", "type_code": "Non-O", "confidence": "high", "reason": "导语"},
        ], "relations": []}, ensure_ascii=False) + "\n```"

    monkeypatch.setattr(llm_provider, "chat_completion", fake_chat)
    settings = {"base_url": "http://mock/v1", "model": "mock-pre", "api_key": "sk-x",
                "timeout": 20.0, "source": "user"}
    result = llm_preannotate.suggest_with_llm(DOCUMENT, settings)
    assert result["engine"] == "llm"
    assert result["llm_model"] == "mock-pre"
    assert result["elements"][0]["text"] == "本院认为，"
    assert result["elements"][0]["char_start"] == 0
    assert captured["settings"]["base_url"] == "http://mock/v1"
    assert "标签体系" in captured["messages"][0]["content"]
    assert DOCUMENT[:20] in captured["messages"][1]["content"]


def test_suggestions_endpoint_llm_and_fallback(client, monkeypatch):
    _clear_env(monkeypatch)
    admin = login(client, "admin")
    leader = login(client, "leader")
    task_id, headers = _task_with_labeler(client, admin, leader)
    url = f"/api/label/task/{task_id}/suggestions"

    # 1) 默认（规则引擎）
    rules = client.get(url, headers=headers)
    assert rules.status_code == 200, rules.text
    assert rules.json()["engine"] == "rules"
    assert rules.json()["elements"]

    # 2) 未配置账号：use_llm=true 也回退规则引擎，不调用模型
    calls = {"count": 0}

    def should_not_call(*args, **kwargs):
        calls["count"] += 1
        raise AssertionError("未配置账号不应调用模型")

    monkeypatch.setattr(llm_provider, "chat_completion", should_not_call)
    fallback = client.get(url, headers=headers, params={"use_llm": "true"}).json()
    assert fallback["engine"] == "rules"
    assert "尚未配置大模型" in fallback["fallback_reason"]
    assert calls["count"] == 0

    # 3) 保存账号配置后使用大模型
    saved = client.put("/api/llm/config", headers=headers, json={
        "base_url": "http://mock.local/v1", "model": "mock-pre", "api_key": "sk-account",
    })
    assert saved.status_code == 200, saved.text

    captured = {}

    def fake_chat(messages, timeout=None, settings=None):
        captured["settings"] = settings
        return json.dumps({"elements": [
            {"text": "本院认为，", "type_code": "Non-O", "confidence": "high", "reason": "导语"},
            {"text": "依法成立的合同，自成立时生效。", "type_code": "GM", "subtype_code": "GM-L",
             "confidence": "high", "reason": "法律条文"},
        ], "relations": [{"type": "S", "from_index": 0, "to_index": 1, "confidence": "medium", "reason": "支持"}]},
            ensure_ascii=False)

    monkeypatch.setattr(llm_provider, "chat_completion", fake_chat)
    llm_result = client.get(url, headers=headers, params={"use_llm": "true"})
    assert llm_result.status_code == 200, llm_result.text
    data = llm_result.json()
    assert data["engine"] == "llm"
    assert data["llm_model"] == "mock-pre"
    assert [e["text"] for e in data["elements"]] == ["本院认为，", "依法成立的合同，自成立时生效。"]
    assert data["relations"][0]["from_index"] == 0 and data["relations"][0]["to_index"] == 1
    assert captured["settings"]["base_url"] == "http://mock.local/v1"
    assert captured["settings"]["api_key"] == "sk-account"
    # 不带 use_llm 时仍是规则引擎
    assert client.get(url, headers=headers).json()["engine"] == "rules"

    # 4) 大模型调用失败：自动回退规则引擎并给出原因
    def boom(*args, **kwargs):
        raise RuntimeError("timeout")

    monkeypatch.setattr(llm_provider, "chat_completion", boom)
    failed = client.get(url, headers=headers, params={"use_llm": "true"}).json()
    assert failed["engine"] == "rules"
    assert failed["elements"]
    assert "回退规则引擎" in failed["fallback_reason"] and "timeout" in failed["fallback_reason"]

    # 5) 返回非 JSON：同样回退
    monkeypatch.setattr(llm_provider, "chat_completion", lambda *a, **k: "不是 JSON")
    bad = client.get(url, headers=headers, params={"use_llm": "true"}).json()
    assert bad["engine"] == "rules"
    assert "回退规则引擎" in bad["fallback_reason"]
