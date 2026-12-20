/**
 * 差异热力图（裁定页与教学比对页共用）。
 *
 * 把基准版本的命题按其在裁判理由原文中的位置排成一条色带：
 * 颜色表示该处与对照版本的差异类别，一眼看出「差异集中在哪里」；
 * 下方给出颗粒度差异率仪表（含 10% 阈值刻度）与图例。
 * 点击色带可回调定位到差异清单中的对应条目。
 */
import type { CompareGroup, PropDiffItem } from '../../types'

interface Props {
  group: CompareGroup | null
  baseLabel: string
  otherLabel: string
  selectedSeq?: number | null
  onSelectSeq?: (seq: number | null) => void
}

interface Segment {
  seq: number
  category: string
  left: number
  width: number
  text: string
  type: string | null
}

/** 差异类别 → 色带颜色与中文名 */
const CATEGORY_STYLE: Record<string, { color: string; label: string }> = {
  identical: { color: '#2e6b4f', label: '一致' },
  boundary: { color: '#c9a227', label: '边界差异' },
  type: { color: '#d0842f', label: '类型差异' },
  subtype: { color: '#b8863f', label: '子类型差异' },
  edited_text: { color: '#8c2f39', label: '文字已编辑' },
  only_a: { color: '#7a3a55', label: '仅基准有' },
  only_b: { color: '#2a4a7a', label: '仅此版本有' },
}

const THRESHOLD = 0.1

export default function DiffHeatmap({ group, baseLabel, otherLabel, selectedSeq, onSelectSeq }: Props) {
  if (!group) return <div className="empty-hint">加载差异中…</div>

  const aSide = group.prop_diffs.filter(
    (d): d is PropDiffItem & { a_start: number; a_end: number } =>
      d.a_start != null && d.a_end != null,
  )
  const onlyB = group.prop_diffs.filter((d) => d.category === 'only_b' && d.b_seq != null)

  if (aSide.length === 0) {
    return <div className="heat-empty">该版本没有可按原文位置排布的命题，无法生成热力图。</div>
  }

  const minStart = Math.min(...aSide.map((d) => d.a_start))
  const maxEnd = Math.max(...aSide.map((d) => d.a_end))
  const span = Math.max(1, maxEnd - minStart)

  const segments: Segment[] = aSide.map((d) => ({
    seq: d.a_seq ?? 0,
    category: d.category,
    left: ((d.a_start - minStart) / span) * 100,
    width: ((d.a_end - d.a_start) / span) * 100,
    text: d.a_text ?? '',
    type: d.a_type,
  }))

  const rate = group.granularity_rate
  const gaugeMax = Math.max(0.2, (rate ?? 0) * 1.25, THRESHOLD * 1.6)
  const ratePct = rate != null ? Math.min(100, (rate / gaugeMax) * 100) : 0
  const thresholdPct = (THRESHOLD / gaugeMax) * 100

  const counts = new Map<string, number>()
  for (const d of group.prop_diffs) {
    counts.set(d.category, (counts.get(d.category) ?? 0) + 1)
  }

  return (
    <div className="heatmap">
      <div className="heat-title">
        差异热力图（按裁判理由原文位置排布）
        <span className="heat-sub">{baseLabel} ↔ {otherLabel}</span>
      </div>

      <div className="heat-strip" role="img" aria-label="命题差异热力色带">
        {segments.map((s) => {
          const style = CATEGORY_STYLE[s.category] ?? CATEGORY_STYLE.identical
          const active = selectedSeq != null && selectedSeq === s.seq
          return (
            <button
              key={`${s.seq}-${s.category}`}
              className={`heat-seg${active ? ' active' : ''}`}
              style={{ left: `${s.left}%`, width: `${Math.max(s.width, 0.8)}%`, background: style.color }}
              title={`P${s.seq} · ${style.label}${s.type ? ` · ${s.type}` : ''}\n${s.text}`}
              onClick={() => onSelectSeq?.(s.seq)}
            >
              <span className="heat-seg-label">P{s.seq}</span>
            </button>
          )
        })}
      </div>

      {onlyB.length > 0 && (
        <div className="heat-extra">
          <span className="heat-extra-label">仅此版本有（未出现在基准中，无法定位原文位置）：</span>
          {onlyB.map((d) => (
            <button
              key={`onlyb-${d.b_seq}`}
              className="heat-extra-chip"
              onClick={() => onSelectSeq?.(d.a_seq ?? null)}
              title={d.b_text ?? ''}
            >
              P{d.b_seq}
            </button>
          ))}
        </div>
      )}

      <div className="heat-gauge-row">
        <span className="heat-gauge-label">颗粒度差异率</span>
        <div className="heat-gauge">
          <div className="heat-gauge-fill" style={{ width: `${ratePct}%` }} />
          <div className="heat-gauge-threshold" style={{ left: `${thresholdPct}%` }} />
        </div>
        <span className={`heat-gauge-value${rate != null && rate > THRESHOLD ? ' over' : ''}`}>
          {rate == null ? '—' : `${Math.round(rate * 100)}%`}
        </span>
      </div>
      {rate != null && rate > THRESHOLD && (
        <div className="heat-warn">⚠ 差异率超过 10% 阈值：两份标注的切割粒度明显不同，请优先核对切割范围。</div>
      )}

      <div className="heat-legend">
        {[...counts.entries()]
          .sort((a, b) => b[1] - a[1])
          .map(([cat, n]) => {
            const style = CATEGORY_STYLE[cat] ?? { color: '#999', label: cat }
            return (
              <span key={cat} className="heat-legend-item">
                <i style={{ background: style.color }} />
                {style.label} {n}
              </span>
            )
          })}
      </div>
    </div>
  )
}
