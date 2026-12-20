/**
 * 关系表达式与关系树单元测试。
 * 重点覆盖 P0 缺陷场景：自引用/环引用不得无限递归（否则整页白屏）。
 */
import { describe, expect, it } from 'vitest'
import { allRootExprs, relationExpr, relationTree } from './expr'
import type { RelationArg, RelationNode, RelType } from '../types'

function rel(t: RelType, args: RelationArg[]): RelationNode {
  return { id: 0, version_id: 0, rel_type: t, args, note: '', flagged: false, flag_note: '' }
}

const P = (id: number): RelationArg => ({ kind: 'P', id })
const R = (id: number): RelationArg => ({ kind: 'R', id })

describe('relationExpr', () => {
  it('二元关系生成 S(P1, P2)', () => {
    expect(relationExpr(0, [rel('S', [P(1), P(2)])])).toBe('S(P1, P2)')
  })

  it('嵌套关系按层展开：S(M(J(P1,P2),P3),P4)', () => {
    const relations = [
      rel('J', [P(1), P(2)]),
      rel('M', [R(0), P(3)]),
      rel('S', [R(1), P(4)]),
    ]
    expect(relationExpr(2, relations)).toBe('S(M(J(P1, P2), P3), P4)')
  })

  it('自引用不爆栈：输出环标记', () => {
    const relations = [rel('S', [R(0), P(1)])]
    expect(relationExpr(0, relations)).toBe('S(⟳, P1)')
  })

  it('间接环（A→B→A）不爆栈', () => {
    const relations = [
      rel('S', [R(1), P(1)]),
      rel('A', [R(0), P(2)]),
    ]
    expect(() => relationExpr(0, relations)).not.toThrow()
    expect(relationExpr(0, relations)).toContain('⟳')
  })

  it('越界下标返回 ?', () => {
    expect(relationExpr(9, [rel('S', [P(1), P(2)])])).toBe('?')
  })
})

describe('allRootExprs', () => {
  it('只返回未被其他关系引用的根关系', () => {
    const relations = [
      rel('J', [P(1), P(2)]),
      rel('M', [R(0), P(3)]),
      rel('S', [P(4), P(5)]),
    ]
    const roots = allRootExprs(relations)
    expect(roots.map((r) => r.index)).toEqual([1, 2])
  })
})

describe('relationTree', () => {
  it('嵌套结构展开为对象树', () => {
    const relations = [
      rel('J', [P(1), P(2)]),
      rel('S', [R(0), P(3)]),
    ]
    expect(relationTree(1, relations)).toEqual({
      type: 'S',
      args: [
        { type: 'J', args: [{ proposition_seq: 1 }, { proposition_seq: 2 }] },
        { proposition_seq: 3 },
      ],
    })
  })

  it('环引用标记为 CYCLE', () => {
    const relations = [rel('S', [R(0), P(1)])]
    expect(relationTree(0, relations)).toEqual({
      type: 'S',
      args: [{ type: 'CYCLE', args: [] }, { proposition_seq: 1 }],
    })
  })
})
