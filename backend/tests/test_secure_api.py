"""Vue demo security API: role, task row, token, and student-table isolation."""
from jose import jwt

from app.config import ALGORITHM, SECRET_KEY
from app.database import SessionLocal
from app.models import User
from app.secure_seed import seed_secure_demo


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


def test_jwt_has_identity_not_authorization_claims(client):
    token, _ = login(client, "leader")
    claims = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    assert set(claims) == {"user_id", "exp"}
    assert isinstance(claims["user_id"], int)


def test_student_can_only_use_practice_api(client):
    _, headers = login(client, "student")
    cases = client.get("/api/practice/cases", headers=headers)
    assert cases.status_code == 200
    case = cases.json()[0]
    text = case["document_content"][:4]
    payload = {"propositions": [{"text": text, "type_code": "SF", "char_start": 0, "char_end": len(text)}], "relations": []}
    submitted = client.put(f"/api/practice/case/{case['case_id']}", headers=headers,
                           json={"payload": payload, "submitted": True})
    assert submitted.status_code == 200
    assert submitted.json()["standard_answer"] is not None
    refreshed = client.get(f"/api/practice/case/{case['case_id']}", headers=headers).json()
    assert refreshed["submitted"] is True
    assert refreshed["standard_answer"] is not None
    assert client.get("/api/task", headers=headers).status_code == 403
    assert client.get("/api/label/tasks", headers=headers).status_code == 403
    assert client.get("/api/export/records", headers=headers).status_code == 403


def test_labeler_row_scope_and_label_persistence(client):
    _, label_headers = login(client, "labeler")
    _, leader_headers = login(client, "leader")
    assigned = client.get("/api/label/tasks", headers=label_headers).json()
    assert len(assigned) == 1
    task_id = assigned[0]["task_id"]
    document = assigned[0]["document_content"]
    first = "依法成立的合同，自成立时生效。"
    second = "当事人应当按照约定全面履行自己的义务。"
    payload = {
        "propositions": [
            {"text": first, "type_code": "GM", "subtype_code": "GM-L",
             "char_start": document.index(first), "char_end": document.index(first) + len(first)},
            {"text": second, "type_code": "GM", "subtype_code": "GM-L",
             "char_start": document.index(second), "char_end": document.index(second) + len(second)},
        ],
        "relations": [{"type": "S", "args": [0, 1]}],
    }
    saved = client.put(f"/api/label/task/{task_id}", headers=label_headers,
                       json={"payload": payload, "submitted": True})
    assert saved.status_code == 200, saved.text
    assert client.get(f"/api/label/task/{task_id}", headers=label_headers).json()["submitted"] is True
    assert client.put(f"/api/label/task/{task_id}", headers=label_headers,
                      json={"payload": payload, "submitted": False}).status_code == 409

    new_task = client.post("/api/task", headers=leader_headers,
                           json={"name": "未分配任务", "document_content": "这是一个尚未分配给标注员的测试文本。"}).json()
    assert client.get(f"/api/label/task/{new_task['task_id']}", headers=label_headers).status_code == 403
    invalid = client.put(f"/api/label/task/{task_id}", headers=label_headers,
                         json={"payload": {"propositions": payload["propositions"],
                                           "relations": [{"type": "S", "args": [0, 99]}]}})
    assert invalid.status_code == 422


def test_review_requires_both_permit_and_task_assignment(client):
    _, leader_headers = login(client, "leader")
    tasks = client.get("/api/review/tasks", headers=leader_headers).json()
    assert tasks
    task_id = tasks[0]["task_id"]
    versions = client.get(f"/api/review/task/{task_id}", headers=leader_headers).json()
    if versions["annotations"]:
        source = versions["annotations"][0]
        final = client.post(f"/api/review/task/{task_id}/final", headers=leader_headers, json={
            "source_annotation_id": source["annotation_id"],
            "expert_note": "经核对，采纳该标注版本。",
        })
        assert final.status_code == 200, final.text
        export = client.post(f"/api/export/task/{task_id}?format=json", headers=leader_headers)
        assert export.status_code == 200
        assert export.json()["annotation"] == source["payload"]
        assert client.get("/api/export/records", headers=leader_headers).status_code == 200
    created = client.post("/api/task", headers=leader_headers,
                          json={"name": "未分配裁定测试", "document_content": "用于验证裁定行级权限的正式任务内容。"}).json()
    assert client.get(f"/api/review/task/{created['task_id']}", headers=leader_headers).status_code == 403

    _, label_headers = login(client, "labeler")
    assert client.get("/api/review/tasks", headers=label_headers).status_code == 403
    assert client.get(f"/api/review/task/{task_id}", headers=label_headers).status_code == 403


def test_user_management_is_admin_only_and_database_roles_are_live(client):
    _, admin_headers = login(client, "admin")
    _, leader_headers = login(client, "leader")
    assert client.get("/api/user", headers=leader_headers).status_code == 403
    created = client.post("/api/user", headers=admin_headers, json={
        "username": "security_new_user", "password": "strong-demo-password",
        "roles": ["labeler"], "review_permit": False,
    })
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]
    _, new_headers = login(client, "security_new_user", "strong-demo-password")
    with SessionLocal() as db:
        db_user = db.get(User, user_id)
        db_user.roles = ["student"]
        db.commit()
    profile = client.get("/api/auth/me", headers=new_headers)
    assert profile.status_code == 200
    assert client.get("/api/task", headers=new_headers).status_code == 403
    assert client.get("/api/practice/cases", headers=new_headers).status_code == 200


def test_invalid_token_is_401_and_legacy_routes_are_not_registered(client):
    assert client.get("/api/task", headers={"Authorization": "Bearer invalid.token.value"}).status_code == 401
    _, headers = login(client, "admin")
    assert client.get("/api/tasks", headers=headers).status_code == 404


def test_disabling_account_invalidates_existing_token(client):
    _, student_headers = login(client, "student")
    _, admin_headers = login(client, "admin")
    student_id = client.get("/api/auth/me", headers=student_headers).json()["user_id"]
    response = client.patch(f"/api/user/{student_id}", headers=admin_headers,
                            json={"status": "disabled"})
    assert response.status_code == 200
    assert response.json()["status"] == "disabled"
    assert client.get("/api/auth/me", headers=student_headers).status_code == 401
    assert client.post("/api/auth/login", json={"username": "student", "password": "123456"}).status_code == 401


def test_demo_seeding_preserves_admin_changes(client):
    with SessionLocal() as db:
        leader = db.query(User).filter_by(username="leader").first()
        leader.review_permit = False
        leader.roles = ["project_leader", "student"]
        db.commit()
    seed_secure_demo()
    with SessionLocal() as db:
        leader = db.query(User).filter_by(username="leader").first()
        assert leader.roles == ["project_leader", "student"]
        assert leader.review_permit is False
