/**
 * 标注工作台状态：版本内容、撤销/重做快照栈、防抖保存、双向联动枢纽。
 *
 * 本地模型约定（与后端 payload 一致）：
 * - propositions：数组，序号 seq 按 char_start 排序实时计算
 * - relations：数组，args 中 P 引用 seq、R 引用数组下标
 * 保存为全量 PUT；响应后应用服务器返回内容（id 重新对齐）。
 */
import { create } from 'zustand'
import { api, errMsg } from '../api/client'
import { codePointSlice } from '../utils/charIndex'
import type {
  AnnotationVersion, Document, GraphLayout, Guide, Proposition,
  RelationNode, RelType, TeachingItem, TeachingPayload, VersionKind,
} from '../types'

/** 可撤销快照 */
interface Snapshot {
  propositions: Proposition[]
  relations: RelationNode[]
  graphLayout: GraphLayout
}

const MAX_UNDO = 50
const SAVE_DEBOUNCE_MS = 1200

/** 保存状态（用于顶栏三态指示） */
export type SaveState = 'idle' | 'dirty' | 'saving' | 'saved' | 'error'

interface AnnotationState {
  doc: Document | null
  guide: Guide | null
  versionId: number | null
  kind: VersionKind | null
  status: string
  editable: boolean
  propositions: Proposition[]
  relations: RelationNode[]
  graphLayout: GraphLayout
  loading: boolean
  saving: boolean
  /** 保存状态：idle 未改动 / dirty 有未保存修改 / saving 保存中 / saved 已保存 / error 保存失败 */
  saveState: SaveState
  /** 最近一次保存成功的时间（HH:MM） */
  savedAt: string | null
  lastError: string
  selection: { start: number; end: number; text: string } | null
  selectedPropSeq: number | null
  undoStack: Snapshot[]
  redoStack: Snapshot[]
  canUndo: boolean
  canRedo: boolean

  load: (docId: number, versionId?: number) => Promise<void>
  setSelection: (sel: { start: number; end: number; text: string } | null) => void
  setSelectedPropSeq: (seq: number | null) => void
  createProp: (start: number, end: number, text: string, typeCode?: string, subtypeCode?: string) => void
  updateProp: (seq: number, patch: Partial<Proposition>) => void
  deleteProp: (seq: number) => void
  mergeProps: (seqA: number, seqB: number) => void
  editPropText: (seq: number, text: string) => void
  /** 讲评批量写入（独立于标注保存：标准答案定稿后仍可补讲评） */
  saveTeaching: (items: TeachingItem[]) => Promise<boolean>
  addRelation: (type: RelType, args: { kind: 'P' | 'R'; id: number }[]) => void
  updateRelation: (index: number, patch: Partial<RelationNode>) => void
  deleteRelation: (index: number) => void
  updateGraphLayout: (layout: GraphLayout) => void
  undo: () => void
  redo: () => void
  saveNow: () => Promise<boolean>
  submit: () => Promise<boolean>
}

