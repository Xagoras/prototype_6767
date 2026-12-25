/**
 * 登录 / 注册页。
 */
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { errMsg } from '../api/client'
import { useAuthStore } from '../stores/authStore'
import { homeForUser } from '../utils/rolePermissions'

const demoAccounts = [
  { username: 'admin', label: '系统管理员' },
  { username: 'teacher', label: '项目负责人' },
  { username: 'stu1', label: '标注员' },
  { username: 'stu2', label: '标注员乙' },
  { username: 'arbiter', label: '裁定员' },
  { username: 'practice', label: '练习学生' },
]

export default function LoginPage() {
  const navigate = useNavigate()
  const { login, register, switchDemoAccount } = useAuthStore()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (mode === 'login') {
        await login(username, password)
      } else {
        await register(username, password, displayName)
      }
      navigate(homeForUser(useAuthStore.getState().user))
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  const loginDemo = async (account: string) => {
    setError('')
    setBusy(true)
    try {
      await switchDemoAccount(account)
      navigate(homeForUser(useAuthStore.getState().user))
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={submit}>
        <h1>法律论证标注系统</h1>
        <p className="subtitle">裁判文书说理部分 · 法律论证结构标注与图示</p>

        <div className="mode-tabs">
          <button type="button" className={mode === 'login' ? 'active' : ''} onClick={() => { setMode('login'); setError('') }}>
            登录
          </button>
          <button type="button" className={mode === 'register' ? 'active' : ''} onClick={() => { setMode('register'); setError('') }}>
            注册
          </button>
        </div>

        {mode === 'register' && (
          <label>
            姓名 / 昵称
            <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="如：张三" />
          </label>
        )}
        <label>
          用户名
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus required minLength={2} />
        </label>
        <label>
          密码
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={4} />
        </label>

        {error && <div className="error">{error}</div>}
        <button className="primary" disabled={busy}>
          {busy ? '请稍候…' : mode === 'login' ? '登 录' : '注册并登录'}
        </button>
        {mode === 'login' && <div className="demo-login-area">
          <div className="demo-login-heading"><span>演示身份</span><small>统一密码 demo123</small></div>
          <div className="demo-login-buttons">{demoAccounts.map((account) => <button key={account.username} type="button" disabled={busy} onClick={() => void loginDemo(account.username)}>{account.label}</button>)}</div>
        </div>}
      </form>
    </div>
  )
}
