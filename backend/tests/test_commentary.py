"""AI 论证讲评：离线模板 + 可选 LLM 回退。"""
import json
from app.secure_seed import DOCUMENT
from app.services import argument_commentary
from app.services.argument_commentary import build_template_commentary, generate_commentary


def _props(*codes):
    return [{"text": f"要素{i + 1}", "type_code": code, "char_start": i, "char_end": i + 1}
            for i, code in enumerate(codes)]


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _all_text(result) -> str:
    return "\n".join(item["text"] for section in result["sections"] for item in section["items"])


def _all_refs(result) -> list[int]:
    return [ref for section in result["sections"] for item in section["items"] for ref in item["refs"]]


def test_joint_support_template_explains_missing_premise():
    payload = {
        "propositions": _props("SF", "SF", "SM"),
        "relations": [{"type": "S", "args": [{"type": "J", "args": [0, 1]}, 2]}],
    }
    result = build_template_commentary(payload)
    assert result["mode"] == "template"
    assert result["llm_used"] is False
    assert {section["id"] for section in result["sections"]} >= {
        "overview", "chains", "critical", "suggestions", "guide_tip"}
    text = _all_text(result)
    assert "缺一不可" in text
    assert "关键前提" in text
    assert 3 in _all_refs(result)
    assert result["disclaimer"]


def test_independent_support_template_mentions_substitution():
    payload = {
        "propositions": _props("SF", "SF", "SM"),
        "relations": [{"type": "S", "args": [0, 2]}, {"type": "S", "args": [1, 2]}],
    }
    result = build_template_commentary(payload)
    text = _all_text(result)
    assert "独立支持" in text
    assert "可替代" in text


def test_unsupported_conclusion_gets_suggestion_with_refs():
    payload = {"propositions": _props("SM"), "relations": []}
    result = build_template_commentary(payload)
    suggestions = next(section for section in result["sections"] if section["id"] == "suggestions")
    assert any("P1" in item["text"] and "支持" in item["text"] for item in suggestions["items"])
    assert any(item["refs"] == [1] for item in suggestions["items"])


def test_empty_payload_is_safe():
    result = build_template_commentary({"propositions": [], "relations": []})
    assert result["sections"]
    assert result["disclaimer"]


def test_llm_not_configured_falls_back_to_template(monkeypatch):
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    payload = {
        "propositions": _props("SF", "SM"),
        "relations": [{"type": "S", "args": [0, 1]}],
    }
    result = generate_commentary(payload, use_llm=True)
    assert result["mode"] == "template"
    assert result["llm_used"] is False
    assert result["llm_available"] is False


def test_llm_failure_falls_back_to_template(monkeypatch):
    monkeypatch.setattr(argument_commentary, "_llm_configured", lambda: True)

    def boom(*args, **kwargs):
        raise RuntimeError("timeout")

    monkeypatch.setattr(argument_commentary, "_chat_completion", boom)
    payload = {
        "propositions": _props("SF", "SM"),
        "relations": [{"type": "S", "args": [0, 1]}],
    }
    result = generate_commentary(payload, use_llm=True)
    assert result["mode"] == "template"
    assert result["llm_used"] is False
    assert result["llm_available"] is True
    assert "timeout" in result["fallback_reason"]


def test_commentary_endpoint_and_permission(client):
    headers = login(client, "labeler")
    tasks = client.get("/api/label/tasks", headers=headers).json()
    task = tasks[0]
    document = task["document_content"]
    first = "依法成立的合同，自成立时生效。"
    second = "被告应按照约定给付劳务报酬。"
    payload = {
        "propositions": [
            {"text": first, "type_code": "GM", "subtype_code": "GM-L",
             "char_start": document.index(first), "char_end": document.index(first) + len(first)},
            {"text": second, "type_code": "SM",
             "char_start": document.index(second), "char_end": document.index(second) + len(second)},
        ],
        "relations": [{"type": "S", "args": [0, 1]}],
    }
    response = client.post(f"/api/label/task/{task['task_id']}/commentary", headers=headers,
                           json={"payload": payload})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "template"
    assert data["sections"]
    assert data["llm_used"] is False
    leader_headers = login(client, "leader")
    assert client.post(f"/api/label/task/{task['task_id']}/commentary", headers=leader_headers,
                       json={"payload": payload}).status_code == 403


def test_llm_prompt_contract_and_structured_analysis(monkeypatch):
    captured = {}
    monkeypatch.setattr(argument_commentary, "_llm_configured", lambda: True)

    def fake_chat(messages, *args, **kwargs):
        captured["messages"] = messages
        return json.dumps({"sections": [
            {"id": "overview", "title": "模型概览", "items": [{"text": "模型讲评", "refs": [3, 99]}]},
            {"id": "custom", "title": "模型补充", "items": [{"text": "补充说明", "refs": []}]},
        ]}, ensure_ascii=False)

    monkeypatch.setattr(argument_commentary, "_chat_completion", fake_chat)
    payload = {
        "propositions": _props("SF", "SF", "SM"),
        "relations": [{"type": "S", "args": [{"type": "J", "args": [0, 1]}, 2]}],
    }
    result = generate_commentary(payload, use_llm=True)
    assert result["mode"] == "llm" and result["llm_used"] is True
    # 五节齐全有序：模型给出的节优先，缺失的节由离线模板补齐，自定义节附在最后
    assert [section["id"] for section in result["sections"]] == [
        "overview", "chains", "critical", "suggestions", "guide_tip", "custom"]
    assert result["sections"][0]["title"] == "模型概览"
    assert result["sections"][0]["items"][0]["refs"] == [3]  # 越界 ref 99 被过滤
    assert result["sections"][1]["items"]  # 缺失节由模板补齐

    system = captured["messages"][0]["content"]
    for phrase in ["缺一不可", "可替代前提", "supported", "五个 id", "refs",
                   "不得虚构", "S(J(P8,P9),P12)", "不要 markdown"]:
        assert phrase in system, phrase
    user = json.loads(captured["messages"][1]["content"])
    assert [item["seq"] for item in user["propositions"]] == [1, 2, 3]
    assert user["relations"] == ["S(J(P1,P2),P3)"]
    analysis = user["analysis"]
    assert analysis["conclusions"][0]["seq"] == 3
    assert analysis["conclusions"][0]["status"] == "supported"
    assert analysis["conclusions"][0]["support_count"] == 1
    assert analysis["conclusions"][0]["supporters"][0]["expression"] == "S(J(P1,P2),P3)"
    assert analysis["critical_propositions"] == [{"seq": 1, "affects": [3]}, {"seq": 2, "affects": [3]}]
    assert analysis["critical_relations"][0]["expression"] == "S(J(P1,P2),P3)"
    assert analysis["single_point_conclusions"] == [3]
