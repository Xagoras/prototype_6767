/**
 * 一致性反馈卡（评审报告 4.3 第 8 条）：
 * 标注员提交后可见"我与标准答案差在哪"——统计量 + 差异定位。
 * 后端只返回本人已提交后的差异数据（不整体泄露标准答案）。
 */
import { useEffect, useState } from 'react'
import { api, errMsg } from '../../api/client'
import type { ConsistencyPayload } from '../../types'

interface Props {
  documentId: number
}

const CAT_LABEL: Record<string, string> = {
  identical: '一致',
  boundary: '边界不同',
  type: '类型不同',
  subtype: '子类型不同',
  edited_text: '文字已编辑',
  only_ref: '标准答案有、我漏标',
  only_mine: '我多标',
  missing: '关系缺失',
  extra: '关系多出',
  direction: '方向不同',
  nested: '嵌套不同',
}

export default function ConsistencyCard({ documentId }: Props) {
  const [data, setData] = useState<ConsistencyPayload | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    api.get<ConsistencyPayload>(`/documents/${documentId}/consistency`)
      .then((r) => { if (alive) setData(r.data) })
      .catch((e) => { if (alive) setError(errMsg(e)) })
    return () => { alive = false }
  }, [documentId])

  if (error) {
    // 未提交 / 非标注员 / 无标准答案：静默降级，不打扰用户
    return null
  }
  if (!data) return null

  const diffCount = data.items.length
  const relDiffCount = data.relation_items.length

  return (
    <section className="consistency-card">
      <div className="consistency-head">
        <b>一致性反馈</b>
        <span className="muted-note">
          与 {data.reference_annotator ?? '标准答案'} 的标准答案比对（提交后可见）
        </span>
      </div>
      <div className="consistency-stats">
        <div className="consistency-stat">
          <span className="k">要素类型一致率</span>
          <span className="v">
            {data.type_match_rate != null ? `${Math.round(data.type_match_rate * 100)}%` : '—'}
          </span>
        </div>
        <div className={`consistency-stat${data.threshold_exceeded ? ' over' : ''}`}>
          <span className="k">颗粒度差异率</span>
          <span className="v">
            {data.granularity_rate != null ? `${Math.round(data.granularity_rate * 100)}%` : '—'}
          </span>
        </div>
        <div className="consistency-stat">
          <span className="k">要素差异</span>
          <span className="v">{diffCount} 处</span>
        </div>
        <div className="consistency-stat">
          <span className="k">关系差异</span>
          <span className="v">{relDiffCount} 处</span>
        </div>
      </div>
      {data.threshold_exceeded && (
        <div className="warn-box">
          ⚠ 颗粒度差异率超过 10% 阈值：你的要素切分与标准答案的切分范围差别较大，
          建议复核切割位置。
        </div>
      )}
      {diffCount > 0 && (
        <div className="consistency-list">
          {data.items.map((it, i) => (
            <div key={i} className="consistency-item">
              <span className="consistency-cat">{CAT_LABEL[it.category] ?? it.category}</span>
              {it.my_seq != null && <span className="consistency-seq">我的 P{it.my_seq}</span>}
              {it.ref_seq != null && <span className="consistency-seq">标准 P{it.ref_seq}</span>}
              <span className="consistency-types">
                {it.my_type ?? '未标'} → {it.ref_type ?? '未标'}
              </span>
              <span className="consistency-text">{it.my_text ?? it.ref_text ?? ''}</span>
            </div>
          ))}
        </div>
      )}
      {relDiffCount > 0 && (
        <div className="consistency-list">
          {data.relation_items.map((it, i) => (
            <div key={i} className="consistency-item">
              <span className="consistency-cat">{CAT_LABEL[it.category] ?? it.category}</span>
              <span className="consistency-types">
                {it.my_expr ?? '（无）'} vs {it.ref_expr ?? '（无）'}
              </span>
            </div>
          ))}
        </div>
      )}
      {diffCount === 0 && relDiffCount === 0 && (
        <div className="consistency-ok">与标准答案完全一致，无差异。</div>
      )}
    </section>
  )
}
