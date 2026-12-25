/**
 * 工作台首页：任务卡片 + "我的待标注"队列（M2 后接入真实数据）。
 */
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, errMsg } from '../api/client'
import StatusBadge from '../components/common/StatusBadge'
import { useAuthStore } from '../stores/authStore'
import { hasPermission } from '../utils/rolePermissions'
import type { Assignment, Guide, Task } from '../types'

export default function DashboardPage() {
  const navigate = useNavigate()
  const { user, logout } = useAuthStore()
  const canManage = hasPermission(user, 'manage')
  const isAdmin = hasPermission(user, 'admin')
  const [tasks, setTasks] = useState<Task[]>([])
  const [myAssigns, setMyAssigns] = useState<Assignment[]>([])
  const [activeGuide, setActiveGuide] = useState<Guide | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .get<Task[]>('/tasks')
      .then((r) => setTasks(r.data))
      .catch((e) => setError(errMsg(e)))
    api
      .get<Assignment[]>('/me/assignments')
      .then((r) => setMyAssigns(r.data))
      .catch(() => {})
    api
      .get<Guide[]>('/guides')
      .then((r) => setActiveGuide(r.data.find((g) => g.is_active) ?? null))
      .catch(() => {})
  }, [])

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">法律论证标注系统</div>
        <div className="topbar-right">
          <span className="user-name">
            {user?.display_name || user?.username}
            {user?.is_admin && <em className="admin-tag">管理员</em>}
          </span>
          {canManage && <Link to="/guides" className="link-btn">标注指南</Link>}
          {canManage && <Link to="/tasks/new" className="link-btn primary-link">＋ 创建任务</Link>}
          <button className="link-btn" onClick={() => { logout(); navigate('/login') }}>
            退出
          </button>
        </div>
      </header>

      <main className="page-body">
        <section className="onboard-card">
          <div className="onboard-head">
            <b>三步上手</b>
            <span className="onboard-guide">
              当前激活指南：{activeGuide ? `${activeGuide.version} — ${activeGuide.name || '未命名'}` : '暂无（由管理员在「标注指南」中设置）'}
            </span>
          </div>
          <ol className="onboard-steps">
            <li>
              <span className="onboard-num">1</span>
              <span>
                <b>领取任务</b>
                <em>在下方「我的任务队列」点击「下一条」，系统按分配结果给出待标注文书</em>
              </span>
            </li>
            <li>
              <span className="onboard-num">2</span>
              <span>
                <b>划选并标注</b>
                <em>在原文拖选文字 → 选择标签类型 → 在中栏建立支持/反驳关系</em>
              </span>
            </li>
            <li>
              <span className="onboard-num">3</span>
              <span>
                <b>提交</b>
                <em>保存成功后点「提交标注」，版本转为只读并进入比对与裁定环节</em>
              </span>
            </li>
          </ol>
          <div className="onboard-links">
            {canManage && <Link to="/guides" className="link-btn">查看标注指南</Link>}
            {canManage && <Link to="/tasks/new" className="link-btn">创建标注任务</Link>}
            {isAdmin && <Link to="/api-docs" className="link-btn">接口契约</Link>}
            {isAdmin && <Link to="/architecture" className="link-btn">架构自述</Link>}
            {isAdmin && <Link to="/audit-logs" className="link-btn">操作日志</Link>}
          </div>
        </section>

        <section>
          <h2>标注任务</h2>
          {error && <div className="error">{error}</div>}
          {tasks.length === 0 && !error && (
            <div className="empty-hint">
              暂无任务。{canManage ? <><Link to="/tasks/new">创建第一个标注任务</Link>，或等待管理员分配。</> : '等待项目负责人分配任务。'}
            </div>
          )}
          <div className="card-grid">
            {tasks.map((t) => (
              <Link to={`/tasks/${t.id}`} key={t.id} className="task-card">
                <div className="task-card-title">{t.name}</div>
                <div className="task-card-meta">
                  <StatusBadge status={t.status} scope="task" />
                  <span>创建于 {t.created_at.slice(0, 10)}</span>
                </div>
              </Link>
            ))}
          </div>
        </section>

        <section>
          <h2>我的任务队列</h2>
          {myAssigns.length === 0 && (
            <div className="empty-hint">暂无分配给您的文档，等待管理员分配即可（点击"下一条"获取分配任务）</div>
          )}
          <div className="card-grid">
            {myAssigns.map((a) => (
              <div className="task-card" key={a.id}>
                <div className="task-card-title">{a.document_name || `文档 #${a.document_id}`}</div>
                <div className="task-card-meta">
                  <span>{a.role === 'annotator' ? '标注员' : a.role === 'arbiter' ? '裁定者' : '标准答案标注'}</span>
                  <span>{a.assigned_at.slice(0, 10)}</span>
                </div>
                <div style={{ marginTop: 10 }}>
                  {a.role !== 'arbiter' ? (
                    <button className="primary" onClick={() => navigate(`/annotate/${a.document_id}`)}>
                      {a.role === 'reference' ? '标注标准答案 →' : '下一条 →'}
                    </button>
                  ) : (
                    <button className="primary" onClick={() => navigate(`/adjudicate/${a.document_id}`)}>
                      去裁定 →
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  )
}
