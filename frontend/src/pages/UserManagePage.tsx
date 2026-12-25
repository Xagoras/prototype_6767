import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { errMsg, usersApi } from '../api/client'
import { useAuthStore } from '../stores/authStore'
import type { User } from '../types'

const roleOptions = [
  { code: 'system_admin', label: '系统管理员' },
  { code: 'project_manager', label: '项目负责人' },
  { code: 'annotator', label: '标注员' },
  { code: 'practice_student', label: '练习学生' },
] as const

export default function UserManagePage() {
  const currentUser = useAuthStore((state) => state.user)
  const [users, setUsers] = useState<User[]>([])
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('demo123')
  const [roles, setRoles] = useState<string[]>([])
  const [canAdjudicate, setCanAdjudicate] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const loadUsers = async () => {
    try {
      const response = await usersApi.list()
      setUsers(response.data)
    } catch (reason) {
      setError(errMsg(reason))
    }
  }

  useEffect(() => { void loadUsers() }, [])

  const createUser = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await usersApi.create({ username, display_name: displayName, password, roles, can_adjudicate: canAdjudicate })
      setUsername('')
      setDisplayName('')
      setPassword('demo123')
      setRoles([])
      setCanAdjudicate(false)
      setMessage('账号已创建')
      await loadUsers()
    } catch (reason) {
      setError(errMsg(reason))
    } finally {
      setBusy(false)
    }
  }

  const updateUser = async (user: User, changes: { roles?: string[]; can_adjudicate?: boolean; is_active?: boolean }) => {
    setError('')
    try {
      const response = await usersApi.update(user.id, changes)
      setUsers((current) => current.map((item) => item.id === user.id ? response.data : item))
    } catch (reason) {
      setError(errMsg(reason))
    }
  }

  const toggleRole = (user: User, role: User['roles'][number]) => {
    const current = user.roles ?? []
    const next = current.includes(role) ? current.filter((value) => value !== role) : [...current, role]
    void updateUser(user, { roles: next })
  }

  return (
    <div className="page">
      <header className="topbar"><div className="brand">账号与角色</div><div className="topbar-right"><span className="user-name">角色按账号叠加，裁定为独立附加权限</span><Link to="/" className="link-btn">返回工作台</Link></div></header>
      <main className="page-body">
        <section className="user-create-section">
          <div className="section-heading"><div><span className="eyebrow">IDENTITY CONTROL</span><h2>新增账号</h2></div><span className="muted-note">新账号默认启用，权限可组合</span></div>
          <form className="user-create-form" onSubmit={(event) => void createUser(event)}>
            <label className="form-row"><span>登录账号</span><input value={username} onChange={(event) => setUsername(event.target.value)} minLength={2} required /></label>
            <label className="form-row"><span>显示名称</span><input value={displayName} onChange={(event) => setDisplayName(event.target.value)} placeholder="可留空，默认使用账号名" /></label>
            <label className="form-row"><span>初始密码</span><input type="password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={4} required /></label>
            <div className="role-checkboxes">
              {roleOptions.map((role) => <label key={role.code}><input type="checkbox" checked={roles.includes(role.code)} onChange={() => setRoles((current) => current.includes(role.code) ? current.filter((item) => item !== role.code) : [...current, role.code])} />{role.label}</label>)}
              <label className="adjudicator-option"><input type="checkbox" checked={canAdjudicate} onChange={(event) => setCanAdjudicate(event.target.checked)} />附加裁定权限</label>
            </div>
            <button className="primary" disabled={busy}>{busy ? '创建中…' : '创建账号'}</button>
          </form>
          {message && <div className="inline-success">{message}</div>}
          {error && <div className="error">{error}</div>}
        </section>

        <section>
          <div className="section-heading"><div><span className="eyebrow">ACCOUNT DIRECTORY</span><h2>账号权限清单</h2></div><span className="muted-note">系统管理员拥有全部管理权限</span></div>
          <div className="table-wrap">
            <table className="simple-table user-table">
              <thead><tr><th>账号</th><th>角色（可多选）</th><th>裁定权限</th><th>状态</th><th>管理</th></tr></thead>
              <tbody>{users.map((user) => (
                <tr key={user.id}>
                  <td><b>{user.display_name || user.username}</b><small>{user.username}{user.is_admin ? ' · 系统管理员' : ''}</small></td>
                  <td><div className="role-cell">{user.is_admin && <span className="role-fixed">超级管理员</span>}{roleOptions.filter((role) => !user.is_admin || role.code !== 'system_admin').map((role) => <label key={role.code}><input type="checkbox" checked={(user.roles ?? []).includes(role.code)} onChange={() => toggleRole(user, role.code)} />{role.label}</label>)}</div></td>
                  <td><label className="table-check"><input type="checkbox" checked={user.is_admin || user.can_adjudicate} disabled={user.is_admin} onChange={(event) => void updateUser(user, { can_adjudicate: event.target.checked })} />{user.is_admin ? '默认拥有' : '允许裁定'}</label></td>
                  <td><span className={`account-status ${user.is_active ? 'enabled' : 'disabled'}`}>{user.is_active ? '启用中' : '已停用'}</span></td>
                  <td><button className="link-btn" disabled={user.id === currentUser?.id} onClick={() => void updateUser(user, { is_active: !user.is_active })}>{user.is_active ? '停用' : '启用'}</button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  )
}