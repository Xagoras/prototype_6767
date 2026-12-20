/**
 * 讲解模式面板（评审报告 4.3 第 7 条）：
 * 展示标准答案版本的逐条讲评（考点 / 法律依据 / 易错点），
 * 让"差异为什么是差异"可直接读出。
 *
 * 数据来自 /documents/{id}/teaching：标注员须已提交后才可见，
 * 与 /compare 的既有约束一致。
 */
import { useEffect, useState } from 'react'
import { api, errMsg } from '../../api/client'
import type { TeachingPayload } from '../../types'

interface Props {
  documentId: number
  /** 需要高亮的参考侧序号（差异清单联动） */
  highlightSeqs?: number[]
  /** 与"我的标注"的对应序号：参考侧 seq → 本人侧 seq（用于标注"对应我的第 N 条"） */
  seqMap?: Record<number, number>
}

export default function TeachingPanel({ documentId, highlightSeqs, seqMap }: Props) {
  const [data, setData] = useState<TeachingPayload | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    api.get<TeachingPayload>(`/documents/${documentId}/teaching`)
      .then((r) => { if (alive) setData(r.data) })
      .catch((e) => { if (alive) setError(errMsg(e)) })
    return () => { alive = false }
  }, [documentId])

  if (error) return <div className="teach-panel muted-note">讲解模式不可用：{error}</div>
  if (!data) return <div className="teach-panel muted-note">讲评加载中…</div>

  const notes = data.notes.filter(
    (n) => n.teaching_point || n.legal_basis || n.pitfall)
  if (notes.length === 0) {
    return (
      <div className="teach-panel muted-note">
        该标准答案尚未写讲评（教师可在标注页「写讲评」中补充）。
      </div>
    )
  }

  const highlights = new Set(highlightSeqs ?? [])

  return (
    <div className="teach-panel">
      <div className="teach-panel-head">
        <b>讲解模式</b>
        <span className="muted-note">
          {data.annotator_name ?? '标准答案'}（{data.kind === 'final' ? '最终版' : '标准答案'}）
          共 {notes.length} 条讲评
        </span>
      </div>
      <div className="teach-list">
        {notes.map((n) => {
          const mine = seqMap?.[n.seq]
          return (
            <div key={n.seq}
              className={`teach-item${highlights.has(n.seq) ? ' hit' : ''}`}>
              <div className="teach-item-head">
                <span className="teach-seq">P{n.seq}</span>
                <span className="teach-type">{n.type_code ?? '未标类型'}</span>
                {mine != null && <span className="teach-mine">对应我的第 {mine} 条</span>}
              </div>
              <div className="teach-text">{n.text}</div>
              {n.teaching_point && (
                <div className="teach-row"><span className="teach-key">考点</span>{n.teaching_point}</div>
              )}
              {n.legal_basis && (
                <div className="teach-row"><span className="teach-key">依据</span>{n.legal_basis}</div>
              )}
              {n.pitfall && (
                <div className="teach-row"><span className="teach-key">易错</span>{n.pitfall}</div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
