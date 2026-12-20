/**
 * 接口契约页（评分项「接口与数据设计」的可核对呈现）。
 *
 * 数据来自后端 `GET /api/meta/api-contract`——由 FastAPI 路由表反射派生，
 * 错误码用 AST 读端点源码抽取真实抛出的 HTTPException，
 * 因此页面内容不会与实现漂移。
 */
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errMsg } from '../api/client'
import type { ApiContract, ContractRoute } from '../types'

const METHOD_CLASS: Record<string, string> = {
  GET: 'm-get',
  POST: 'm-post',
  PUT: 'm-put',
  DELETE: 'm-delete',
  PATCH: 'm-patch',
}

export default function ApiDocsPage() {
  const [contract, setContract] = useState<ApiContract | null>(null)
  const [error, setError] = useState('')
  const [keyword, setKeyword] = useState('')
  const [activeId, setActiveId] = useState('')

  useEffect(() => {
    api.get<ApiContract>('/meta/api-contract')
      .then((r) => {
        setContract(r.data)
        if (r.data.routes.length > 0) setActiveId(r.data.routes[0].id)
      })
      .catch((e) => setError(errMsg(e)))
  }, [])

  const filtered = useMemo(() => {
    if (!contract) return []
    const kw = keyword.trim().toLowerCase()
    if (!kw) return contract.routes
    return contract.routes.filter(
      (r) =>
        r.path.toLowerCase().includes(kw) ||
        r.method.toLowerCase().includes(kw) ||
        r.handler.toLowerCase().includes(kw) ||
        r.summary.toLowerCase().includes(kw) ||
        r.tag.toLowerCase().includes(kw),
    )
  }, [contract, keyword])

  const grouped = useMemo(() => {
    const map = new Map<string, ContractRoute[]>()
    for (const r of filtered) {
      const list = map.get(r.tag) ?? []
      list.push(r)
      map.set(r.tag, list)
    }
    return [...map.entries()]
  }, [filtered])

  const active = filtered.find((r) => r.id === activeId) ?? filtered[0] ?? null

  if (error) {
    return (
      <div className="page">
        <header className="topbar">
          <div className="brand"><Link to="/">法律论证标注系统</Link> · 接口契约</div>
        </header>
        <main className="page-body narrow">
          <div className="error">{error}</div>
          <Link to="/" className="link-btn">返回工作台</Link>
        </main>
      </div>
    )
  }

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · 接口契约
        </div>
        <div className="topbar-right">
          <Link to="/architecture" className="link-btn">架构自述</Link>
          <Link to="/" className="link-btn">返回工作台</Link>
        </div>
      </header>

      <main className="page-body">
        {!contract ? (
          <div className="empty-hint">加载接口清单中…</div>
        ) : (
          <>
            <h2>接口契约</h2>
            <p className="page-lead">
              下列清单由后端在运行时从 FastAPI 路由表反射派生：错误码取自各端点源码中
              <b>真实抛出</b>的 HTTPException，请求体与响应体取自 Pydantic 模型，
              权限判定取自端点的依赖链。代码一改，本页自动同步。
            </p>

            <div className="contract-stats">
              <span className="contract-stat"><b>{contract.total}</b> 个端点</span>
              {Object.entries(contract.by_method).sort().map(([m, n]) => (
                <span key={m} className={`contract-stat method-${m.toLowerCase()}`}>{m} {n}</span>
              ))}
              <span className="contract-stat">生成于 {contract.generated_at.replace('T', ' ')}</span>
            </div>

            <div className="contract-search">
              <input
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="按路径 / 方法 / 处理函数 / 摘要过滤（例：export、compare、require_admin）"
              />
              <span className="muted-note">命中 {filtered.length} / {contract.total}</span>
            </div>

            <div className="contract-layout">
              <aside className="contract-nav">
                {grouped.map(([tag, routes]) => (
                  <div key={tag} className="contract-nav-group">
                    <div className="contract-nav-tag">
                      {contract.tags.find((t) => t.tag === tag)?.title ?? tag}
                      <em>{routes.length}</em>
                    </div>
                    {routes.map((r) => (
                      <button
                        key={r.id}
                        className={`contract-nav-item${active?.id === r.id ? ' active' : ''}`}
                        onClick={() => setActiveId(r.id)}
                      >
                        <span className={`http-method ${METHOD_CLASS[r.method] ?? ''}`}>{r.method}</span>
                        <span className="contract-nav-path">{r.path.replace('/api', '')}</span>
                      </button>
                    ))}
                  </div>
                ))}
                {filtered.length === 0 && <div className="empty-hint">没有匹配的端点</div>}
              </aside>

              <section className="contract-detail">
                {active ? <RouteDetail route={active} /> : <div className="empty-hint">请选择一个端点</div>}
              </section>
            </div>
          </>
        )}
      </main>
    </div>
  )
}

