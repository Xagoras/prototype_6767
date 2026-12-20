/**
 * 追溯链页：命题 → 关系 → 论证子图 → 所属版本 → 标注人 → 指南版本。
 *
 * 数据来自后端 `GET /api/documents/{id}/trace`，其访问控制与
 * `GET /api/documents/{id}/compare` 完全一致（标注员须已提交方可查看）。
 * 右侧子图复用标注页同一套图示渲染（treeToGraph + dagre + React Flow），
 * 保证「图示规则」在两处不会走样。
 */
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  Background, Controls, ReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { Node } from '@xyflow/react'
import { api, errMsg } from '../api/client'
import IdentityNode from '../components/graph/nodes/IdentityNode'
import PropositionNode from '../components/graph/nodes/PropositionNode'
import RelationNode from '../components/graph/nodes/RelationNode'
import { connectedComponents, treeToGraph } from '../components/graph/treeToGraph'
import { dagreLayout } from '../utils/layout'
import type { RelType, RelationNode as RelationNodeType, TracePayload } from '../types'

const nodeTypes = {
  proposition: PropositionNode,
  relation: RelationNode,
  identity: IdentityNode,
}

const KIND_LABEL: Record<string, string> = {
  normal: '普通标注',
  reference: '标准答案',
  final: '最终版',
}

const ROLE_LABEL: Record<string, string> = {
  upstream: '支持方',
  downstream: '被支持方',
  peer: '并列',
}

const REL_LABEL: Record<string, string> = {
  S: '支持', A: '反对', J: '组合', M: '匹配', I: '同一',
}

/** 命题类型配色（与标注页同一套色板） */
const TYPE_COLORS: Record<string, string> = {
  SF: '#c8d8f0', GF: '#cfe6d8', SM: '#f2ddc8', GM: '#ecd6e2',
  IS: '#e8e4d4', Non: '#e0e0e0',
}

