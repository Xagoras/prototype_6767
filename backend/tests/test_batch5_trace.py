"""第五批：追溯链接口的权限闸门与内容正确性回归测试。

追溯链的访问控制必须与 ``GET /documents/{id}/compare`` 保持一致：
裁定者 / 创建者 / 管理员可见全部版本；被分配的标注员仅可追溯本人版本，
且须已提交（提交前不得暴露标准答案）。
"""
from app.services.taxonomy import default_taxonomy

TEXT = ("本院认为，依法成立的合同，自成立时生效。当事人应当按照约定全面履行义务。"
        "本案中，原告已依约提供劳务，被告应给付报酬。")


def _seg(needle: str) -> tuple[int, int]:
    i = TEXT.index(needle)
    return i, i + len(needle)


def _ensure_guide(client, users) -> int:
    """确保存在一份指南（指南写入仅管理员），返回指南 id。"""
    ah = users["admin"]["headers"]
    guides = client.get("/api/guides", headers=ah).json()
    if guides:
        return guides[0]["id"]
    r = client.post("/api/guides", headers=ah, json={
        "version": "v5.0", "name": "第五批测试指南",
        "content_text": "测试指南正文", "taxonomy": default_taxonomy(),
    })
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _make_doc(client, users, name="追溯链文档"):
    """建任务 + 文档，并把 stu1 分配为标注员、teacher 为标准答案与裁定者。"""
    th = users["teacher"]["headers"]
    guide_id = _ensure_guide(client, users)
    task = client.post("/api/tasks", headers=th,
                       json={"name": name, "guide_id": guide_id}).json()
    doc = client.post(f"/api/tasks/{task['id']}/documents/text", headers=th,
                      json={"name": name, "text": TEXT}).json()
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["stu1"]["id"]], "roles": ["annotator"]})
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["teacher"]["id"]],
                      "roles": ["reference", "arbiter"]})
    return doc, task


def _content():
    """3 条命题 + 2 条关系（S(P1,P2) 与 J(P2,P3)）。"""
    a, b = _seg("依法成立的合同")
    c, d = _seg("自成立时生效")
    e, f = _seg("当事人应当按照约定全面履行义务")
    return {
        "propositions": [
            {"char_start": a, "char_end": b, "text": TEXT[a:b], "type_code": "SF"},
            {"char_start": c, "char_end": d, "text": TEXT[c:d], "type_code": "GF"},
            {"char_start": e, "char_end": f, "text": TEXT[e:f], "type_code": "SM"},
        ],
        "relations": [
            {"rel_type": "S", "args": [{"kind": "P", "id": 1}, {"kind": "P", "id": 2}]},
            {"rel_type": "J", "args": [{"kind": "P", "id": 2}, {"kind": "P", "id": 3}]},
        ],
        "graph_layout": {},
    }


def _annotate(client, users, doc, submit: bool):
    """stu1 建立版本 → 保存内容 →（可选）提交。返回版本 id。"""
    h = users["stu1"]["headers"]
    v = client.get(f"/api/documents/{doc['id']}/my-version", headers=h).json()
    r = client.put(f"/api/versions/{v['id']}/content", headers=h, json=_content())
    assert r.status_code == 200, r.text
    if submit:
        assert client.post(f"/api/versions/{v['id']}/submit", headers=h).status_code == 200
    return v["id"]


def test_trace_requires_login(client, users):
    """未登录不可访问追溯链。"""
    doc, _ = _make_doc(client, users, "追溯链未登录")
    assert client.get(f"/api/documents/{doc['id']}/trace").status_code == 401


def test_trace_denies_non_participant(client, users):
    """未被分配的第三方用户不得查看追溯链。"""
    doc, _ = _make_doc(client, users, "追溯链无关人")
    _annotate(client, users, doc, submit=True)
    r = client.get(f"/api/documents/{doc['id']}/trace",
                   headers=users["stu2"]["headers"])
    assert r.status_code == 403, r.text


