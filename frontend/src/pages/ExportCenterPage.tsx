/**
 * 导出中心（阶段四）：批量导出入口 + 导出记录 + 锁定状态提示。
 * JSON/Excel 后端生成；PNG/SVG/JPG 在标注页图示区导出。
 *
 * 导出是不可逆操作：任意一次导出都会把文档置为 OUTPUT（锁定），因此
 * 按钮前常驻预警条，点击时再弹一次确认。
 */
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, errMsg, errMsgFromBlob } from '../api/client'
import ConfirmDialog from '../components/common/ConfirmDialog'
import StatusBadge from '../components/common/StatusBadge'
import { useToast } from '../stores/toastStore'
import { canManageDoc, hasManageableDoc } from '../utils/permissions'
import type { AnnotationVersion, Document, ExportRecord } from '../types'

type ExportFormat = 'json' | 'excel'

export default function ExportCenterPage() {
  const { taskId } = useParams()
  const toast = useToast()
  const [searchParams] = useSearchParams()
  const focusDocId = searchParams.get('doc')
  const [docs, setDocs] = useState<Document[]>([])
  const [records, setRecords] = useState<Record<number, ExportRecord[]>>({})
  const [finalIds, setFinalIds] = useState<Record<number, number>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [customName, setCustomName] = useState('')
  const [pending, setPending] = useState<{ docId: number; format: ExportFormat } | null>(null)

  useEffect(() => {
    if (!taskId) return
    api.get<Document[]>(`/tasks/${taskId}/documents`).then((r) => {
      setDocs(r.data)
      // 加载每个文档的导出记录
      for (const d of r.data) {
        if (!canManageDoc(d)) continue
        api.get<ExportRecord[]>(`/documents/${d.id}/exports`)
          .then((rr) => setRecords((prev) => ({ ...prev, [d.id]: rr.data })))
          .catch(() => {})
        // 最终版版本号：图示导出必须取最终版，
        // 直接打开 /annotate/{docId} 拿到的是"我的版本"（标准答案或个人标注），不是最终版
        api.get<AnnotationVersion>(`/documents/${d.id}/final`)
          .then((fr) => setFinalIds((prev) => ({ ...prev, [d.id]: fr.data.id })))
          .catch(() => {})
      }
    }).catch((e) => setError(errMsg(e)))
  }, [taskId])

  /** 下载文件（axios blob） */
  const download = async (docId: number, format: ExportFormat) => {
    setBusy(true)
    setError('')
    try {
      const doc = docs.find((d) => d.id === docId)
      const name = customName || `${doc?.name || 'document'}_最终版`
      const res = await api.post(`/documents/${docId}/export?format=${format}&filename=${encodeURIComponent(name)}`,
        null, { responseType: 'blob' })
      const url = URL.createObjectURL(res.data as Blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${name}.${format === 'excel' ? 'xlsx' : 'json'}`
      a.click()
      URL.revokeObjectURL(url)
      // 刷新记录与文档状态
      const [rr, dd] = await Promise.all([
        api.get<ExportRecord[]>(`/documents/${docId}/exports`),
        api.get<Document>(`/documents/${docId}`),
      ])
      setRecords((prev) => ({ ...prev, [docId]: rr.data }))
      setDocs((prev) => prev.map((d) => (d.id === docId ? dd.data : d)))
      toast.success(`已导出 ${name}.${format === 'excel' ? 'xlsx' : 'json'}，该文档已锁定`)
    } catch (e) {
      // 下载用 responseType:'blob'，错误体需从 Blob 解析 detail（如"最终版尚未定稿"409）
      setError(await errMsgFromBlob(e))
    } finally {
      setBusy(false)
    }
  }

  const lockedCount = docs.filter((d) => d.status === 'OUTPUT').length
  const pendingDoc = pending ? docs.find((d) => d.id === pending.docId) : null

  /** 下载比对报告（HTML）：教学材料，不触发"导出即锁定" */
  const downloadReport = async (docId: number) => {
    setBusy(true)
    setError('')
    try {
      const doc = docs.find((d) => d.id === docId)
      const name = `${doc?.name || 'document'}_比对报告`
      const res = await api.get(`/documents/${docId}/compare-report`, { responseType: 'blob' })
      const url = URL.createObjectURL(res.data as Blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${name}.html`
      a.click()
      URL.revokeObjectURL(url)
      toast.success(`已导出 ${name}.html（比对报告不锁定文档）`)
    } catch (e) {
      setError(await errMsgFromBlob(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · 导出中心
        </div>
        <div className="topbar-right">
          {lockedCount > 0 && (
            <span className="warn-chip">🔒 {lockedCount} 篇文档已锁定（导出后不可修改）</span>
          )}
          <Link to={taskId ? `/tasks/${taskId}` : '/'} className="link-btn">返回任务</Link>
        </div>
      </header>

      <main className="page-body narrow">
        {!hasManageableDoc(docs) && docs.length > 0 ? (
          <div className="empty-hint">
            您在该任务中没有导出权限。导出（及定稿、图示导出）仅限任务创建者、裁定者与管理员。
            <div style={{ marginTop: 10 }}>
              <Link to={taskId ? `/tasks/${taskId}` : '/'} className="link-btn">返回任务</Link>
            </div>
          </div>
        ) : (
          <>
            <h2>导出最终版数据</h2>
            <div className="warn-box export-warning">
              ⚠ 导出即锁定：任意一次导出（JSON / Excel / 论证图示）都会把该文档置为「已锁定」，
              之后不可再修改或回退。请先确认最终版已经定稿。
            </div>
            <div className="form-row">
              <label>自定义导出文件名（可选，需求 5.1.2）</label>
              <input value={customName} onChange={(e) => setCustomName(e.target.value)} placeholder="留空则使用文档名称" />
            </div>
            {error && <div className="error">{error}</div>}
            <div className="table-wrap">
              <table className="simple-table">
                <thead>
                  <tr><th>文档</th><th>状态</th><th>指南版本</th><th>JSON</th><th>Excel</th><th>论证图示（最终版）</th></tr>
                </thead>
                <tbody>
                  {docs.map((d) => (
                    <tr key={d.id} className={focusDocId === String(d.id) ? 'row-focus' : ''}>
                      <td>{d.name}</td>
                      <td>
                        <StatusBadge status={d.status} scope="doc" />
                      </td>
                      <td>{d.guide_version_snapshot}</td>
                      <td>
                        <button className="link-btn" disabled={busy || !canManageDoc(d)}
                          title={canManageDoc(d) ? '' : '仅任务创建者、裁定者或管理员可导出'}
                          onClick={() => setPending({ docId: d.id, format: 'json' })}>
                          导出 JSON
                        </button>
                      </td>
                      <td>
                        <button className="link-btn" disabled={busy || !canManageDoc(d)}
                          title={canManageDoc(d) ? '' : '仅任务创建者、裁定者或管理员可导出'}
                          onClick={() => setPending({ docId: d.id, format: 'excel' })}>
                          导出 Excel
                        </button>
                      </td>
                      <td>
                        {!canManageDoc(d) ? (
                          <span className="muted-note">无导出权限</span>
                        ) : finalIds[d.id] ? (
                          <Link to={`/annotate/${d.id}?version=${finalIds[d.id]}`} className="link-btn">
                            打开最终版图示
                          </Link>
                        ) : (
                          <Link to={`/adjudicate/${d.id}`} className="link-btn">尚未定稿，去裁定</Link>
                        )}
                      </td>
                    </tr>
                  ))}
                  {docs.length === 0 && <tr><td colSpan={6} className="empty-hint">暂无文档</td></tr>}
                </tbody>
              </table>
            </div>

            <h2 style={{ marginTop: 24 }}>比对报告（教学材料）</h2>
            <div className="muted-note" style={{ marginBottom: 8 }}>
              单文件 HTML 报告：版本谱系 + 逐版本差异清单 + 颗粒度差异率 + 裁定理由，
              可离线打开或打印为 PDF。<b>不锁定文档</b>——取报告不影响后续标注与裁定。
            </div>
            <div className="table-wrap">
              <table className="simple-table">
                <thead>
                  <tr><th>文档</th><th>状态</th><th>比对报告</th></tr>
                </thead>
                <tbody>
                  {docs.map((d) => (
                    <tr key={d.id}>
                      <td>{d.name}</td>
                      <td><StatusBadge status={d.status} scope="doc" /></td>
                      <td>
                        <button className="link-btn" disabled={busy || !canManageDoc(d)}
                          title={canManageDoc(d) ? '' : '仅任务创建者、裁定者或管理员可导出'}
                          onClick={() => void downloadReport(d.id)}>
                          导出比对报告 (HTML)
                        </button>
                      </td>
                    </tr>
                  ))}
                  {docs.length === 0 && <tr><td colSpan={3} className="empty-hint">暂无文档</td></tr>}
                </tbody>
              </table>
            </div>

            <h2 style={{ marginTop: 24 }}>导出记录</h2>
            <div className="table-wrap">
              <table className="simple-table">
                <thead>
                  <tr><th>文档</th><th>用户</th><th>格式</th><th>文件名</th><th>指南版本</th><th>时间</th></tr>
                </thead>
                <tbody>
                  {docs.flatMap((d) => (records[d.id] ?? []).map((r) => (
                    <tr key={r.id}>
                      <td>{d.name}</td>
                      <td>{r.username}</td>
                      <td>{r.format}</td>
                      <td>{r.filename}</td>
                      <td>{r.guide_version}</td>
                      <td>{r.created_at.replace('T', ' ').slice(0, 19)}</td>
                    </tr>
                  )))}
                  {docs.every((d) => (records[d.id] ?? []).length === 0) && (
                    <tr><td colSpan={6} className="empty-hint">暂无导出记录</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </main>

      <ConfirmDialog
        open={pending !== null}
        title="确认导出？"
        danger
        confirmText="确认导出"
        message={
          <>
            即将导出「{pendingDoc?.name || ''}」的最终版数据（{pending?.format === 'excel' ? 'Excel' : 'JSON'}）。
            <div className="warn-box" style={{ marginTop: 10 }}>
              导出后该文档将被锁定，不可修改、不可回退。
            </div>
          </>
        }
        onConfirm={() => {
          if (pending) void download(pending.docId, pending.format)
          setPending(null)
        }}
        onCancel={() => setPending(null)}
      />
    </div>
  )
}