/** 当前时间 HH:MM（保存状态指示用） */
function nowTime(): string {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function snapshotOf(s: Pick<AnnotationState, 'propositions' | 'relations' | 'graphLayout'>): Snapshot {
  return JSON.parse(JSON.stringify({
    propositions: s.propositions, relations: s.relations, graphLayout: s.graphLayout,
  }))
}

let saveTimer: ReturnType<typeof setTimeout> | null = null
/** 保存请求串行链：后一次保存排在前一次返回之后，避免响应乱序覆盖内容 */
let saveChain: Promise<boolean> = Promise.resolve(true)

/**
 * 服务器关系 → 本地形式转换：
 * 服务器 args 的 id 是数据库主键（P=命题 dbId、R=关系 dbId），
 * 本地约定 args 的 id 是命题 seq / 关系数组下标（与保存 payload 一致）。
 */
function relationsFromServer(relations: RelationNode[], props: Proposition[]): RelationNode[] {
  const idToIdx = new Map(relations.map((r, i) => [r.id, i]))
  const propIdToSeq = new Map(props.map((p) => [p.id, p.seq as number]))
  return relations.map((r) => ({
    ...r,
    args: r.args.map((a) =>
      a.kind === 'P'
        ? { ...a, id: propIdToSeq.get(a.id) ?? a.id }
        : { ...a, id: idToIdx.get(a.id) ?? a.id },
    ),
  }))
}

/** 为 propositions 实时重排 seq（按 char_start） */
function renumber(props: Proposition[]): Proposition[] {
  return [...props].sort((a, b) => a.char_start - b.char_start)
    .map((p, i) => ({ ...p, seq: i + 1 }))
}

/**
 * 删除若干关系后重排剩余关系的 R 下标。
 *
 * 关键点：引用了待删关系的节点也必须一并删除，否则它们会留下悬空 R 引用，
 * 渲染表达式时递归越界导致整页白屏。保留下来的节点之间的引用按新下标重映射。
 */
function pruneRelations(all: RelationNode[], removed: Set<number>): RelationNode[] {
  const toRemove = new Set(removed)
  let changed = true
  while (changed) {
    changed = false
    all.forEach((r, i) => {
      if (toRemove.has(i)) return
      if (r.args.some((a) => a.kind === 'R' && toRemove.has(a.id))) {
        toRemove.add(i)
        changed = true
      }
    })
  }
  const remap = new Map<number, number>()
  let next = 0
  all.forEach((_, i) => {
    if (!toRemove.has(i)) remap.set(i, next++)
  })
  return all
    .filter((_, i) => !toRemove.has(i))
    .map((r) => ({
      ...r,
      args: r.args.map((a) =>
        a.kind === 'R' ? { ...a, id: remap.get(a.id) ?? a.id } : a),
    }))
}

/** 旧命题 seq → 新命题 seq（按命题 id 匹配，id 在重排中稳定） */function seqRemap(oldProps: Proposition[], newProps: Proposition[]): Map<number, number> {
  const map = new Map<number, number>()
  for (const old of oldProps) {
    const target = newProps.find((q) => q.id === old.id)
    if (target && old.seq != null && target.seq != null) map.set(old.seq, target.seq)
  }
  return map
}

export const useAnnotationStore = create<AnnotationState>((set, get) => {
  /** 压入撤销栈并调度防抖保存 */
  const pushSnapshotAndSave = (newState: Partial<AnnotationState>) => {
    const s = get()
    const undoStack = [...s.undoStack, snapshotOf(s)].slice(-MAX_UNDO)
    set({ ...newState, undoStack, redoStack: [], canUndo: true, canRedo: false, saveState: 'dirty' })
    if (saveTimer) clearTimeout(saveTimer)
    saveTimer = setTimeout(() => { void get().saveNow() }, SAVE_DEBOUNCE_MS)
  }

  return {
    doc: null,
    guide: null,
    versionId: null,
    kind: null,
    status: 'draft',
    editable: false,
    propositions: [],
    relations: [],
    graphLayout: { positions: {} },
    loading: false,
    saving: false,
    saveState: 'idle',
    savedAt: null,
    lastError: '',
    selection: null,
    selectedPropSeq: null,
    undoStack: [],
    redoStack: [],
    canUndo: false,
    canRedo: false,

    load: async (docId, versionId) => {
      set({ loading: true, lastError: '' })
      try {
        const verUrl = versionId
          ? `/versions/${versionId}` // 裁定工作副本 / 教学比对：加载指定版本
          : `/documents/${docId}/my-version`
        const [ver, doc, guides] = await Promise.all([
          api.get<AnnotationVersion>(verUrl),
          api.get<Document>(`/documents/${docId}`),
          api.get<Guide[]>('/guides'),
        ])
        const docData = doc.data
        const baseGuide = guides.data.find((g) => g.version === docData.guide_version_snapshot)
        const guide = baseGuide && docData.taxonomy
          ? { ...baseGuide, taxonomy: docData.taxonomy }
          : baseGuide
        const props = renumber(ver.data.propositions ?? [])
        set({
          doc: docData,
          guide: guide ?? null,
          versionId: ver.data.id,
          kind: ver.data.kind,
          status: ver.data.status,
          editable: ver.data.editable,
          propositions: props,
          relations: relationsFromServer(ver.data.relations ?? [], props),
          graphLayout: ver.data.graph_layout,
          undoStack: [], redoStack: [], canUndo: false, canRedo: false,
          saveState: 'idle', savedAt: null,
        })
      } catch (e) {
        set({ lastError: errMsg(e) })
      } finally {
        set({ loading: false })
      }
    },

    setSelection: (sel) => set({ selection: sel }),

    setSelectedPropSeq: (seq) => set({ selectedPropSeq: seq }),

    createProp: (start, end, text, typeCode, subtypeCode) => {
      const prop: Proposition = {
        id: -Date.now(), version_id: 0, char_start: start, char_end: end,
        text, edited_text: null, type_code: typeCode ?? null,
        subtype_code: subtypeCode ?? null, flagged: false, flag_note: '',
        segment_id: null,
      }
      pushSnapshotAndSave({ propositions: renumber([...get().propositions, prop]) })
    },

    updateProp: (seq, patch) => {
      const props = get().propositions.map((p) =>
        p.seq === seq ? { ...p, ...patch } : p)
      pushSnapshotAndSave({ propositions: renumber(props) })
    },

    deleteProp: (seq) => {
      const s = get()
      const props = s.propositions.filter((p) => p.seq !== seq)
      const renumbered = renumber(props)
      const seqMap = seqRemap(s.propositions, renumbered)
      // 引用了被删命题的关系连同其引用者一并移除；其余关系的 R 下标必须重排，
      // 否则会留下悬空引用 → 表达式递归越界 → 整页白屏
      const dropped = new Set<number>()
      s.relations.forEach((r, i) => {
        if (r.args.some((a) => a.kind === 'P' && a.id === seq)) dropped.add(i)
      })
      const relations = pruneRelations(s.relations, dropped).map((r) => ({
        ...r,
        args: r.args.map((a) =>
          a.kind === 'P' ? { ...a, id: seqMap.get(a.id) ?? a.id } : a),
      }))
      pushSnapshotAndSave({ propositions: renumbered, relations })
    },

    mergeProps: (seqA, seqB) => {
      const s = get()
      const a = s.propositions.find((p) => p.seq === seqA)
      const b = s.propositions.find((p) => p.seq === seqB)
      if (!a || !b || !s.doc) return
      const start = Math.min(a.char_start, b.char_start)
      const end = Math.max(a.char_end, b.char_end)
      const merged: Proposition = {
        ...a, id: -Date.now(), char_start: start, char_end: end,
        text: codePointSlice(s.doc.reasoning_text, start, end),
        type_code: a.type_code ?? b.type_code,
        subtype_code: a.subtype_code ?? b.subtype_code,
      }
      const rest = s.propositions.filter((p) => p.id !== a.id && p.id !== b.id)
      const renumbered = renumber([...rest, merged])
      // 旧 seq → 新 seq：按命题 id 匹配（区间会因合并而变化，不能按区间匹配）；
      // 被合并的 a、b 一并指向合并后的新命题序号
      const seqMap = seqRemap(s.propositions, renumbered)
      const mergedSeq = renumbered.find((p) => p.id === merged.id)?.seq
      if (mergedSeq != null) {
        if (a.seq != null) seqMap.set(a.seq, mergedSeq)
        if (b.seq != null) seqMap.set(b.seq, mergedSeq)
      }
      const relations = s.relations
        // 合并后 a、b 成为同一命题，同时引用二者的关系退化为自引用，予以移除
        .filter((r) => !(r.args.some((x) => x.kind === 'P' && x.id === a.seq) &&
                         r.args.some((x) => x.kind === 'P' && x.id === b.seq)))
        .map((r) => ({
          ...r,
          args: r.args.map((x) =>
            x.kind === 'P' ? { ...x, id: seqMap.get(x.id) ?? x.id } : x),
        }))
      pushSnapshotAndSave({ propositions: renumbered, relations })
    },

    editPropText: (seq, text) => {
      get().updateProp(seq, { edited_text: text })
    },

    saveTeaching: async (items) => {
      const s = get()
      if (!s.versionId || items.length === 0) return false
      set({ saving: true, saveState: 'saving' })
      try {
        const res = await api.put<TeachingPayload>(`/versions/${s.versionId}/teaching`, { items })
        const bySeq = new Map((res.data.notes ?? []).map((n) => [n.seq, n]))
        set({
          propositions: get().propositions.map((p) => {
            const n = bySeq.get(p.seq as number)
            if (!n) return p
            return {
              ...p,
              teaching_point: n.teaching_point,
              legal_basis: n.legal_basis,
              pitfall: n.pitfall,
            }
          }),
          lastError: '',
          saveState: 'saved',
          savedAt: nowTime(),
        })
        return true
      } catch (e) {
        set({ lastError: errMsg(e), saveState: 'error' })
        return false
      } finally {
        set({ saving: false })
      }
    },

    addRelation: (type, args) => {
      const rel: RelationNode = {
        id: -Date.now(), version_id: 0, rel_type: type, args,
        note: '', flagged: false, flag_note: '',
      }
      pushSnapshotAndSave({ relations: [...get().relations, rel] })
    },

    updateRelation: (index, patch) => {
      const relations = get().relations.map((r, i) =>
        i === index ? { ...r, ...patch } : r)
      pushSnapshotAndSave({ relations })
    },

    deleteRelation: (index) => {
      // 沿引用链迭代收集全部待删节点：直接引用被删节点者、以及引用了这些节点者
      // （多层嵌套，如 A(p3, S(J(p1,p2),p3)) 删内层 J 时 M/S 链需一并删除），
      // 否则会残留悬空 R 引用 → 关系表达式递归越界崩溃
      pushSnapshotAndSave({ relations: pruneRelations(get().relations, new Set([index])) })
    },

    updateGraphLayout: (layout) => {
      pushSnapshotAndSave({ graphLayout: layout })
    },

    undo: () => {
      const s = get()
      if (s.undoStack.length === 0) return
      const prev = s.undoStack[s.undoStack.length - 1]
      set({
        propositions: prev.propositions, relations: prev.relations,
        graphLayout: prev.graphLayout,
        undoStack: s.undoStack.slice(0, -1),
        redoStack: [...s.redoStack, snapshotOf(s)],
        canUndo: s.undoStack.length > 1,
        canRedo: true,
        saveState: 'dirty',
      })
      if (saveTimer) clearTimeout(saveTimer)
      saveTimer = setTimeout(() => { void get().saveNow() }, SAVE_DEBOUNCE_MS)
    },

    redo: () => {
      const s = get()
      if (s.redoStack.length === 0) return
      const next = s.redoStack[s.redoStack.length - 1]
      set({
        propositions: next.propositions, relations: next.relations,
        graphLayout: next.graphLayout,
        redoStack: s.redoStack.slice(0, -1),
        undoStack: [...s.undoStack, snapshotOf(s)],
        canRedo: s.redoStack.length > 1,
        canUndo: true,
        saveState: 'dirty',
      })
      if (saveTimer) clearTimeout(saveTimer)
      saveTimer = setTimeout(() => { void get().saveNow() }, SAVE_DEBOUNCE_MS)
    },

    saveNow: async (): Promise<boolean> => {
      if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
      const s = get()
      if (!s.versionId || !s.editable) return false
      // 串行化保存：上一次请求未返回时排队，避免并发响应乱序覆盖内容
      const run = async (): Promise<boolean> => {
        const cur = get()
        set({ saving: true, saveState: 'saving' })
        try {
          const props = renumber(cur.propositions)
          const payload = {
            propositions: props.map((p) => ({
              char_start: p.char_start, char_end: p.char_end, text: p.text,
              edited_text: p.edited_text, type_code: p.type_code,
              subtype_code: p.subtype_code, flagged: p.flagged, flag_note: p.flag_note,
              teaching_point: p.teaching_point ?? null,
              legal_basis: p.legal_basis ?? null,
              pitfall: p.pitfall ?? null,
            })),
            relations: cur.relations.map((r) => ({
              rel_type: r.rel_type, args: r.args, note: r.note,
              flagged: r.flagged, flag_note: r.flag_note,
            })),
            graph_layout: cur.graphLayout,
          }
          // 记录本次发送的内容引用：响应回来时若本地已被再次编辑，
          // 就不能用响应覆盖（那会把用户刚做的编辑回退掉）
          const sentProps = cur.propositions
          const sentRels = cur.relations
          const sentLayout = cur.graphLayout
          const res = await api.put<AnnotationVersion>(`/versions/${cur.versionId}/content`, payload)
          const now = get()
          if (now.propositions !== sentProps || now.relations !== sentRels
              || now.graphLayout !== sentLayout) {
            // 保存期间用户又编辑了：保留本地新内容（防抖会再存一次）
            set({ status: res.data.status, lastError: '', saveState: 'dirty' })
            return true
          }
          const savedProps = renumber(res.data.propositions ?? [])
          set({
            propositions: savedProps,
            relations: relationsFromServer(res.data.relations ?? [], savedProps),
            graphLayout: res.data.graph_layout,
            status: res.data.status,
            lastError: '',
            saveState: 'saved',
            savedAt: nowTime(),
          })
          return true
        } catch (e) {
          set({ lastError: errMsg(e), saveState: 'error' })
          return false
        } finally {
          set({ saving: false })
        }
      }
      const task = saveChain.then(run, run)
      saveChain = task
      return task
    },

    submit: async (): Promise<boolean> => {
      const s = get()
      if (!s.versionId) return false
      // 保存失败必须阻断提交：提交后版本只读，未落库的编辑将无法找回
      const saved = await get().saveNow()
      if (!saved) {
        set({ lastError: `${get().lastError || '保存失败'}；未提交，请修正后重试` })
        return false
      }
      try {
        await api.post(`/versions/${s.versionId}/submit`)
        set({ status: 'submitted', editable: false, lastError: '' })
        return true
      } catch (e) {
        set({ lastError: errMsg(e) })
        return false
      }
    },
  }
})