def test_trace_denies_annotator_before_submit(client, users):
    """标注员提交前不得查看追溯链（避免提前暴露标准答案）。"""
    doc, _ = _make_doc(client, users, "追溯链未提交")
    _annotate(client, users, doc, submit=False)
    r = client.get(f"/api/documents/{doc['id']}/trace",
                   headers=users["stu1"]["headers"])
    assert r.status_code == 403, r.text
    assert "提交" in r.json()["detail"]


def test_trace_allows_annotator_after_submit(client, users):
    """提交后可查看本人版本的追溯链。"""
    doc, _ = _make_doc(client, users, "追溯链已提交")
    vid = _annotate(client, users, doc, submit=True)
    r = client.get(f"/api/documents/{doc['id']}/trace",
                   headers=users["stu1"]["headers"])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["version"]["id"] == vid
    assert [v["id"] for v in data["visible_versions"]] == [vid]
    assert len(data["propositions"]) == 3
    assert data["focus_seq"] == 1


def test_trace_annotator_cannot_pick_other_version(client, users):
    """标注员不得指定他人（标准答案）版本进行追溯。"""
    doc, task = _make_doc(client, users, "追溯链越权版本")
    _annotate(client, users, doc, submit=True)
    th = users["teacher"]["headers"]
    ref = client.get(f"/api/documents/{doc['id']}/my-version", headers=th).json()
    r = client.get(f"/api/documents/{doc['id']}/trace",
                   headers=users["stu1"]["headers"],
                   params={"version_id": ref["id"]})
    assert r.status_code == 403, r.text


def test_trace_manager_sees_all_versions(client, users):
    """裁定者 / 创建者 / 管理员可见全部版本。"""
    doc, _ = _make_doc(client, users, "追溯链管理者")
    _annotate(client, users, doc, submit=True)
    th = users["teacher"]["headers"]
    client.get(f"/api/documents/{doc['id']}/my-version", headers=th)

    r = client.get(f"/api/documents/{doc['id']}/trace", headers=th)
    assert r.status_code == 200, r.text
    assert len(r.json()["visible_versions"]) >= 2

    r2 = client.get(f"/api/documents/{doc['id']}/trace", headers=users["admin"]["headers"])
    assert r2.status_code == 200, r2.text
    assert len(r2.json()["visible_versions"]) >= 2


def test_trace_focus_and_links(client, users):
    """焦点命题与关系链正确：角色按 S 的方向给出。"""
    doc, _ = _make_doc(client, users, "追溯链焦点")
    _annotate(client, users, doc, submit=True)
    h = users["stu1"]["headers"]

    r = client.get(f"/api/documents/{doc['id']}/trace", headers=h,
                   params={"proposition_seq": 1})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["focus_seq"] == 1
    assert data["links"], "焦点命题应至少关联一条关系"
    link = data["links"][0]
    assert link["rel_type"] == "S"
    assert link["expr"] == "S(P1, P2)"
    assert link["role"] == "upstream"        # P1 是 S 的支持方
    assert {p["seq"] for p in link["propositions"]} == {1, 2}

    # P2 在 S 中是被支持方，在 J 中是并列
    r2 = client.get(f"/api/documents/{doc['id']}/trace", headers=h,
                    params={"proposition_seq": 2})
    roles = {l["rel_type"]: l["role"] for l in r2.json()["links"]}
    assert roles["S"] == "downstream"
    assert roles["J"] == "peer"


def test_trace_rejects_unknown_focus(client, users):
    """焦点序号不属于该版本时返回 404。"""
    doc, _ = _make_doc(client, users, "追溯链坏焦点")
    _annotate(client, users, doc, submit=True)
    r = client.get(f"/api/documents/{doc['id']}/trace",
                   headers=users["stu1"]["headers"],
                   params={"proposition_seq": 99})
    assert r.status_code == 404, r.text
