/**
 * 首次使用引导卡：告诉新用户"现在该做什么"。
 * 命题数达到 threshold 后自动隐藏（用户已经上手），也可手动收起（按文档记忆）。
 */
import { useState } from 'react'

export interface GuideStep {
  n: number
  title: string
  desc?: string
}

interface Props {
  /** 记忆键（一般用文档 id），用于记住"已收起" */
  storageKey: string
  title: string
  steps: GuideStep[]
  /** 当前已完成的步骤数：达到阈值即自动隐藏 */
  progress: number
  threshold: number
}

export default function OnboardingCard({ storageKey, title, steps, progress, threshold }: Props) {
  const key = `onboarding.${storageKey}`
  const [dismissed, setDismissed] = useState(() => localStorage.getItem(key) === '1')
  if (dismissed || progress >= threshold) return null

  return (
    <div className="onboard-card">
      <div className="onboard-head">
        <b>{title}</b>
        <button
          className="link-btn"
          onClick={() => { localStorage.setItem(key, '1'); setDismissed(true) }}
        >
          收起
        </button>
      </div>
      <ol className="onboard-steps">
        {steps.map((s) => (
          <li key={s.n}>
            <span className="onboard-num">{s.n}</span>
            <span>
              <b>{s.title}</b>
              {s.desc && <em>{s.desc}</em>}
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}
