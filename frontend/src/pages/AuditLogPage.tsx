/**
 * 操作日志页（管理员全局视图 / 普通用户本人视图）。
 * 路由：/audit-logs
 */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errMsg } from '../api/client'
import { ACTION_LABEL } from '../utils/auditLabels'
import type { AuditLogEntry } from '../types'

export default function AuditLogPage() {
  const [rows, setRows] = useState<AuditLogEntry[]>([])
  const [action, setAction] = useState<string>('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    api.get<AuditLogEntry[]>('/audit-logs', {
      params: { action: action || undefined, limit: 300 },
    })
      .then((r) => { if (alive) setRows(r.data) })
      .catch((e) => { if (alive) setError(errMsg(e)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [action])

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · 操作日志
        </div>
        <div className="topbar-right">
          <select value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">全部动作</option>
            {Object.entries(ACTION_LABEL).map(([code, label]) => (
              <option key={code} value={code}>{label}</option>
            ))}
          </select>
          <Link to="/" className="link-btn">返回工作台</Link>
        </div>
      </header>

      <main className="page-body narrow">
        <h2>操作日志</h2>
        <p className="muted-note">
          记录登录、任务创建与流转、分配、提交、裁定、导出与讲评编辑。
          管理员可见全部；其他用户仅可见本人操作。
        </p>
        {error && <div className="error">{error}</div>}
        {loading ? (
          <div className="empty-hint">加载中…</div>
        ) : rows.length === 0 ? (
          <div className="empty-hint">暂无操作日志。</div>
        ) : (
          <div className="table-wrap">
            <table className="simple-table">
              <thead>
                <tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>说明</th></tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{r.created_at.replace('T', ' ').slice(0, 19)}</td>
                    <td>{r.username ?? '—'}</td>
                    <td><span className="audit-action">{ACTION_LABEL[r.action] ?? r.action}</span></td>
                    <td>{r.target_type}{r.target_id ? ` #${r.target_id}` : ''}</td>
                    <td>{r.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  )
}