export default function TracePage() {
  const { documentId } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const [data, setData] = useState<TracePayload | null>(null)
  const [error, setError] = useState('')
  const [focusSeq, setFocusSeq] = useState<number | null>(null)

  const versionId = searchParams.get('version')
  const propositionId = searchParams.get('proposition')
  const propositionSeq = searchParams.get('seq')

  useEffect(() => {
    if (!documentId) return
    const params: Record<string, string | number> = {}
    if (versionId) params.version_id = versionId
    if (propositionId) params.proposition_id = propositionId
    if (propositionSeq) params.proposition_seq = propositionSeq
    api.get<TracePayload>(`/documents/${documentId}/trace`, { params })
      .then((r) => {
        setData(r.data)
        setFocusSeq(r.data.focus_seq)
      })
      .catch((e) => setError(errMsg(e)))
  }, [documentId, versionId, propositionId, propositionSeq])

  /** 只保留焦点命题所在的连通子图 */
  const subgraph = useMemo(() => {
    if (!data) return { nodes: [] as Node[], edges: [] }
    const relations: RelationNodeType[] = data.relations.map((r) => ({
      id: r.id,
      version_id: 0,
      rel_type: r.rel_type as RelType,
      args: r.args.map((a) => ({ kind: a.kind, id: a.id })),
      note: '',
      flagged: r.flagged,
      flag_note: '',
    }))
    const { nodes, edges } = treeToGraph(
      data.propositions.map((p) => ({ seq: p.seq })),
      relations,
    )
    if (focusSeq == null) return { nodes: nodes as Node[], edges }
    const components = connectedComponents(nodes, edges)
    const target = `p${focusSeq}`
    const group = components.find((ids) => ids.includes(target))
    if (!group) return { nodes: nodes as Node[], edges }
    const keep = new Set(group)
    return {
      nodes: (nodes as Node[]).filter((n) => keep.has(n.id)),
      edges: edges.filter((e) => keep.has(e.source) && keep.has(e.target)),
    }
  }, [data, focusSeq])

  const laidOut = useMemo(
    () => dagreLayout(subgraph.nodes, subgraph.edges, { positions: {} }),
    [subgraph],
  )

  const focusProp = data?.propositions.find((p) => p.seq === focusSeq) ?? null

  const pickVersion = (id: number) => {
    const next = new URLSearchParams(searchParams)
    next.set('version', String(id))
    next.delete('proposition')
    next.delete('seq')
    setSearchParams(next)
  }

  const pickProposition = (seq: number) => {
    const next = new URLSearchParams(searchParams)
    next.set('seq', String(seq))
    next.delete('proposition')
    setSearchParams(next)
    setFocusSeq(seq)
  }

  if (error) {
    return (
      <div className="page">
        <header className="topbar">
          <div className="brand"><Link to="/">法律论证标注系统</Link> · 追溯链</div>
        </header>
        <main className="page-body narrow">
          <div className="error">{error}</div>
          <Link to="/" className="link-btn">返回工作台</Link>
        </main>
      </div>
    )
  }

  if (!data) {
    return (
      <div className="page">
        <header className="topbar">
          <div className="brand"><Link to="/">法律论证标注系统</Link> · 追溯链</div>
        </header>
        <main className="page-body"><div className="empty-hint">加载追溯链中…</div></main>
      </div>
    )
  }

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · 追溯链 · {data.document.name}
        </div>
        <div className="topbar-right">
          <Link to={`/annotate/${data.document.id}`} className="link-btn">打开标注页</Link>
          <Link to={`/tasks/${data.document.task_id}`} className="link-btn">返回任务</Link>
        </div>
      </header>

      <main className="page-body">
        <nav className="trace-chain" aria-label="追溯链路">
          <ChainNode label="文书" value={data.document.name} />
          <ChainNode label="任务" value={`${data.task.name}（${data.task.creator_name ?? '—'}）`} />
          <ChainNode label="指南版本" value={data.guide ? `${data.guide.version} · ${data.guide.name}` : '—'} />
          <ChainNode
            label="标注版本"
            value={`${KIND_LABEL[data.version.kind] ?? data.version.kind} · ${data.version.annotator_name ?? '—'}`}
          />
          <ChainNode
            label="焦点命题"
            value={focusProp ? `P${focusProp.seq} · ${focusProp.type_code ?? '未标注类型'}` : '—'}
            last
          />
        </nav>

        <div className="trace-layout">
          <section className="trace-side">
            <div className="trace-block">
              <div className="trace-block-title">可追溯的版本</div>
              <div className="trace-version-list">
                {data.visible_versions.map((v) => (
                  <button
                    key={v.id}
                    className={`trace-version${v.id === data.version.id ? ' active' : ''}`}
                    onClick={() => pickVersion(v.id)}
                  >
                    <span className="trace-version-kind">{KIND_LABEL[v.kind] ?? v.kind}</span>
                    <span className="trace-version-name">{v.annotator_name ?? `用户 ${v.annotator_id}`}</span>
                    <span className="trace-version-status">{v.status === 'submitted' ? '已提交' : '草稿'}</span>
                  </button>
                ))}
              </div>
            </div>

            {focusProp && (
              <div className="trace-block">
                <div className="trace-block-title">焦点命题</div>
                <div className="trace-focus">
                  <div className="trace-focus-meta">
                    <span className="trace-seq">P{focusProp.seq}</span>
                    <span className="type-tag" style={{ background: TYPE_COLORS[focusProp.type_code ?? ''] ?? '#eee' }}>
                      {focusProp.type_code ?? '未标注类型'}
                    </span>
                    {focusProp.subtype_code && (
                      <span className="type-tag t-sub">{focusProp.subtype_code}</span>
                    )}
                    <span className="muted-note">
                      字符区间 [{focusProp.char_start}, {focusProp.char_end})
                    </span>
                  </div>
                  <div className="trace-focus-text">{focusProp.text}</div>
                </div>
              </div>
            )}

            <div className="trace-block">
              <div className="trace-block-title">相关关系（{data.links.length}）</div>
              {data.links.length === 0 && (
                <div className="empty-hint">该命题未参与任何关系，是孤立要素。</div>
              )}
              <div className="trace-link-list">
                {data.links.map((l) => (
                  <div key={l.relation_id} className="trace-link">
                    <div className="trace-link-head">
                      <span className={`trace-role role-${l.role}`}>{ROLE_LABEL[l.role] ?? l.role}</span>
                      <span className="trace-rel-type">{REL_LABEL[l.rel_type] ?? l.rel_type}</span>
                      <code className="trace-expr">{l.expr}</code>
                    </div>
                    <div className="trace-link-props">
                      {l.propositions.map((p) => (
                        <button
                          key={p.id}
                          className={`trace-prop-chip${p.seq === focusSeq ? ' focus' : ''}`}
                          onClick={() => pickProposition(p.seq)}
                          title={p.text}
                        >
                          P{p.seq} {p.type_code ?? '—'}
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="trace-block">
              <div className="trace-block-title">全部命题（点击切换焦点）</div>
              <div className="trace-prop-list">
                {data.propositions.map((p) => (
                  <button
                    key={p.id}
                    className={`trace-prop-row${p.seq === focusSeq ? ' focus' : ''}`}
                    onClick={() => pickProposition(p.seq)}
                  >
                    <span className="trace-seq">P{p.seq}</span>
                    <span className="type-tag" style={{ background: TYPE_COLORS[p.type_code ?? ''] ?? '#eee' }}>
                      {p.type_code ?? '—'}
                    </span>
                    <span className="trace-prop-text">{p.text}</span>
                  </button>
                ))}
              </div>
            </div>
          </section>

          <section className="trace-graph">
            <div className="trace-graph-head">
              论证子图
              <span className="muted-note">
                只显示焦点命题所在的连通结构（{subgraph.nodes.length} 节点 / {subgraph.edges.length} 边）
              </span>
            </div>
            {subgraph.nodes.length === 0 ? (
              <div className="empty-hint">该版本尚无关系，无法生成子图。</div>
            ) : (
              <div className="trace-canvas">
                <ReactFlow
                  nodes={laidOut}
                  edges={subgraph.edges}
                  nodeTypes={nodeTypes}
                  fitView
                  fitViewOptions={{ padding: 0.25, maxZoom: 1.4 }}
                  nodesDraggable={false}
                  nodesConnectable={false}
                  elementsSelectable
                  minZoom={0.2}
                  maxZoom={2.5}
                  proOptions={{ hideAttribution: true }}
                >
                  <Background gap={24} color="#e8e5dc" />
                  <Controls showInteractive={false} />
                </ReactFlow>
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  )
}

function ChainNode({ label, value, last }: { label: string; value: string; last?: boolean }) {
  return (
    <span className={`trace-chain-node${last ? ' last' : ''}`}>
      <em>{label}</em>
      <b>{value}</b>
    </span>
  )
}
