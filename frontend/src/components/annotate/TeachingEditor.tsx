/**
 * 讲评编辑抽屉（评审报告 4.3 第 7 条）：标准答案版本逐条写讲评。
 *
 * 仅标准答案（kind=reference）的持有者可用；讲评三要素：
 * 考点 / 法律依据 / 易错点。保存复用标注 store 的全量保存通道，
 * 后端按 (char_start, char_end) 对齐保留讲评，普通标注保存不会抹掉它。
 */
import { useState } from 'react'
import { useAnnotationStore } from '../../stores/annotationStore'
import type { TeachingItem } from '../../types'

interface Props {
  onClose: () => void
}

interface Draft {
  teaching_point: string
  legal_basis: string
  pitfall: string
}

export default function TeachingEditor({ onClose }: Props) {
  const store = useAnnotationStore()
  // 每次打开都是新挂载（父组件按需渲染本组件），故草稿可直接初始化为当前讲评
  const [drafts, setDrafts] = useState<Record<number, Draft>>(() => {
    const next: Record<number, Draft> = {}
    for (const p of store.propositions) {
      if (p.seq == null) continue
      next[p.seq] = {
        teaching_point: p.teaching_point ?? '',
        legal_basis: p.legal_basis ?? '',
        pitfall: p.pitfall ?? '',
      }
    }
    return next
  })

  const setField = (seq: number, key: keyof Draft, value: string) => {
    setDrafts((prev) => ({ ...prev, [seq]: { ...prev[seq], [key]: value } }))
  }

  const save = async () => {
    const changed: TeachingItem[] = []
    for (const p of store.propositions) {
      if (p.seq == null) continue
      const d = drafts[p.seq]
      if (!d) continue
      if ((p.teaching_point ?? '') === d.teaching_point
        && (p.legal_basis ?? '') === d.legal_basis
        && (p.pitfall ?? '') === d.pitfall) continue
      changed.push({
        seq: p.seq,
        teaching_point: d.teaching_point,
        legal_basis: d.legal_basis,
        pitfall: d.pitfall,
      })
    }
    if (changed.length === 0) {
      onClose()
      return
    }
    const ok = await store.saveTeaching(changed)
    if (ok) onClose()
  }

  const filled = Object.values(drafts).filter(
    (d) => d.teaching_point || d.legal_basis || d.pitfall).length

  // 讲评是教学层数据：标准答案定稿后仍可补写，故不受"标注版本可编辑"限制
  const canWrite = store.versionId != null
    && (store.kind === 'reference' || store.kind === 'final')

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="cheatsheet-drawer teaching-drawer" role="dialog" aria-label="讲评编辑">
        <div className="drawer-head">
          <b>讲评编辑</b>
          <span className="muted-note">已写讲评 {filled} / {store.propositions.length} 条</span>
          <button className="link-btn" onClick={onClose}>取消</button>
        </div>
        <div className="drawer-body">
          {store.propositions.length === 0 && (
            <div className="empty-hint">该版本还没有标注要素，先在左侧划选并标注。</div>
          )}
          {store.propositions.map((p) => {
            if (p.seq == null) return null
            const seq = p.seq
            const d = drafts[seq] ?? { teaching_point: '', legal_basis: '', pitfall: '' }
            return (
              <div key={seq} className="teach-edit-item">
                <div className="teach-edit-head">
                  <span className="teach-seq">P{seq}</span>
                  <span className="teach-type">{p.type_code ?? '未标类型'}</span>
                  <span className="teach-text">{p.text}</span>
                </div>
                <div className="teach-edit-fields">
                  <label>
                    <span>考点</span>
                    <input
                      value={d.teaching_point}
                      placeholder="本要素考察什么"
                      onChange={(e) => setField(seq, 'teaching_point', e.target.value)}
                    />
                  </label>
                  <label>
                    <span>法律依据</span>
                    <input
                      value={d.legal_basis}
                      placeholder="法条 / 司法解释 / 原则"
                      onChange={(e) => setField(seq, 'legal_basis', e.target.value)}
                    />
                  </label>
                  <label>
                    <span>易错点</span>
                    <input
                      value={d.pitfall}
                      placeholder="学生容易标错的地方"
                      onChange={(e) => setField(seq, 'pitfall', e.target.value)}
                    />
                  </label>
                </div>
              </div>
            )
          })}
        </div>
        <div className="drawer-foot">
          <button className="primary" onClick={() => void save()}
            disabled={store.saving || !canWrite}>
            保存讲评
          </button>
          <span className="muted-note">保存后讲评对已提交标注的学生可见</span>
        </div>
      </aside>
    </>
  )
}
