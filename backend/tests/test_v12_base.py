"""v1.2 base features: char offsets validation, SM-C subtype, taxonomy API."""
import uuid

from app.secure_seed import DOCUMENT


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


def _task_with_labeler(client):
    suffix = uuid.uuid4().hex[:8]
    _, admin_headers = login(client, "admin")
    _, leader_headers = login(client, "leader")
    username = f"v12_labeler_{suffix}"
    created = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": "地基测试标注员",
        "roles": ["labeler"], "review_permit": False,
    })
    assert created.status_code == 201, created.text
    labeler_id = created.json()["user_id"]
    task = client.post("/api/task", headers=leader_headers, json={
        "name": f"地基测试任务-{suffix}", "document_content": DOCUMENT,
    })
    assert task.status_code == 201, task.text
    task_id = task.json()["task_id"]
    assign = client.put(f"/api/task/{task_id}/assign", headers=leader_headers, json={
        "label_user_ids": [labeler_id], "review_user_ids": [],
    })
    assert assign.status_code == 200, assign.text
    _, labeler_headers = login(client, username)
    return task_id, labeler_headers


def _prop(text, type_code, subtype=None):
    start = DOCUMENT.index(text)
    item = {"text": text, "type_code": type_code,
            "char_start": start, "char_end": start + len(text)}
    if subtype:
        item["subtype_code"] = subtype
    return item


def test_valid_offsets_and_sm_c_are_saved(client):
    task_id, headers = _task_with_labeler(client)
    first = "依法成立的合同，自成立时生效。"
    second = "当事人应当按照约定全面履行自己的义务。"
    payload = {
        "propositions": [
            _prop(first, "GM", "GM-L"),
            _prop(second, "SM", "SM-C"),
        ],
        "relations": [{"type": "S", "args": [0, 1]}],
    }
    saved = client.put(f"/api/label/task/{task_id}", headers=headers,
                       json={"payload": payload, "submitted": False})
    assert saved.status_code == 200, saved.text
    loaded = client.get(f"/api/label/task/{task_id}", headers=headers).json()
    assert loaded["payload"]["propositions"][0]["char_start"] == DOCUMENT.index(first)
    assert loaded["payload"]["propositions"][1]["subtype_code"] == "SM-C"


def test_offsets_must_match_document_text(client):
    task_id, headers = _task_with_labeler(client)
    base = {"propositions": [{"text": "依法成立的合同，自成立时生效。", "type_code": "SF"}], "relations": []}

    missing = client.put(f"/api/label/task/{task_id}", headers=headers,
                         json={"payload": base, "submitted": False})
    assert missing.status_code == 422

    mismatch = client.put(f"/api/label/task/{task_id}", headers=headers, json={
        "payload": {"propositions": [{
            "text": "依法成立的合同，自成立时生效。", "type_code": "SF",
            "char_start": 0, "char_end": 14,
        }], "relations": []},
        "submitted": False,
    })
    assert mismatch.status_code == 422

    reversed_range = client.put(f"/api/label/task/{task_id}", headers=headers, json={
        "payload": {"propositions": [{
            "text": "依法成立的合同，自成立时生效。", "type_code": "SF",
            "char_start": 10, "char_end": 5,
        }], "relations": []},
        "submitted": False,
    })
    assert reversed_range.status_code == 422

    out_of_range = client.put(f"/api/label/task/{task_id}", headers=headers, json={
        "payload": {"propositions": [{
            "text": "依法成立的合同，自成立时生效。", "type_code": "SF",
            "char_start": 0, "char_end": 99999,
        }], "relations": []},
        "submitted": False,
    })
    assert out_of_range.status_code == 422


def test_subtype_rules_follow_v12(client):
    task_id, headers = _task_with_labeler(client)
    text = "依法成立的合同，自成立时生效。"

    def save(type_code, subtype):
        prop = {"text": text, "type_code": type_code,
                "char_start": DOCUMENT.index(text), "char_end": DOCUMENT.index(text) + len(text)}
        if subtype is not None:
            prop["subtype_code"] = subtype
        return client.put(f"/api/label/task/{task_id}", headers=headers,
                          json={"payload": {"propositions": [prop], "relations": []}, "submitted": False})

    assert save("SF", "SM-C").status_code == 422
    assert save("SM", "GM-L").status_code == 422
    assert save("GM", "SM-C").status_code == 422
    assert save("GM", None).status_code == 422
    assert save("SM", None).status_code == 200
    assert save("SM", "SM-C").status_code == 200


def test_offsets_use_unicode_code_points_with_emoji(client):
    suffix = uuid.uuid4().hex[:8]
    _, admin_headers = login(client, "admin")
    _, leader_headers = login(client, "leader")
    username = f"v12_emoji_{suffix}"
    user = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": "Emoji 测试",
        "roles": ["labeler"], "review_permit": False,
    })
    assert user.status_code == 201, user.text
    document = "开头😀本院认为，合同有效。"
    task = client.post("/api/task", headers=leader_headers, json={
        "name": f"Emoji 偏移-{suffix}", "document_content": document,
    }).json()
    task_id = task["task_id"]
    assert client.put(f"/api/task/{task_id}/assign", headers=leader_headers, json={
        "label_user_ids": [user.json()["user_id"]], "review_user_ids": [],
    }).status_code == 200
    _, headers = login(client, username)
    text = "本院认为，合同有效。"
    start = document.index(text)
    valid = client.put(f"/api/label/task/{task_id}", headers=headers, json={
        "payload": {"propositions": [{
            "text": text, "type_code": "SM", "char_start": start, "char_end": start + len(text),
        }], "relations": []},
        "submitted": False,
    })
    assert valid.status_code == 200, valid.text
    wrong_utf16_style = client.put(f"/api/label/task/{task_id}", headers=headers, json={
        "payload": {"propositions": [{
            "text": text, "type_code": "SM", "char_start": start + 1, "char_end": start + len(text) + 1,
        }], "relations": []},
        "submitted": False,
    })
    assert wrong_utf16_style.status_code == 422


def test_practice_accepts_offsets_and_sm_c(client):
    suffix = uuid.uuid4().hex[:8]
    _, admin_headers = login(client, "admin")
    username = f"v12_student_{suffix}"
    created = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": "练习测试学生",
        "roles": ["student"], "review_permit": False,
    })
    assert created.status_code == 201, created.text
    _, headers = login(client, username)
    cases = client.get("/api/practice/cases", headers=headers).json()
    case = cases[0]
    text = "依法成立的合同，自成立时生效。"
    start = case["document_content"].index(text)
    response = client.put(f"/api/practice/case/{case['case_id']}", headers=headers, json={
        "payload": {"propositions": [{
            "text": text, "type_code": "SM", "subtype_code": "SM-C",
            "char_start": start, "char_end": start + len(text),
        }], "relations": []},
        "submitted": False,
    })
    assert response.status_code == 200, response.text


def test_taxonomy_endpoint_matches_v12(client):
    _, headers = login(client, "leader")
    response = client.get("/api/taxonomy", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["version"] == "v1.2"
    codes = {item["code"] for item in data["elements"]}
    assert {"SF", "GF", "SM", "GM", "IS", "AS", "SS", "JG", "JD", "Non-O"} <= codes
    types = {item["code"]: item for item in data["elements"]}
    assert {s["code"] for s in types["GM"]["subtypes"]} == {"GM-L", "GM-I", "GM-U", "GM-M", "GM-O"}
    assert {s["code"] for s in types["SM"]["subtypes"]} == {"SM", "SM-C"}
    assert {item["code"] for item in data["relations"]} == {"S", "A", "J", "M", "I"}