function RouteDetail({ route }: { route: ContractRoute }) {
  return (
    <>
      <div className="contract-detail-head">
        <span className={`http-method big ${METHOD_CLASS[route.method] ?? ''}`}>{route.method}</span>
        <code className="contract-detail-path">{route.path}</code>
      </div>
      {route.summary && <div className="contract-detail-summary">{route.summary}</div>}
      {route.description && route.description !== route.summary && (
        <div className="contract-detail-desc">{route.description}</div>
      )}

      <div className="contract-meta">
        <div className="contract-meta-item">
          <span className="contract-meta-label">处理函数</span>
          <code>{route.handler}</code>
        </div>
        <div className="contract-meta-item">
          <span className="contract-meta-label">权限判定</span>
          {route.auth.length === 0 ? (
            <span className="muted-note">无需登录（公开端点）</span>
          ) : (
            route.auth.map((a) => (
              <span key={a.name} className="contract-chip">
                <code>{a.name}</code> {a.meaning}
              </span>
            ))
          )}
        </div>
        {route.infra.length > 0 && (
          <div className="contract-meta-item">
            <span className="contract-meta-label">数据访问</span>
            <span className="muted-note">{route.infra.join('、')}</span>
          </div>
        )}
      </div>

      {route.request_fields.length > 0 && (
        <FieldTable
          title={`请求体 · ${route.request_model}`}
          rows={route.request_fields}
        />
      )}

      {route.params.length > 0 && (
        <FieldTable
          title="路径与查询参数"
          rows={route.params.map((p) => ({
            name: p.name,
            type: p.type,
            required: p.required,
            description: p.description || (p.in === 'path' ? '路径参数' : '查询参数'),
          }))}
        />
      )}

      {route.response_fields.length > 0 ? (
        <FieldTable
          title={`响应体 · ${route.response_model}`}
          rows={route.response_fields}
        />
      ) : (
        <div className="contract-note">
          响应体：<code>{route.response_model || '（文件流 / 无响应体）'}</code>
        </div>
      )}

      {route.errors.length > 0 && (
        <div className="contract-errors">
          <div className="contract-section-title">错误码（端点源码中真实抛出）</div>
          <table className="simple-table">
            <thead>
              <tr><th style={{ width: 90 }}>状态码</th><th>含义</th></tr>
            </thead>
            <tbody>
              {route.errors.map((e) => (
                <tr key={e.code}>
                  <td><span className={`http-status s${e.code}`}>{e.code}</span></td>
                  <td>{e.message || '（无固定文案）'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

function FieldTable({
  title,
  rows,
}: {
  title: string
  rows: { name: string; type: string; required: boolean; description: string }[]
}) {
  return (
    <div className="contract-table-block">
      <div className="contract-section-title">{title}</div>
      <table className="simple-table">
        <thead>
          <tr>
            <th style={{ width: 190 }}>字段</th>
            <th style={{ width: 150 }}>类型</th>
            <th style={{ width: 80 }}>必填</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((f) => (
            <tr key={f.name}>
              <td><code>{f.name}</code></td>
              <td className="muted-note">{f.type}</td>
              <td>{f.required ? '是' : '否'}</td>
              <td className="muted-note">{f.description || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
