/**
 * 操作日志表（评审报告 4.4 第 10 条）：谁在什么时候做了什么。
 * 数据来自 /audit-logs（管理员全局、任务创建者本任务、其他人仅本人）。
 */
import { useEffect, useState } from 'react'
import { api, errMsg } from '../../api/client'
import { ACTION_LABEL } from '../../utils/auditLabels'
import type { AuditLogEntry } from '../../types'

interface Props {
  taskId?: number
  documentId?: number
  /** 最多显示条数 */
  limit?: number
  title?: string
}

export default function AuditLogTable({ taskId, documentId, limit = 50, title }: Props) {
  const [rows, setRows] = useState<AuditLogEntry[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    api.get<AuditLogEntry[]>('/audit-logs', {
      params: { task_id: taskId, document_id: documentId, limit },
    })
      .then((r) => { if (alive) setRows(r.data) })
      .catch((e) => { if (alive) setError(errMsg(e)) })
    return () => { alive = false }
  }, [taskId, documentId, limit])

  if (error) return <div className="muted-note">操作日志不可用：{error}</div>
  if (rows.length === 0) {
    return <div className="muted-note">暂无操作日志。</div>
  }

  return (
    <div className="table-wrap">
      {title && <h3 className="audit-title">{title}</h3>}
      <table className="simple-table">
        <thead>
          <tr><th>时间</th><th>操作人</th><th>动作</th><th>说明</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.created_at.replace('T', ' ').slice(0, 19)}</td>
              <td>{r.username ?? '—'}</td>
              <td><span className="audit-action">{ACTION_LABEL[r.action] ?? r.action}</span></td>
              <td>{r.summary}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
