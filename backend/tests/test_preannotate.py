"""智能预标注助手：v1.2 颗粒度候选 + 规则标签 + 关系建议。"""
from pathlib import Path

from app.secure_seed import DOCUMENT
from app.services.preannotate import suggest_annotations

DEMO_DOC = Path(__file__).resolve().parents[2] / "docs" / "测试文书-合同货款与违约金.txt"


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_demo_document_suggestions_cover_elements():
    result = suggest_annotations(DOCUMENT)
    elements = result["elements"]
    texts = [item["text"] for item in elements]
    assert "本院认为，" in texts
    assert "依法成立的合同，自成立时生效。" in texts
    assert "当事人应当按照约定全面履行自己的义务。" in texts
    assert "本案中，原告已依约提供劳务，" in texts
    assert "被告应按照约定给付劳务报酬。" in texts

    by_text = {item["text"]: item for item in elements}
    assert by_text["本院认为，"]["type_code"] == "Non-O"
    assert by_text["依法成立的合同，自成立时生效。"]["type_code"] == "GM"
    assert by_text["当事人应当按照约定全面履行自己的义务。"]["subtype_code"] == "GM-L"
    assert by_text["本案中，原告已依约提供劳务，"]["type_code"] == "SF"
    assert by_text["被告应按照约定给付劳务报酬。"]["type_code"] == "SM"
    for item in elements:
        assert DOCUMENT[item["char_start"]:item["char_end"]] == item["text"]
        assert item["reason"]


def test_contract_clause_suggests_sm_c():
    text = "根据合同约定，被告应支付违约金。"
    result = suggest_annotations(text)
    assert result["elements"][0]["type_code"] == "SM"
    assert result["elements"][0]["subtype_code"] == "SM-C"


def test_transition_cue_suggests_support_relation():
    text = "原告已依约提供劳务。因此，被告应支付劳务报酬。"
    result = suggest_annotations(text)
    assert len(result["elements"]) == 2
    assert result["relations"], "应给出关系建议"
    relation = result["relations"][0]
    assert relation["type"] == "S"
    assert relation["from_index"] == 0
    assert relation["to_index"] == 1
    assert "因此" in relation["reason"]


def test_non_prop_and_judgment_cues():
    text = "综上所述，本案争议焦点为合同是否有效。判决如下：被告支付原告货款。"
    result = suggest_annotations(text)
    labels = [item["type_code"] for item in result["elements"]]
    assert "SS" in labels or "IS" in labels
    assert "JD" in labels


def test_prefix_and_noun_phrase_merge_chain():
    text = "经审理查明，依法成立的合同，自成立时生效。"
    result = suggest_annotations(text)
    assert len(result["elements"]) == 1
    assert result["elements"][0]["text"] == text
    assert result["elements"][0]["type_code"] == "GM"


def test_empty_text_returns_no_suggestions():
    assert suggest_annotations("") == {"elements": [], "relations": []}
    assert suggest_annotations("   ") == {"elements": [], "relations": []}


def test_adopted_suggestion_payload_can_be_saved_and_submitted(client):
    import uuid

    suffix = uuid.uuid4().hex[:8]
    admin_headers = login(client, "admin")
    leader_headers = login(client, "leader")
    username = f"pre_labeler_{suffix}"
    created = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": "预标注测试",
        "roles": ["labeler"], "review_permit": False,
    })
    assert created.status_code == 201, created.text
    labeler_id = created.json()["user_id"]
    task = client.post("/api/task", headers=leader_headers, json={
        "name": f"预标注联调-{suffix}", "document_content": DOCUMENT,
    }).json()
    task_id = task["task_id"]
    assert client.put(f"/api/task/{task_id}/assign", headers=leader_headers, json={
        "label_user_ids": [labeler_id], "review_user_ids": [],
    }).status_code == 200
    labeler_headers = login(client, username)
    suggestions = client.get(f"/api/label/task/{task_id}/suggestions", headers=labeler_headers).json()
    propositions = [{
        key: item[key] for key in ("text", "type_code", "char_start", "char_end") if key in item
    } | ({"subtype_code": item["subtype_code"]} if item.get("subtype_code") else {})
        for item in suggestions["elements"]]
    payload = {"propositions": propositions, "relations": []}
    saved = client.put(f"/api/label/task/{task_id}", headers=labeler_headers,
                       json={"payload": payload, "submitted": False})
    assert saved.status_code == 200, saved.text
    loaded = client.get(f"/api/label/task/{task_id}", headers=labeler_headers).json()
    assert loaded["payload"]["propositions"][0]["text"] == "本院认为，"
    assert loaded["payload"]["propositions"][1]["char_start"] == DOCUMENT.index("依法成立的合同")
    submitted = client.put(f"/api/label/task/{task_id}", headers=labeler_headers,
                           json={"payload": payload, "submitted": True})
    assert submitted.status_code == 200, submitted.text
    assert client.put(f"/api/label/task/{task_id}", headers=labeler_headers,
                      json={"payload": payload, "submitted": False}).status_code == 409


def test_demo_document_feature_showcase():
    text = DEMO_DOC.read_text(encoding="utf-8").strip()
    result = suggest_annotations(text)
    items = result["elements"]
    assert [item["type_code"] for item in items] == [
        "Non-O", "IS", "SF", "SM", "SF", "SM", "SF", "SM", "GM", "SS", "JD",
    ]
    assert items[3]["subtype_code"] == "SM-C"
    assert items[5]["subtype_code"] == "SM-C"
    assert items[8]["subtype_code"] == "GM-L"
    assert items[3]["text"].startswith("因此，根据合同约定")
    assert items[5]["text"].startswith("因此，被告应按照合同约定")
    relations = [(rel["from_index"], rel["to_index"], rel["type"]) for rel in result["relations"]]
    assert relations == [(2, 3, "S"), (3, 4, "S"), (4, 5, "S"), (6, 7, "S")]
    for item in items:
        assert text[item["char_start"]:item["char_end"]] == item["text"]


def test_suggestions_endpoint_requires_labeler_and_returns_valid_offsets(client):
    headers = login(client, "labeler")
    tasks = client.get("/api/label/tasks", headers=headers).json()
    assert tasks
    response = client.get(f"/api/label/task/{tasks[0]['task_id']}/suggestions", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["elements"]
    document = tasks[0]["document_content"]
    for item in data["elements"]:
        assert document[item["char_start"]:item["char_end"]] == item["text"]
        assert item["type_code"] not in {"S", "A", "J", "M", "I"}
    leader_headers = login(client, "leader")
    assert client.get(f"/api/label/task/{tasks[0]['task_id']}/suggestions",
                      headers=leader_headers).status_code == 403
