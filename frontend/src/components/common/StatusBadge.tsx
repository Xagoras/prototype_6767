/**
 * 状态徽章：统一显示中文状态，保留 status-XXX 类名用于配色。
 */
import { statusLabel } from '../../utils/statusLabel'

interface Props {
  status: string
  /** 状态所属域（任务/文档/版本），决定用哪套中文字典 */
  scope?: 'task' | 'doc' | 'version'
  title?: string
}

export default function StatusBadge({ status, scope = 'doc', title }: Props) {
  return (
    <span className={`status-badge status-${status}`} title={title ?? status}>
      {statusLabel(status, scope)}
    </span>
  )
}
