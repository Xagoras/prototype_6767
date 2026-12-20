/**
 * 任务详情页：文档列表、分配总览、阶段流转、入口按钮。
 * 文档列表来源：GET /tasks/{id}/assignments 含 document_name + GET 各文档。
 */
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, errMsg } from '../api/client'
import AuditLogTable from '../components/common/AuditLogTable'
import ConfirmDialog from '../components/common/ConfirmDialog'
import StatusBadge from '../components/common/StatusBadge'
import { useToast } from '../stores/toastStore'
import { useAuthStore } from '../stores/authStore'
import type { Assignment, Document, Task } from '../types'

/** 任务状态的一句话说明（显示在状态徽章旁） */
const taskStatusHint: Record<string, string> = {
  CREATED: '尚未开始标注',
  ANNOTATING: '标注员正在标注',
  ADJUDICATING: '正在汇总差异并定稿',
  OUTPUT: '已锁定，不可再修改',
}

export default function TaskDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const toast = useToast()
  const { user } = useAuthStore()
  const [task, setTask] = useState<Task | null>(null)
  const [docs, setDocs] = useState<Document[]>([])
  const [assigns, setAssigns] = useState<Assignment[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmFinish, setConfirmFinish] = useState(false)

  const isCreator = task && (task.created_by === user?.id || user?.is_admin)

  const load = () => {
    if (!id) return
    api.get<Task>(`/tasks/${id}`).then((r) => setTask(r.data)).catch((e) => setError(errMsg(e)))
    api.get<Assignment[]>(`/tasks/${id}/assignments`).then((r) => setAssigns(r.data)).catch(() => {})
    api.get<Document[]>(`/tasks/${id}/documents`).then((r) => setDocs(r.data)).catch(() => {})
  }
  useEffect(load, [id])

  const changeStatus = async (action: string) => {
    setBusy(true)
    setError('')
    try {
      const r = await api.post(`/tasks/${id}/status`, { action })
      setTask(r.data)
      toast.success('任务阶段已更新')
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setBusy(false)
    }
  }

  const myAssigns = assigns.filter((a) => a.user_id === user?.id)

  /** 当前用户在该文档上的分配角色（创建者/管理员可能没有分配记录） */
  const myRoleOf = (docId: number) =>
    assigns.find((a) => a.document_id === docId && a.user_id === user?.id)?.role

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · {task?.name || '任务'}
        </div>
        <Link to="/" className="link-btn">返回工作台</Link>
      </header>

      <main className="page-body narrow">
        {task && (
          <div className="task-head">
            <div>
              <StatusBadge status={task.status} scope="task" />
              <span style={{ marginLeft: 10, color: 'var(--muted)' }}>{taskStatusHint[task.status]}</span>
            </div>
            <div>
              <span className="meta-chip">指南 {task.guide_version}</span>
              <span className="meta-chip">每文档 {task.annotators_per_doc} 人</span>
              <span className="meta-chip">文档 {task.document_count} 篇</span>
            </div>
            {isCreator && (
              <div className="task-status-actions">
                {task.status === 'CREATED' && (
                  <button className="primary" disabled={busy} onClick={() => changeStatus('start')}>开始标注</button>
                )}
                {task.status === 'ANNOTATING' && (
                  <button className="primary" disabled={busy} onClick={() => changeStatus('to_adjudication')}>进入裁定</button>
                )}
                {task.status === 'ADJUDICATING' && (
                  <button className="primary" disabled={busy} onClick={() => setConfirmFinish(true)}>完成并进入结果输出</button>
                )}
              </div>
            )}
          </div>
        )}

        {error && <div className="error">{error}</div>}

        <h2>我的任务</h2>
        {myAssigns.length === 0 && <div className="empty-hint">暂无分配给您的文档</div>}
        <div className="card-grid">
          {myAssigns.map((a) => (
            <div className="task-card" key={a.id}>
              <div className="task-card-title">{a.document_name || `文档 #${a.document_id}`}</div>
              <div className="task-card-meta">
                <span>角色：{a.role === 'annotator' ? '标注员' : a.role === 'arbiter' ? '裁定者' : '标准答案标注'}</span>
              </div>
              <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
                {a.role === 'annotator' && (
                  <>
                    <button className="link-btn" onClick={() => navigate(`/annotate/${a.document_id}`)}>去标注</button>
                    <button className="link-btn" onClick={() => navigate(`/compare/${a.document_id}`)}>查看比对</button>
                  </>
                )}
                {a.role === 'reference' && (
                  <button className="link-btn" onClick={() => navigate(`/annotate/${a.document_id}`)}>标注标准答案</button>
                )}
                {a.role === 'arbiter' && (
                  <button className="link-btn" onClick={() => navigate(`/adjudicate/${a.document_id}`)}>去裁定</button>
                )}
              </div>
            </div>
          ))}
        </div>

        {isCreator && (
          <>
            <h2>全部文档</h2>
            <div className="card-grid">
              {docs.map((d) => (
                <div className="task-card" key={d.id}>
                  <div className="task-card-title">{d.name}</div>
                  <div className="task-card-meta">
                    <StatusBadge status={d.status} scope="doc" />
                    <span>提取：{d.extraction_method === 'auto' ? '自动' : '人工'}</span>
                  </div>
                  <div style={{ marginTop: 10, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {myRoleOf(d.id) === 'annotator' && (
                      <button className="link-btn" onClick={() => navigate(`/annotate/${d.id}`)}>去标注</button>
                    )}
                    {myRoleOf(d.id) === 'reference' && (
                      <button className="link-btn" onClick={() => navigate(`/annotate/${d.id}`)}>标注标准答案</button>
                    )}
                    <button className="link-btn" onClick={() => navigate(`/adjudicate/${d.id}`)}>
                      {myRoleOf(d.id) ? '查看版本与差异' : '去裁定'}
                    </button>
                    <button className="link-btn" onClick={() => navigate(`/exports/${task?.id}?doc=${d.id}`)}>导出</button>
                  </div>
                </div>
              ))}
              {docs.length === 0 && <div className="empty-hint">暂无文档</div>}
            </div>

            <h2>分配总览</h2>
            <div className="table-wrap">
              <table className="simple-table">
                <thead><tr><th>文档</th><th>用户</th><th>角色</th></tr></thead>
                <tbody>
                  {assigns.map((a) => (
                    <tr key={a.id}>
                      <td>{a.document_name || `#${a.document_id}`}</td>
                      <td>{a.display_name || a.username}</td>
                      <td>{a.role === 'annotator' ? '标注员' : a.role === 'arbiter' ? '裁定者' : '标准答案标注'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{ marginTop: 12 }}>
              <Link to="/tasks/new" className="link-btn">＋ 新建任务</Link>
            </div>
          </>
        )}

        <h2 style={{ marginTop: 24 }}>操作日志</h2>
        <AuditLogTable taskId={task?.id} limit={30} />
      </main>

      <ConfirmDialog
        open={confirmFinish}
        title="确认完成任务？"
        danger
        confirmText="确认完成"
        message="任务将进入「结果输出」阶段，该阶段不可回退到标注或裁定；此时尚未定稿的文档将无法再走裁定流程。"
        onConfirm={() => { setConfirmFinish(false); void changeStatus('finish') }}
        onCancel={() => setConfirmFinish(false)}
      />
    </div>
  )
}
