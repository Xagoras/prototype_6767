"""论证反事实分析：模拟移除要素/关系，识别关键前提与可替代前提。"""
from app.secure_seed import DOCUMENT
from app.services.counterfactual import analyze_counterfactual, simulate_remove


def _props(*codes):
    return [{"text": f"要素{i + 1}", "type_code": code, "char_start": i, "char_end": i + 1}
            for i, code in enumerate(codes)]


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _conclusions(result):
    return {item["seq"]: item for item in result["conclusions"]}


def test_independent_support_has_substitutable_premises():
    payload = {
        "propositions": _props("SF", "SF", "SM"),
        "relations": [
            {"type": "S", "args": [0, 2]},
            {"type": "S", "args": [1, 2]},
        ],
    }
    result = analyze_counterfactual(payload)
    conclusion = _conclusions(result)[3]
    assert conclusion["status"] == "supported"
    assert conclusion["support_count"] == 2
    assert result["critical_propositions"] == []
    assert {item["seq"] for item in result["substitutable_propositions"]} == {1, 2}
    scenario = simulate_remove(payload, {"kind": "proposition", "index": 0})
    assert scenario["lost_support"] == []
    assert {item["seq"]: item["status"] for item in scenario["after"]}[3] == "supported"
    assert any("替代" in note or "独立支持" in note for note in result["teaching_notes"])


def test_joint_support_is_critical():
    payload = {
        "propositions": _props("SF", "SF", "SM"),
        "relations": [
            {"type": "S", "args": [{"type": "J", "args": [0, 1]}, 2]},
        ],
    }
    result = analyze_counterfactual(payload)
    conclusion = _conclusions(result)[3]
    assert conclusion["status"] == "supported"
    assert conclusion["support_count"] == 1
    critical = {item["seq"]: item for item in result["critical_propositions"]}
    assert set(critical) == {1, 2}
    assert critical[1]["affects"] == [3]
    assert result["single_point_conclusions"] == [3]
    assert any("缺一不可" in note for note in result["teaching_notes"])
    scenario = simulate_remove(payload, {"kind": "proposition", "index": 0})
    assert [item["seq"] for item in scenario["lost_support"]] == [3]
    assert {item["seq"]: item["status"] for item in scenario["after"]}[3] == "unsupported"
    assert "缺一不可" in scenario["explanation"]


def test_chain_middle_is_critical():
    payload = {
        "propositions": _props("SF", "SM", "SM"),
        "relations": [
            {"type": "S", "args": [0, 1]},
            {"type": "S", "args": [1, 2]},
        ],
    }
    result = analyze_counterfactual(payload)
    assert 2 in {item["seq"] for item in result["critical_propositions"]}
    assert _conclusions(result)[3]["status"] == "supported"
    scenario = simulate_remove(payload, {"kind": "proposition", "index": 1})
    assert [item["seq"] for item in scenario["lost_support"]] == [3]


def test_attack_marks_conclusion_contested():
    payload = {
        "propositions": _props("SF", "SM", "SM"),
        "relations": [
            {"type": "S", "args": [0, 1]},
            {"type": "A", "args": [2, 1]},
        ],
    }
    result = analyze_counterfactual(payload)
    conclusion = _conclusions(result)[2]
    assert conclusion["status"] == "contested"
    assert conclusion["supporters"][0]["attacked"] is True


def test_sm_without_support_is_unsupported():
    payload = {"propositions": _props("SM"), "relations": []}
    result = analyze_counterfactual(payload)
    conclusion = _conclusions(result)[1]
    assert conclusion["status"] == "unsupported"
    assert conclusion["support_count"] == 0
    assert result["critical_propositions"] == []
    assert result["disclaimer"]


def test_remove_critical_relation():
    payload = {
        "propositions": _props("SF", "SM"),
        "relations": [{"type": "S", "args": [0, 1]}],
    }
    result = analyze_counterfactual(payload)
    assert len(result["critical_relations"]) == 1
    assert result["critical_relations"][0]["expression"] == "S(P1,P2)"
    assert result["critical_relations"][0]["affects"] == [2]
    scenario = simulate_remove(payload, {"kind": "relation", "index": 0})
    assert [item["seq"] for item in scenario["lost_support"]] == [2]
    assert {item["seq"]: item["status"] for item in scenario["after"]}[2] == "unsupported"


def test_counterfactual_endpoint_and_permission(client):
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
    response = client.post(f"/api/label/task/{task['task_id']}/counterfactual", headers=headers,
                           json={"payload": payload})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["conclusions"][0]["status"] == "supported"
    assert data["critical_propositions"][0]["seq"] == 1
    scenario = client.post(f"/api/label/task/{task['task_id']}/counterfactual", headers=headers, json={
        "payload": payload, "action": {"kind": "proposition", "index": 0},
    })
    assert scenario.status_code == 200, scenario.text
    assert scenario.json()["scenario"]["lost_support"]
    leader_headers = login(client, "leader")
    assert client.post(f"/api/label/task/{task['task_id']}/counterfactual", headers=leader_headers,
                       json={"payload": payload}).status_code == 403
