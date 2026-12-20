/**
 * 保存状态指示：顶栏三态（已保存 / 有未保存修改 / 保存失败）。
 * 只显示"保存中…"会让用户不知道改动是否已经落库。
 */
import { useAnnotationStore } from '../../stores/annotationStore'

export default function SaveIndicator() {
  const { saveState, savedAt, editable } = useAnnotationStore()
  if (!editable) return null

  switch (saveState) {
    case 'saving':
      return <span className="save-state saving">保存中…</span>
    case 'dirty':
      return <span className="save-state dirty">有未保存修改</span>
    case 'error':
      return <span className="save-state error">保存失败</span>
    case 'saved':
      return <span className="save-state saved">已保存 {savedAt ?? ''}</span>
    default:
      return null
  }
}
