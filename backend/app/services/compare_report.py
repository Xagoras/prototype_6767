"""比对报告（HTML）生成：教学支持的核心交付物。

把"双人标注差异 + 颗粒度差异率 + 关系差异 + 裁定理由 + 版本谱系"打包成
一份可离线打开、可打印为 PDF 的单文件 HTML（样式内联，无外部依赖）。

与最终版导出的区别：比对报告**不锁定文档**——它是教学辅助材料，
不应因为教师取一份报告就把文书锁死。
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import (
    Adjudication, AnnotationVersion, Document, Guide, Proposition, RelationNode, Task, User,
)
from .diff import (
    align_map, align_propositions, build_prop_rows, diff_relations, granularity_rate,
)

GRANULARITY_THRESHOLD = 0.10

_CSS = """
:root { --ink:#1f2328; --muted:#6b7280; --line:#e5e7eb; --accent:#8c2f39;
        --warn:#b45309; --bg:#ffffff; }
* { box-sizing: border-box; }
body { font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: var(--ink);
       margin: 0; padding: 32px 40px; line-height: 1.6; background: var(--bg); }
h1 { font-size: 22px; margin: 0 0 4px; }
h2 { font-size: 16px; margin: 28px 0 10px; padding-left: 9px;
     border-left: 3px solid var(--accent); }
.sub { color: var(--muted); font-size: 13px; margin-bottom: 18px; }
.cards { display: flex; flex-wrap: wrap; gap: 12px; margin: 14px 0 6px; }
.card { border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; min-width: 130px; }
.card .k { color: var(--muted); font-size: 12px; }
.card .v { font-size: 19px; font-weight: 600; }
.card.over .v { color: var(--warn); }
table { border-collapse: collapse; width: 100%; font-size: 13px; margin: 8px 0 4px; }
th, td { border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: #f6f7f9; font-weight: 600; }
td.num { text-align: center; color: var(--muted); width: 46px; }
.tag { display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 10px;
       background: #eef1f5; color: #374151; margin-right: 4px; }
.tag.type { background: #fdeaea; color: #8c2f39; }
.tag.sub { background: #fff3e0; color: #b45309; }
.tag.ok { background: #e7f6ec; color: #15803d; }
.note { color: var(--muted); font-size: 12px; margin-top: 4px; }
.foot { margin-top: 34px; padding-top: 12px; border-top: 1px solid var(--line);
        color: var(--muted); font-size: 12px; }
@media print { body { padding: 0; } h2 { break-after: avoid; } table { break-inside: avoid; } }
"""


def _esc(text: str | None) -> str:
    if not text:
        return ""
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _load_props(db: Session, version_id: int) -> list[Proposition]:
    return (db.query(Proposition)
            .filter(Proposition.version_id == version_id)
            .order_by(Proposition.char_start).all())


def _load_rels(db: Session, version_id: int) -> list[RelationNode]:
    return (db.query(RelationNode)
            .filter(RelationNode.version_id == version_id)
            .order_by(RelationNode.id).all())


def _rel_exprs(rels: list[RelationNode], id_to_seq: dict[int, int]) -> list[dict]:
    def render(rid: int) -> str:
        for r in rels:
            if r.id == rid:
                parts = []
                for a in r.args:
                    if a["kind"] == "P":
                        parts.append(f"P{id_to_seq.get(a['id'], '?')}")
                    else:
                        parts.append(render(a["id"]))
                return f"{r.rel_type}({', '.join(parts)})"
        return "?"

    out = []
    for r in rels:
        parts = []
        for a in r.args:
            if a["kind"] == "P":
                parts.append(f"P{id_to_seq.get(a['id'], '?')}")
            else:
                parts.append(render(a["id"]))
        out.append({"rel_type": r.rel_type, "expr": f"{r.rel_type}({', '.join(parts)})"})
    return out


def _kind_label(kind: str) -> str:
    return {"normal": "普通标注", "reference": "标准答案",
            "final": "最终版"}.get(kind, kind)


_CAT_LABEL = {
    "identical": "一致", "boundary": "边界不同", "type": "类型不同",
    "subtype": "子类型不同", "edited_text": "文字已编辑",
    "only_a": "仅基准有", "only_b": "仅本版有",
    "type_rel": "关系类型不同", "direction": "方向不同", "nested": "嵌套不同",
    "missing": "本版缺失", "extra": "本版多出",
}


def build_compare_report(db: Session, doc: Document) -> str:
    """生成比对报告 HTML（单文件、内联样式）。"""
    versions = (db.query(AnnotationVersion)
                .filter(AnnotationVersion.document_id == doc.id)
                .order_by(AnnotationVersion.id).all())
    if not versions:
        return "<p>该文档尚无任何标注版本。</p>"

    base = (next((v for v in versions if v.kind == "reference"), None)
            or next((v for v in versions if v.kind == "final"), None)
            or versions[0])
    base_props = _load_props(db, base.id)
    base_rows = build_prop_rows(base_props)
    base_id_to_seq = {p.id: s for s, p in enumerate(base_props, start=1)}
    base_rels = _rel_exprs(_load_rels(db, base.id), base_id_to_seq)

    task = db.get(Task, doc.task_id)
    guide = db.get(Guide, task.guide_id) if task else None
    base_user = db.get(User, base.annotator_id)
    base_name = (base_user.display_name or base_user.username) if base_user else "—"

    parts: list[str] = []
    parts.append(f"<h1>标注比对报告 · {html_escape(doc.name)}</h1>")
    parts.append(
        f"<div class='sub'>任务：{html_escape(task.name if task else '—')} ｜ "
        f"指南版本：{html_escape(doc.guide_version_snapshot or '—')} ｜ "
        f"基准版本：{html_escape(base_name)}（{_kind_label(base.kind)}）｜ "
        f"生成时间：{datetime.now(timezone.utc).astimezone().strftime('%Y-%m-%d %H:%M')}</div>"
    )

    # 概览
    max_rate = 0.0
    for v in versions:
        if v.id == base.id:
            continue
        rate = granularity_rate(base_rows, build_prop_rows(_load_props(db, v.id)))
        if rate:
            max_rate = max(max_rate, rate)
    cards = [
        ("参与版本", str(len(versions))),
        ("基准要素数", str(len(base_props))),
        ("基准关系数", str(len(base_rels))),
        ("最大颗粒度差异率", f"{round(max_rate * 100, 1)}%",
         max_rate > GRANULARITY_THRESHOLD),
    ]
    parts.append("<div class='cards'>")
    for item in cards:
        cls = " class='card over'" if len(item) > 2 else " class='card'"
        k, v = item[0], item[1]
        parts.append(f"<div{cls}><div class='k'>{html_escape(k)}</div>"
                     f"<div class='v'>{html_escape(v)}</div></div>")
    parts.append("</div>")
    if max_rate > GRANULARITY_THRESHOLD:
        parts.append(
            f"<div class='note'>⚠ 存在颗粒度差异率超过 "
            f"{int(GRANULARITY_THRESHOLD * 100)}% 阈值的版本，"
            f"差异清单中标注为「边界不同」的要素需重点复核。</div>")

    # 版本谱系
    parts.append("<h2>一、版本谱系</h2>")
    parts.append("<table><tr><th>版本</th><th>类型</th><th>标注人</th><th>状态</th>"
                 "<th>要素数</th><th>关系数</th><th>提交时间</th></tr>")
    for v in versions:
        u = db.get(User, v.annotator_id)
        props = db.query(Proposition).filter(Proposition.version_id == v.id).count()
        rels = db.query(RelationNode).filter(RelationNode.version_id == v.id).count()
        submitted = v.submitted_at.astimezone().strftime("%Y-%m-%d %H:%M") if v.submitted_at else "—"
        parts.append(
            f"<tr><td>V{v.id}{'（基准）' if v.id == base.id else ''}</td>"
            f"<td><span class='tag'>{_kind_label(v.kind)}</span></td>"
            f"<td>{html_escape((u.display_name or u.username) if u else '—')}</td>"
            f"<td>{'已提交' if v.status == 'submitted' else '草稿'}</td>"
            f"<td class='num'>{props}</td><td class='num'>{rels}</td>"
            f"<td>{submitted}</td></tr>")
    parts.append("</table>")

    # 逐版本差异
    parts.append("<h2>二、逐版本差异清单</h2>")
    for v in versions:
        if v.id == base.id:
            continue
        u = db.get(User, v.annotator_id)
        props = _load_props(db, v.id)
        rows = build_prop_rows(props)
        id_to_seq = {p.id: s for s, p in enumerate(props, start=1)}
        rel_exprs = _rel_exprs(_load_rels(db, v.id), id_to_seq)
        rate = granularity_rate(base_rows, rows)
        diffs = align_propositions(base_rows, rows)
        rel_diffs = diff_relations(base_rels, rel_exprs, align_map(base_rows, rows))
        name = (u.display_name or u.username) if u else "—"

        parts.append(f"<h3>（{_kind_label(v.kind)}）{html_escape(name)}"
                     f"　颗粒度差异率 {round((rate or 0) * 100, 1)}%"
                     f"{' ⚠ 超过 10% 阈值' if (rate or 0) > GRANULARITY_THRESHOLD else ''}</h3>")
        if not diffs and not rel_diffs:
            parts.append("<p class='note'>与基准版本完全一致。</p>")
            continue
        if diffs:
            parts.append("<table><tr><th>差异</th><th>基准要素</th><th>本版要素</th>"
                         "<th>基准类型</th><th>本版类型</th><th>要素文本</th></tr>")
            for d in diffs:
                a, b = d.get("a"), d.get("b")
                cat = d["category"]
                a_type = f"{a.type_code or '—'}"
                if a and a.subtype_code:
                    a_type += f" / {a.subtype_code}"
                b_type = f"{b.type_code or '—'}" if b else "—"
                if b and b.subtype_code:
                    b_type += f" / {b.subtype_code}"
                parts.append(
                    f"<tr><td><span class='tag'>{_CAT_LABEL.get(cat, cat)}</span></td>"
                    f"<td class='num'>{a.seq if a else '—'}</td>"
                    f"<td class='num'>{b.seq if b else '—'}</td>"
                    f"<td>{html_escape(a_type)}</td><td>{html_escape(b_type)}</td>"
                    f"<td>{html_escape((b or a).text if (b or a) else '')}</td></tr>")
            parts.append("</table>")
        if rel_diffs:
            parts.append("<table><tr><th>关系差异</th><th>基准表达式</th>"
                         "<th>本版表达式</th></tr>")
            for d in rel_diffs:
                parts.append(
                    f"<tr><td><span class='tag'>{_CAT_LABEL.get(d['category'], d['category'])}</span></td>"
                    f"<td>{html_escape(d.get('a_expr') or '—')}</td>"
                    f"<td>{html_escape(d.get('b_expr') or '—')}</td></tr>")
            parts.append("</table>")

    # 裁定记录
    adjs = (db.query(Adjudication)
            .filter(Adjudication.document_id == doc.id)
            .order_by(Adjudication.id).all())
    parts.append("<h2>三、裁定记录</h2>")
    if not adjs:
        parts.append("<p class='note'>暂无裁定记录。</p>")
    else:
        parts.append("<table><tr><th>时间</th><th>裁定人</th><th>最终版</th>"
                     "<th>依据版本</th><th>理由</th></tr>")
        for a in adjs:
            u = db.get(User, a.adjudicator_id)
            when = a.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
            parts.append(
                f"<tr><td>{when}</td>"
                f"<td>{html_escape((u.display_name or u.username) if u else '—')}</td>"
                f"<td>V{a.final_version_id}</td><td>V{a.chosen_base_version_id or '—'}</td>"
                f"<td>{html_escape(a.note or '—')}</td></tr>")
        parts.append("</table>")

    parts.append(
        "<div class='foot'>本报告由法律论证标注系统自动生成，数据来源于该文书"
        "各标注版本的真实比对结果；颗粒度差异率按命题覆盖区间的字符级 Jaccard 差异计算，"
        "10% 为提示阈值，不阻断流程。</div>")

    body = "\n".join(parts)
    return (f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
            f"<title>标注比对报告 · {html_escape(doc.name)}</title>"
            f"<style>{_CSS}</style></head><body>{body}</body></html>")


def html_escape(text: str | None) -> str:
    return _esc(text)
