import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuthStore } from '../../stores/authStore'
import { hasPermission, homeForUser } from '../../utils/rolePermissions'

const demoAccounts = [
  { username: 'admin', label: '系统管理员' },
  { username: 'teacher', label: '项目负责人' },
  { username: 'stu1', label: '标注员甲' },
  { username: 'stu2', label: '标注员乙' },
  { username: 'arbiter', label: '独立裁定员' },
  { username: 'practice', label: '练习学生' },
]

export default function WorkspaceShell() {
  const navigate = useNavigate()
  const { user, logout, switchDemoAccount } = useAuthStore()
  const [switchError, setSwitchError] = useState('')
  const admin = hasPermission(user, 'admin')
  const isPracticeOnly = !!user?.roles?.includes('practice_student') && !hasPermission(user, 'work')
  const links = [
    { to: '/', label: '工作台', permission: 'work' as const, end: true },
    { to: '/tasks/new', label: '创建任务', permission: 'manage' as const },
    { to: '/guides', label: '指南与标签', permission: 'manage' as const },
    { to: '/users', label: '账号与角色', permission: 'admin' as const },
    { to: '/practice', label: '学生练习', permission: 'practice' as const },
    { to: '/api-docs', label: '接口契约', permission: 'admin' as const },
    { to: '/architecture', label: '系统架构', permission: 'admin' as const },
    { to: '/audit-logs', label: '操作审计', permission: 'admin' as const },
  ].filter((item) => hasPermission(user, item.permission))

  const changeAccount = async (username: string) => {
    setSwitchError('')
    try {
      await switchDemoAccount(username)
      navigate(homeForUser(useAuthStore.getState().user))
    } catch {
      setSwitchError('无法切换演示账号，请确认已导入演示数据')
    }
  }

  return (
    <div className={`workspace-shell${isPracticeOnly ? ' practice-shell' : ''}`}>
      <aside className="workspace-sidebar">
        <NavLink to={homeForUser(user)} className="workspace-brand">
          <span className="brand-mark">法</span>
          <span><b>论证标注</b><small>LEGAL REASONING</small></span>
        </NavLink>
        <div className="sidebar-caption">工作空间</div>
        <nav className="workspace-nav" aria-label="主导航">
          {links.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => `workspace-nav-link${isActive ? ' active' : ''}`}>
              <span className="nav-marker" />{item.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-account">
          <div className="account-label">当前账号</div>
          <div className="account-name">{user?.display_name || user?.username}</div>
          <div className="account-role">{admin ? '系统管理员' : user?.roles?.map((role) => ({
            system_admin: '系统管理员', project_manager: '项目负责人', annotator: '标注员', practice_student: '练习学生',
          }[role] ?? role)).join(' · ') || (user?.can_adjudicate ? '裁定权限' : '未分配角色')}{user?.can_adjudicate && !admin ? ' · 裁定权限' : ''}</div>
          <label className="demo-switch-label" htmlFor="demo-account">演示账号切换</label>
          <select id="demo-account" value={user?.username ?? ''} onChange={(event) => void changeAccount(event.target.value)}>
            {demoAccounts.map((account) => <option key={account.username} value={account.username}>{account.label}</option>)}
          </select>
          {switchError && <div className="sidebar-error">{switchError}</div>}
          <button className="sidebar-logout" onClick={() => { logout(); navigate('/login') }}>退出登录</button>
        </div>
      </aside>
      <div className="workspace-content">
        <Outlet />
      </div>
    </div>
  )
}