import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuthStore } from '../stores/authStore'
import { hasPermission } from '../utils/rolePermissions'

type PracticeProp = { text: string; label: string }
type PracticeState = { propositions: PracticeProp[]; submitted: boolean }

const exercises = [
  {
    id: 'labor-pay',
    title: '劳务报酬纠纷',
    source: '模拟案例 · 民事审判',
    text: '本院认为，依法成立的合同受法律保护。当事人应当按照约定全面履行自己的义务。本案中，原告提交的欠条能够证明双方约定的劳务报酬数额，被告未按约支付，应承担继续履行责任。',
    answer: [
      { text: '依法成立的合同受法律保护。', label: 'GM-L' },
      { text: '当事人应当按照约定全面履行自己的义务。', label: 'GM-L' },
      { text: '原告提交的欠条能够证明双方约定的劳务报酬数额', label: 'SF' },
      { text: '被告未按约支付，应承担继续履行责任。', label: 'SM' },
    ],
  },
  {
    id: 'service-contract',
    title: '服务合同争议',
    source: '模拟案例 · 合同审判',
    text: '双方签订的服务合同系真实意思表示，内容不违反法律、行政法规的强制性规定。原告已依约完成服务，被告未提交证据证明服务存在瑕疵，故应支付剩余服务费。',
    answer: [
      { text: '双方签订的服务合同系真实意思表示', label: 'SF' },
      { text: '内容不违反法律、行政法规的强制性规定。', label: 'GM-L' },
      { text: '原告已依约完成服务', label: 'SF' },
      { text: '被告未提交证据证明服务存在瑕疵', label: 'SF' },
      { text: '故应支付剩余服务费。', label: 'SM' },
    ],
  },
]

const storageKey = (username: string, exerciseId: string) => `argument-practice:${username}:${exerciseId}`

function readState(username: string, exerciseId: string): PracticeState {
  try {
    const value = localStorage.getItem(storageKey(username, exerciseId))
    return value ? JSON.parse(value) as PracticeState : { propositions: [], submitted: false }
  } catch {
    return { propositions: [], submitted: false }
  }
}

export default function PracticePage() {
  const user = useAuthStore((state) => state.user)
  const [exerciseId, setExerciseId] = useState(exercises[0].id)
  const [state, setState] = useState<PracticeState>(() => readState(user?.username ?? 'guest', exercises[0].id))
  const [quote, setQuote] = useState('')
  const [label, setLabel] = useState('SF')
  const exercise = exercises.find((item) => item.id === exerciseId) ?? exercises[0]
  const username = user?.username ?? 'guest'

  useEffect(() => setState(readState(username, exerciseId)), [username, exerciseId])
  useEffect(() => {
    localStorage.setItem(storageKey(username, exerciseId), JSON.stringify(state))
  }, [username, exerciseId, state])

  const addProp = () => {
    const text = quote.trim()
    if (!text || !exercise.text.includes(text)) return
    setState((current) => ({ ...current, submitted: false, propositions: [...current.propositions, { text, label }] }))
    setQuote('')
  }

  const matchCount = state.propositions.reduce((count, item) => count + (exercise.answer.some((answer) => answer.text === item.text && answer.label === item.label) ? 1 : 0), 0)
  const removeProp = (index: number) => setState((current) => ({ ...current, submitted: false, propositions: current.propositions.filter((_, itemIndex) => itemIndex !== index) }))

  return (
    <div className="page practice-page">
      <header className="topbar"><div className="brand">学生练习 <span className="practice-local-tag">本地练习</span></div><div className="topbar-right"><span className="user-name">{user?.display_name || user?.username}</span>{hasPermission(user, 'work') && <Link to="/" className="link-btn">工作台</Link>}</div></header>
      <main className="page-body practice-body">
        <section className="practice-heading">
          <div><span className="eyebrow">PRACTICE STUDIO</span><h1>论证结构练习</h1></div>
          <select value={exerciseId} onChange={(event) => setExerciseId(event.target.value)} aria-label="选择练习案例">{exercises.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select>
        </section>
        <div className="practice-workbench">
          <section className="practice-source">
            <div className="practice-panel-head"><div><span className="eyebrow">{exercise.source}</span><h2>{exercise.title}</h2></div><span className="practice-count">{state.propositions.length} 条命题</span></div>
            <p className="practice-text">{exercise.text}</p>
            <label className="form-row"><span>命题文本（从上方原文中选取或粘贴）</span><textarea rows={3} value={quote} onChange={(event) => setQuote(event.target.value)} placeholder="输入一段完整命题；内容需来自案例原文" /></label>
            <div className="practice-add-row"><select value={label} onChange={(event) => setLabel(event.target.value)} aria-label="命题标签"><option value="SF">SF 个别事实判断</option><option value="GF">GF 一般事实判断</option><option value="SM">SM 个别规范判断</option><option value="GM-L">GM-L 法律条文</option><option value="GM-I">GM-I 法律解释</option><option value="GM-U">GM-U 习惯与行业惯例</option><option value="GM-M">GM-M 道德与价值观念</option><option value="GM-O">GM-O 其他规范判断</option></select><button className="primary" onClick={addProp} disabled={!quote.trim() || !exercise.text.includes(quote.trim())}>添加命题</button></div>
            <div className="practice-propositions">{state.propositions.length === 0 ? <div className="empty-hint">从案例原文中添加命题并选择标签</div> : state.propositions.map((item, index) => <div className="practice-prop" key={`${item.text}-${index}`}><span className="practice-index">P{index + 1}</span><span>{item.text}</span><b>{item.label}</b><button className="del-btn" onClick={() => removeProp(index)} aria-label={`删除命题 ${index + 1}`}>×</button></div>)}</div>
            <button className="primary practice-submit" onClick={() => setState((current) => ({ ...current, submitted: true }))} disabled={state.propositions.length === 0}>提交练习并比对答案</button>
          </section>
          <section className="practice-answer">
            <div className="practice-panel-head"><div><span className="eyebrow">REFERENCE ANSWER</span><h2>标准参考答案</h2></div>{state.submitted && <span className="practice-score">匹配 {matchCount} / {exercise.answer.length}</span>}</div>
            <div className="practice-answer-list">{exercise.answer.map((item, index) => {
              const matched = state.submitted && state.propositions.some((prop) => prop.text === item.text && prop.label === item.label)
              return <div className={`practice-answer-item${matched ? ' matched' : ''}`} key={`${item.text}-${index}`}><span>P{index + 1}</span><div>{item.text}<small>{item.label}</small></div>{state.submitted && <b>{matched ? '匹配' : '待完善'}</b>}</div>
            })}</div>
            {state.submitted && <div className="practice-feedback">练习结果仅保存在当前浏览器，不会进入正式任务或导出数据。</div>}
          </section>
        </div>
      </main>
    </div>
  )
}