"""任务操作守卫：空白任务校验、已有标注后禁止替换文书、重新分配不降级定稿状态。"""
import uuid

from app.secure_seed import DOCUMENT


def login(client, username, password="123456"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_user(client, admin_headers, prefix, roles, review_permit=False):
    username = f"{prefix}_{uuid.uuid4().hex[:8]}"
    created = client.post("/api/user", headers=admin_headers, json={
        "username": username, "password": "123456", "display_name": username,
        "roles": roles, "review_permit": review_permit,
    })
    assert created.status_code == 201, created.text
    return created.json()["user_id"], username


def _prop(text, type_code):
    start = DOCUMENT.index(text)
    return {"text": text, "type_code": type_code,
            "char_start": start, "char_end": start + len(text)}


def test_create_task_rejects_blank_name_or_content(client):
    leader = login(client, "leader")
    blank_name = client.post("/api/task", headers=leader, json={
        "name": "   ", "document_content": DOCUMENT,
    })
    assert blank_name.status_code == 422
    blank_content = client.post("/api/task", headers=leader, json={
        "name": "空白文书任务", "document_content": "          \n  ",
    })
    assert blank_content.status_code == 422
    created = client.post("/api/task", headers=leader, json={
        "name": "  带空格的名称  ", "document_content": DOCUMENT,
    })
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "带空格的名称"


def test_document_upload_blocked_once_annotations_exist(client):
    admin = login(client, "admin")
    leader = login(client, "leader")
    labeler_id, labeler_name = _create_user(client, admin, "guard_labeler", ["labeler"])
    task = client.post("/api/task", headers=leader, json={
        "name": f"文书替换守卫-{uuid.uuid4().hex[:8]}", "document_content": DOCUMENT,
    }).json()
    task_id = task["task_id"]
    assert client.put(f"/api/task/{task_id}/assign", headers=leader, json={
        "label_user_ids": [labeler_id], "review_user_ids": [],
    }).status_code == 200
    labeler = login(client, labeler_name)

    # 尚无标注时允许替换文书
    fresh = client.post(f"/api/task/{task_id}/document", headers=leader,
                        files={"file": ("fresh.txt", DOCUMENT.encode("utf-8"), "text/plain")})
    assert fresh.status_code == 200, fresh.text

    saved = client.put(f"/api/label/task/{task_id}", headers=labeler, json={
        "payload": {"propositions": [_prop("依法成立的合同，自成立时生效。", "GM") | {"subtype_code": "GM-L"}],
                    "relations": []},
        "submitted": False,
    })
    assert saved.status_code == 200, saved.text

    blocked = client.post(f"/api/task/{task_id}/document", headers=leader,
                          files={"file": ("replace.txt", "替换后的新文书内容，不应该生效。".encode("utf-8"), "text/plain")})
    assert blocked.status_code == 409
    reloaded = client.get(f"/api/label/task/{task_id}", headers=labeler).json()
    assert reloaded["task"]["document_content"] == DOCUMENT


def test_reassignment_keeps_finalized_status(client):
    admin = login(client, "admin")
    leader = login(client, "leader")
    labeler_id, labeler_name = _create_user(client, admin, "guard_final_labeler", ["labeler"])
    reviewer_id, reviewer_name = _create_user(client, admin, "guard_reviewer", ["labeler"], review_permit=True)
    task = client.post("/api/task", headers=leader, json={
        "name": f"定稿状态守卫-{uuid.uuid4().hex[:8]}", "document_content": DOCUMENT,
    }).json()
    task_id = task["task_id"]
    proposal = _prop("依法成立的合同，自成立时生效。", "GM") | {"subtype_code": "GM-L"}
    payload = {"propositions": [proposal], "relations": []}

    labeler = login(client, labeler_name)
    reviewer = login(client, reviewer_name)
    assert client.put(f"/api/task/{task_id}/assign", headers=leader, json={
        "label_user_ids": [labeler_id], "review_user_ids": [reviewer_id],
    }).status_code == 200
    assert client.put(f"/api/label/task/{task_id}", headers=labeler, json={
        "payload": payload, "submitted": True,
    }).status_code == 200
    annotation_id = client.get(f"/api/label/task/{task_id}", headers=labeler).json()["annotation_id"]
    final = client.post(f"/api/review/task/{task_id}/final", headers=reviewer, json={
        "source_annotation_id": annotation_id, "expert_note": "采纳",
    })
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "finalized"

    reassigned = client.put(f"/api/task/{task_id}/assign", headers=leader, json={
        "label_user_ids": [labeler_id], "review_user_ids": [reviewer_id],
    })
    assert reassigned.status_code == 200, reassigned.text
    assert reassigned.json()["status"] == "finalized"
    export = client.post(f"/api/export/task/{task_id}?format=json", headers=leader)
    assert export.status_code == 200, export.text


def test_create_user_requires_role_or_review_permit(client):
    admin = login(client, "admin")
    username = f"guard_norole_{uuid.uuid4().hex[:8]}"
    rejected = client.post("/api/user", headers=admin, json={
        "username": username, "password": "123456", "roles": [], "review_permit": False,
    })
    assert rejected.status_code == 422
    accepted = client.post("/api/user", headers=admin, json={
        "username": username, "password": "123456", "roles": [], "review_permit": True,
    })
    assert accepted.status_code == 201, accepted.text


def test_delete_task_permissions_and_cascade(client):
    admin = login(client, "admin")
    leader = login(client, "leader")
    other_leader_id, other_leader_name = _create_user(client, admin, "guard_other_leader", ["project_leader"])
    assert other_leader_id > 0
    other_leader = login(client, other_leader_name)
    labeler_id, labeler_name = _create_user(client, admin, "guard_del_labeler", ["labeler"])
    labeler = login(client, labeler_name)
    # 独立创建裁定者（不依赖演示 leader 的 review_permit，避免与其他测试的数据库改动相互影响）
    reviewer_id, reviewer_name = _create_user(client, admin, "guard_del_reviewer", ["project_leader"], review_permit=True)
    reviewer = login(client, reviewer_name)

    def build_task_with_final_and_export():
        task = client.post("/api/task", headers=leader, json={
            "name": f"删除任务守卫-{uuid.uuid4().hex[:8]}", "document_content": DOCUMENT,
        }).json()
        task_id = task["task_id"]
        assert client.put(f"/api/task/{task_id}/assign", headers=leader, json={
            "label_user_ids": [labeler_id], "review_user_ids": [reviewer_id],
        }).status_code == 200
        payload = {"propositions": [_prop("依法成立的合同，自成立时生效。", "GM") | {"subtype_code": "GM-L"}],
                   "relations": []}
        assert client.put(f"/api/label/task/{task_id}", headers=labeler, json={
            "payload": payload, "submitted": True,
        }).status_code == 200
        annotation_id = client.get(f"/api/label/task/{task_id}", headers=labeler).json()["annotation_id"]
        final = client.post(f"/api/review/task/{task_id}/final", headers=reviewer, json={
            "source_annotation_id": annotation_id, "expert_note": "采纳",
        })
        assert final.status_code == 200, final.text
        export = client.post(f"/api/export/task/{task_id}?format=json", headers=leader)
        assert export.status_code == 200, export.text
        return task_id

    task_id = build_task_with_final_and_export()

    # 其他负责人、标注员不能删除
    assert client.delete(f"/api/task/{task_id}", headers=other_leader).status_code == 403
    assert client.delete(f"/api/task/{task_id}", headers=labeler).status_code == 403
    assert client.get(f"/api/label/task/{task_id}", headers=labeler).status_code == 200

    # 任务创建者（负责人）可以删除：标注、终版、导出记录一并清理
    deleted = client.delete(f"/api/task/{task_id}", headers=leader)
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["deleted"] is True and body["task_id"] == task_id
    assert body["removed_annotations"] >= 2      # 标注版本 + 终版
    assert body["removed_export_records"] == 1
    assert all(t["task_id"] != task_id for t in client.get("/api/task", headers=leader).json())
    assert all(t["task_id"] != task_id for t in client.get("/api/label/tasks", headers=labeler).json())
    assert client.get(f"/api/review/task/{task_id}", headers=reviewer).status_code == 404
    assert all(r["task_id"] != task_id for r in client.get("/api/export/records", headers=admin).json())
    assert client.delete(f"/api/task/{task_id}", headers=leader).status_code == 404

    # 管理员可以删除任意负责人创建的任务
    other_task = build_task_with_final_and_export()
    admin_deleted = client.delete(f"/api/task/{other_task}", headers=admin)
    assert admin_deleted.status_code == 200, admin_deleted.text
    assert all(t["task_id"] != other_task for t in client.get("/api/task", headers=leader).json())
