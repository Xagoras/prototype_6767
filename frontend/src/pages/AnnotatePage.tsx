/**
 * 标注工作台（UC-02 命题标注，三栏布局，比例可调）：
 * 左：原文展示区（选区高亮+序号角标）+ 命题列表
 * 中：标签选择 + 操作工具栏（撤销/重做/提交/保存状态）
 * 右：论证图示区（M4 里程碑接入）
 */
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import ArgumentGraph from '../components/graph/ArgumentGraph'
import LabelPicker from '../components/annotate/LabelPicker'
import LabelCheatsheet from '../components/annotate/LabelCheatsheet'
import PropositionList from '../components/annotate/PropositionList'
import RelationBuilder from '../components/annotate/RelationBuilder'
import TeachingEditor from '../components/annotate/TeachingEditor'
import TextPanel from '../components/annotate/TextPanel'
import ConfirmDialog from '../components/common/ConfirmDialog'
import OnboardingCard from '../components/common/OnboardingCard'
import ResizableTriPanel from '../components/common/ResizableTriPanel'
import SaveIndicator from '../components/common/SaveIndicator'
import StatusBadge from '../components/common/StatusBadge'
import { useAnnotationStore } from '../stores/annotationStore'
import { useToast } from '../stores/toastStore'

export default function AnnotatePage() {
  const { documentId } = useParams()
  const [searchParams] = useSearchParams()
  const versionId = searchParams.get('version')
  const isAdjudicateMode = searchParams.get('mode') === 'adjudicate'
  const store = useAnnotationStore()
  const toast = useToast()
  const [confirmSubmit, setConfirmSubmit] = useState(false)
  const [showCheatsheet, setShowCheatsheet] = useState(false)
  const [showTeaching, setShowTeaching] = useState(false)

  useEffect(() => {
    if (documentId) void store.load(Number(documentId), versionId ? Number(versionId) : undefined)
  }, [documentId, versionId])

  const doc = store.doc

  if (store.loading) return <div className="page"><main className="page-body"><div className="empty-hint">加载中…</div></main></div>
  if (!doc) {
    return (
      <div className="page">
        <main className="page-body">
          <div className="error">{store.lastError || '文档不存在'}</div>
          <Link to="/" className="link-btn">返回工作台</Link>
        </main>
      </div>
    )
  }

  const kindLabel = store.kind === 'reference' ? '标准答案标注' : store.kind === 'final' ? '最终版本' : '独立标注'
  const isFinal = store.kind === 'final'
  const submitText = isFinal ? '提交定稿' : '提交标注'

  const doSubmit = async () => {
    setConfirmSubmit(false)
    const ok = await store.submit()
    if (ok) {
      toast.success(isFinal ? '定稿已提交，该文档进入「已裁定」状态' : '标注已提交，版本转为只读')
    }
  }

  return (
    <div className="page annotate-page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · {doc.name}
          <span style={{ marginLeft: 10 }}>
            <StatusBadge status={store.status} scope="version" />
          </span>
          <span className="meta-chip">{kindLabel}</span>
          <span className="meta-chip">指南 {doc.guide_version_snapshot}</span>
        </div>
        <div className="topbar-right">
          <SaveIndicator />
          {store.lastError && <span className="error">{store.lastError}</span>}
          <button className="link-btn" disabled={!store.canUndo} onClick={store.undo} title="Ctrl+Z">撤销</button>
          <button className="link-btn" disabled={!store.canRedo} onClick={store.redo} title="Ctrl+Y">重做</button>
          {store.editable && (
            <button className="primary" onClick={() => setConfirmSubmit(true)}>{submitText}</button>
          )}
          {store.kind === 'reference' && (
            <button className="link-btn" onClick={() => setShowTeaching(true)}>写讲评</button>
          )}
          <button className="link-btn" onClick={() => setShowCheatsheet(true)}>标签速查</button>
          <Link to={`/trace/${doc.id}`} className="link-btn">追溯链</Link>
          <Link to={`/tasks/${doc.task_id}`} className="link-btn">返回任务</Link>
        </div>
      </header>

      {/* 键盘快捷键：Ctrl+Z / Ctrl+Y */}
      <AnnotatePageHotkeys />

      <main className="annotate-main">
        {isAdjudicateMode ? (
          <div className="mode-banner danger">
            <b>裁定定稿模式</b>：本版本是最终版工作副本（以标准答案为基准）。请对照差异清单逐条认可或修改，
            确认无误后点击右上角「{submitText}」；提交后文档进入「已裁定」状态，内容不可再修改。
          </div>
        ) : isFinal ? (
          <div className="mode-banner">
            <b>最终版</b>：这是该文档的定稿结果，只读不可编辑。
          </div>
        ) : (
          <OnboardingCard
            storageKey={`annotate.${doc.id}`}
            title="三步完成标注"
            progress={store.propositions.length}
            threshold={3}
            steps={[
              { n: 1, title: '在左侧原文划选一段论证', desc: '拖动鼠标选中文字，会弹出类型选择条' },
              { n: 2, title: '为选区选择标签类型', desc: '标签体系来自本任务绑定的指南版本' },
              { n: 3, title: '在中栏下方建立关系', desc: '如 S（支持）、A（反驳），右侧图示自动生成' },
              { n: 4, title: '完成后点击右上角「提交标注」', desc: '提交后版本转为只读' },
            ]}
          />
        )}

        <ResizableTriPanel
          left={
            <div className="col-stack">
              <div className="col-pane grow2">
                <TextPanel
                  text={doc.reasoning_text}
                  propositions={store.propositions}
                  readOnly={!store.editable}
                />
              </div>
              <div className="col-pane grow1">
                <PropositionList readOnly={!store.editable} />
              </div>
            </div>
          }
          middle={
            <div className="col-stack">
              <div className="col-pane">
                <LabelPicker />
              </div>
              <div className="col-pane grow1">
                <RelationBuilder />
              </div>
            </div>
          }
          right={
            <div className="col-pane">
              <ArgumentGraph />
            </div>
          }
        />
      </main>

      <LabelCheatsheet
        taxonomy={store.guide?.taxonomy ?? null}
        open={showCheatsheet}
        onClose={() => setShowCheatsheet(false)}
      />
      {showTeaching && (
        <TeachingEditor onClose={() => setShowTeaching(false)} />
      )}

      <ConfirmDialog
        open={confirmSubmit}
        title={isFinal ? '确认提交定稿？' : '确认提交标注？'}
        danger={isFinal}
        confirmText={submitText}
        message={
          isFinal
            ? '提交定稿后，该文档进入「已裁定」状态，最终版内容不可再修改，也不能重新裁定。'
            : '提交后您的标注版本将转为只读，不能再继续编辑。若有内容未成功保存，提交会被自动阻断。'
        }
        onConfirm={() => void doSubmit()}
        onCancel={() => setConfirmSubmit(false)}
      />
    </div>
  )
}

/** 撤销/重做快捷键 */
function AnnotatePageHotkeys() {
  const store = useAnnotationStore()
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        if (e.shiftKey) store.redo()
        else store.undo()
        e.preventDefault()
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        store.redo()
        e.preventDefault()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [store])
  return null
}
