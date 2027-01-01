"""AI 预标注评测：建议采纳率 / 改标率 / 忽略率 / 关系命中率。"""
import copy

from app.secure_seed import DOCUMENT
from app.services.preannotate import suggest_annotations
from app.services.suggestion_eval import evaluate_suggestions


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _payload_from_suggestions(document):
    result = suggest_annotations(document)
    propositions = []
    for item in result["elements"]:
        prop = {key: item[key] for key in ("text", "type_code", "subtype_code", "char_start", "char_end")
                if key in item}
        propositions.append(prop)
    return result, {"propositions": propositions, "relations": []}


def _by_label(result):
    return {item["label"]: item for item in result["elements"]["by_label"]}


def test_all_suggestions_adopted():
    _, payload = _payload_from_suggestions(DOCUMENT)
    result = evaluate_suggestions(DOCUMENT, payload)
    assert result["elements"]["total"] == 5
    assert result["elements"]["adopted"] == 5
    assert result["elements"]["label_modified"] == 0
    assert result["elements"]["ignored"] == 0
    assert result["elements"]["acceptance_rate"] == 1.0
    assert result["manual_extras"] == 0
    by_label = _by_label(result)
    assert by_label["GM-L"]["total"] == 2
    assert by_label["GM-L"]["acceptance_rate"] == 1.0


def test_label_modified_is_counted():
    _, payload = _payload_from_suggestions(DOCUMENT)
    payload["propositions"][1]["type_code"] = "SF"
    payload["propositions"][1].pop("subtype_code", None)
    result = evaluate_suggestions(DOCUMENT, payload)
    assert result["elements"]["adopted"] == 4
    assert result["elements"]["label_modified"] == 1
    assert result["elements"]["modification_rate"] == 0.2
    assert _by_label(result)["GM-L"]["label_modified"] == 1


def test_ignored_and_manual_extra():
    _, payload = _payload_from_suggestions(DOCUMENT)
    payload["propositions"] = [payload["propositions"][0]]
    payload["propositions"].append(copy.deepcopy(payload["propositions"][0]))
    result = evaluate_suggestions(DOCUMENT, payload)
    assert result["elements"]["adopted"] == 1
    assert result["elements"]["ignored"] == 4
    assert result["manual_extras"] == 1


def test_relation_suggestion_evaluation():
    document = "原告已依约提供劳务。因此，被告应支付劳务报酬。"
    suggestions, payload = _payload_from_suggestions(document)
    assert suggestions["relations"]
    payload["relations"] = [{"type": "S", "args": [0, 1]}]
    result = evaluate_suggestions(document, payload)
    assert result["relations"]["total"] == 1
    assert result["relations"]["adopted"] == 1
    assert result["relations"]["acceptance_rate"] == 1.0

    without_relation = {"propositions": payload["propositions"], "relations": []}
    result_without = evaluate_suggestions(document, without_relation)
    assert result_without["relations"]["adopted"] == 0
    assert result_without["relations"]["ignored"] == 1


def test_empty_payload_and_empty_document():
    result = evaluate_suggestions(DOCUMENT, {"propositions": [], "relations": []})
    assert result["elements"]["adopted"] == 0
    assert result["elements"]["ignored"] == 5
    assert result["manual_extras"] == 0
    empty = evaluate_suggestions("", {"propositions": [], "relations": []})
    assert empty["elements"]["total"] == 0
    assert empty["elements"]["acceptance_rate"] == 0.0


def test_evaluation_endpoints_and_permissions(client):
    headers = login(client, "labeler")
    tasks = client.get("/api/label/tasks", headers=headers).json()
    task = tasks[0]
    _, payload = _payload_from_suggestions(task["document_content"])
    response = client.post(f"/api/label/task/{task['task_id']}/suggestion-evaluation",
                           headers=headers, json={"payload": payload})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["elements"]["total"] == 5
    assert data["elements"]["adopted"] == 5

    leader_headers = login(client, "leader")
    assert client.post(f"/api/label/task/{task['task_id']}/suggestion-evaluation",
                       headers=leader_headers, json={"payload": payload}).status_code == 403
    summary = client.get("/api/evaluation/suggestions", headers=leader_headers)
    assert summary.status_code == 200, summary.text
    payload_summary = summary.json()
    assert "overview" in payload_summary
    assert "by_label" in payload_summary
    assert "tasks" in payload_summary
    assert client.get("/api/evaluation/suggestions", headers=headers).status_code == 403
