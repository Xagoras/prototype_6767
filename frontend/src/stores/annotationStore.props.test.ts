/**
 * 命题删除与合并的单元测试（覆盖 P0 缺陷修复）：
 * - deleteProp：删除后 seq 重排、关系引用重映射、不得留下悬空引用
 * - mergeProps：按命题 id（而非区间）重映射、合并区间与文本、并引用两者的关系退化移除
 */
import { beforeEach, describe, expect, it } from 'vitest'
import { useAnnotationStore } from './annotationStore'
import type { Document, Proposition, RelationNode } from '../types'

function prop(id: number, start: number, end: number, type: string | null = 'SF'): Proposition {
  return {
    id, version_id: 0, segment_id: null, char_start: start, char_end: end,
    text: `T${id}`, edited_text: null, type_code: type, subtype_code: null,
    flagged: false, flag_note: '', seq: id,
  }
}

function rel(id: number, t: RelationNode['rel_type'], args: RelationNode['args']): RelationNode {
  return { id, version_id: 0, rel_type: t, args, note: '', flagged: false, flag_note: '' }
}

const fakeDoc = { reasoning_text: '0123456789' } as unknown as Document

beforeEach(() => {
  useAnnotationStore.setState({
    propositions: [], relations: [], graphLayout: { positions: {} },
    undoStack: [], redoStack: [], versionId: null, editable: false, doc: null,
  })
})

describe('deleteProp', () => {
  it('删除中间命题后 seq 重排，其余关系引用同步前移', () => {
    useAnnotationStore.setState({
      propositions: [prop(1, 0, 4), prop(2, 4, 8), prop(3, 8, 10)],
      relations: [rel(1, 'S', [{ kind: 'P', id: 1 }, { kind: 'P', id: 3 }])],
    })
    useAnnotationStore.getState().deleteProp(2)
    const s = useAnnotationStore.getState()
    expect(s.propositions.map((p) => p.seq)).toEqual([1, 2])
    expect(s.propositions.map((p) => p.id)).toEqual([1, 3])
    // 原指向 P3 的关系应改指新的 P2（不得静默指向错误命题）
    expect(s.relations[0].args).toEqual([{ kind: 'P', id: 1 }, { kind: 'P', id: 2 }])
  })

  it('引用被删命题的关系连同其引用者一并移除，不留悬空引用', () => {
    useAnnotationStore.setState({
      propositions: [prop(1, 0, 4), prop(2, 4, 8), prop(3, 8, 10)],
      relations: [
        rel(1, 'J', [{ kind: 'P', id: 1 }, { kind: 'P', id: 2 }]),
        rel(2, 'M', [{ kind: 'R', id: 0 }, { kind: 'P', id: 3 }]),
        rel(3, 'S', [{ kind: 'P', id: 1 }, { kind: 'P', id: 3 }]),
      ],
    })
    useAnnotationStore.getState().deleteProp(2)
    const s = useAnnotationStore.getState()
    expect(s.relations.map((r) => r.rel_type)).toEqual(['S'])
    // 保留的关系里不得再出现指向已删命题的 P 引用
    const maxSeq = s.propositions.length
    for (const r of s.relations) {
      for (const a of r.args) {
        if (a.kind === 'P') expect(a.id).toBeLessThanOrEqual(maxSeq)
        else expect(a.id).toBeLessThan(s.relations.length)
      }
    }
  })

  it('删除后仍可撤销（快照入栈）', () => {
    useAnnotationStore.setState({
      propositions: [prop(1, 0, 4), prop(2, 4, 8)],
      relations: [],
    })
    useAnnotationStore.getState().deleteProp(1)
    expect(useAnnotationStore.getState().canUndo).toBe(true)
    useAnnotationStore.getState().undo()
    expect(useAnnotationStore.getState().propositions).toHaveLength(2)
  })
})

describe('mergeProps', () => {
  it('合并相邻命题：区间取并集、文本取原文并集、类型沿用前者', () => {
    useAnnotationStore.setState({
      doc: fakeDoc,
      propositions: [prop(1, 0, 5), prop(2, 5, 10)],
      relations: [],
    })
    useAnnotationStore.getState().mergeProps(1, 2)
    const s = useAnnotationStore.getState()
    expect(s.propositions).toHaveLength(1)
    expect(s.propositions[0].char_start).toBe(0)
    expect(s.propositions[0].char_end).toBe(10)
    expect(s.propositions[0].text).toBe('0123456789')
    expect(s.propositions[0].type_code).toBe('SF')
    expect(s.propositions[0].seq).toBe(1)
  })

  it('合并后关系引用重映射到合并后的命题；并引用两者的关系退化移除', () => {
    useAnnotationStore.setState({
      doc: fakeDoc,
      propositions: [prop(1, 0, 5), prop(2, 5, 10), prop(3, 10, 12)],
      relations: [
        rel(1, 'S', [{ kind: 'P', id: 1 }, { kind: 'P', id: 3 }]),
        rel(2, 'A', [{ kind: 'P', id: 1 }, { kind: 'P', id: 2 }]),
      ],
    })
    useAnnotationStore.getState().mergeProps(1, 2)
    const s = useAnnotationStore.getState()
    expect(s.relations).toHaveLength(1)
    expect(s.relations[0].rel_type).toBe('S')
    // P1 与 P2 合并后，原指向 P1 的引用应指向合并后的序号
    expect(s.relations[0].args[0]).toEqual({ kind: 'P', id: 1 })
    expect(s.relations[0].args[1]).toEqual({ kind: 'P', id: 2 })
  })

  it('合并后不得出现指向不存在命题的关系引用', () => {
    useAnnotationStore.setState({
      doc: fakeDoc,
      propositions: [prop(1, 0, 5), prop(2, 5, 10), prop(3, 10, 12)],
      relations: [rel(1, 'S', [{ kind: 'P', id: 2 }, { kind: 'P', id: 3 }])],
    })
    useAnnotationStore.getState().mergeProps(1, 2)
    const s = useAnnotationStore.getState()
    for (const r of s.relations) {
      for (const a of r.args) {
        if (a.kind === 'P') expect(a.id).toBeLessThanOrEqual(s.propositions.length)
      }
    }
  })
})
