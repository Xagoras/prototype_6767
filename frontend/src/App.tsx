/**
 * 路由表与登录守卫。
 * （页面心跳在 main.tsx 模块级实现，不随 React 树卸载而停止）
 */
import { useEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import ToastHost from './components/common/ToastHost'
import WorkspaceShell from './components/common/WorkspaceShell'
import { useAuthStore } from './stores/authStore'
import { hasPermission, homeForUser, type Permission } from './utils/rolePermissions'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import GuideManagePage from './pages/GuideManagePage'
import TaskCreatePage from './pages/TaskCreatePage'
import TaskDetailPage from './pages/TaskDetailPage'
import AnnotatePage from './pages/AnnotatePage'
import AdjudicatePage from './pages/AdjudicatePage'
import ComparePage from './pages/ComparePage'
import ExportCenterPage from './pages/ExportCenterPage'
import ApiDocsPage from './pages/ApiDocsPage'
import ArchitecturePage from './pages/ArchitecturePage'
import TracePage from './pages/TracePage'
import AuditLogPage from './pages/AuditLogPage'
import UserManagePage from './pages/UserManagePage'
import PracticePage from './pages/PracticePage'

/** 需要登录的页面壳：无 token 跳转登录页 */
function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading, fetchMe } = useAuthStore()
  const location = useLocation()
  const token = localStorage.getItem('token')

  useEffect(() => {
    if (token && !user && !loading) void fetchMe()
  }, [token, user, loading, fetchMe])

  if (!token) return <Navigate to="/login" state={{ from: location }} replace />
  if (!user && !loading) return <div className="route-loading">正在读取账号权限…</div>
  return <>{children}</>
}

function RequirePermission({ permission, children }: { permission: Permission; children: React.ReactNode }) {
  const user = useAuthStore((state) => state.user)
  if (!user) return null
  if (!hasPermission(user, permission)) return <Navigate to={homeForUser(user)} replace />
  return <>{children}</>
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastHost />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireAuth><WorkspaceShell /></RequireAuth>}>
          <Route path="/" element={<RequirePermission permission="work"><DashboardPage /></RequirePermission>} />
          <Route path="/guides" element={<RequirePermission permission="manage"><GuideManagePage /></RequirePermission>} />
          <Route path="/tasks/new" element={<RequirePermission permission="manage"><TaskCreatePage /></RequirePermission>} />
          <Route path="/tasks/:id" element={<RequirePermission permission="work"><TaskDetailPage /></RequirePermission>} />
          <Route path="/annotate/:documentId" element={<RequirePermission permission="annotate"><AnnotatePage /></RequirePermission>} />
          <Route path="/adjudicate/:documentId" element={<RequirePermission permission="adjudicate"><AdjudicatePage /></RequirePermission>} />
          <Route path="/compare/:documentId" element={<RequirePermission permission="work"><ComparePage /></RequirePermission>} />
          <Route path="/exports/:taskId" element={<RequirePermission permission="manage"><ExportCenterPage /></RequirePermission>} />
          <Route path="/api-docs" element={<RequirePermission permission="admin"><ApiDocsPage /></RequirePermission>} />
          <Route path="/architecture" element={<RequirePermission permission="admin"><ArchitecturePage /></RequirePermission>} />
          <Route path="/trace/:documentId" element={<RequirePermission permission="work"><TracePage /></RequirePermission>} />
          <Route path="/audit-logs" element={<RequirePermission permission="admin"><AuditLogPage /></RequirePermission>} />
          <Route path="/users" element={<RequirePermission permission="admin"><UserManagePage /></RequirePermission>} />
          <Route path="/practice" element={<RequirePermission permission="practice"><PracticePage /></RequirePermission>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
