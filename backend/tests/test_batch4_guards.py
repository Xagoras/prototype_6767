"""第四批修复的回归测试（引导层 + 权限收口）。

覆盖：
- 指南的导入/保存/激活仅限管理员（其余角色只读）
- 文档与任务的权限标志随角色正确下发（前端据此隐藏导出/定稿入口）
"""
from app.services.taxonomy import default_taxonomy


def _guide(client, admin_headers, version="v4.0", name="第四批指南"):
    return client.post("/api/guides", headers=admin_headers, json={
        "version": version, "name": name,
        "content_text": "测试指南正文", "taxonomy": default_taxonomy(),
    })


def _make_task_doc(client, users, name):
    th = users["teacher"]["headers"]
    guide_id = client.get("/api/guides", headers=th).json()[0]["id"]
    task = client.post("/api/tasks", headers=th,
                       json={"name": name, "guide_id": guide_id}).json()
    text = ("本院认为，依法成立的合同，自成立时生效。当事人应当按照约定全面履行义务。"
            "本案中，原告已依约提供劳务，被告应给付报酬。判决如下：支持原告。")
    doc = client.post(f"/api/tasks/{task['id']}/documents/text", headers=th,
                      json={"name": name, "text": text}).json()
    return doc, task


def test_guide_import_requires_admin(client, users):
    """指南导入预览仅管理员可用。"""
    payload = {"file": ("guide.txt", "标注指南正文".encode("utf-8"), "text/plain")}
    r = client.post("/api/guides/import", headers=users["teacher"]["headers"], files=payload)
    assert r.status_code == 403, r.text
    r2 = client.post("/api/guides/import", headers=users["admin"]["headers"], files=payload)
    assert r2.status_code == 200, r2.text
    assert r2.json()["content_text"]


def test_guide_create_requires_admin(client, users):
    """指南保存（含覆盖）仅管理员可用；其他用户只读。"""
    ah = users["admin"]["headers"]
    r = client.post("/api/guides", headers=users["stu1"]["headers"], json={
        "version": "v9.9", "name": "越权指南",
        "content_text": "x", "taxonomy": default_taxonomy(),
    })
    assert r.status_code == 403, r.text
    # 列表读取仍然开放（标注页需要标签体系）
    assert client.get("/api/guides", headers=users["stu1"]["headers"]).status_code == 200
    ok = _guide(client, ah, version="v4.1")
    assert ok.status_code == 200, ok.text


def test_guide_activate_requires_admin(client, users):
    """激活版本切换仅管理员可用。"""
    ah = users["admin"]["headers"]
    g = _guide(client, ah, version="v4.2").json()
    r = client.post(f"/api/guides/{g['id']}/activate", headers=users["teacher"]["headers"])
    assert r.status_code == 403, r.text
    assert client.get(f"/api/guides/{g['id']}", headers=ah).json()["is_active"] is False
    assert client.post(f"/api/guides/{g['id']}/activate", headers=ah).status_code == 200
    assert client.get(f"/api/guides/{g['id']}", headers=ah).json()["is_active"] is True


def test_document_can_manage_flags(client, users):
    """文档权限标志：创建者/管理员/裁定者 true，标注员 false。"""
    doc, task = _make_task_doc(client, users, "权限标志")
    th = users["teacher"]["headers"]
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["stu1"]["id"]], "roles": ["annotator"]})
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["arbiter"]["id"]], "roles": ["arbiter"]})

    def flag(key):
        return client.get(f"/api/documents/{doc['id']}",
                          headers=users[key]["headers"]).json()["can_manage"]

    assert flag("teacher") is True      # 创建者
    assert flag("admin") is True        # 管理员
    assert flag("arbiter") is True      # 该文档裁定者
    assert flag("stu1") is False        # 普通标注员


def test_task_can_manage_flag(client, users):
    """任务权限标志：创建者/管理员 true，参与者 false。"""
    doc, task = _make_task_doc(client, users, "任务权限标志")
    th = users["teacher"]["headers"]
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["stu1"]["id"]], "roles": ["annotator"]})

    def flag(key):
        return client.get(f"/api/tasks/{task['id']}",
                          headers=users[key]["headers"]).json()["can_manage"]

    assert flag("teacher") is True
    assert flag("admin") is True
    assert flag("stu1") is False
