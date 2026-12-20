/**
 * 二次确认对话框：用于不可逆操作（导出锁定、提交定稿、阶段流转等）。
 * 受控组件，由调用方持有 open 状态；ESC 取消，回车确认。
 */
import { useEffect } from 'react'

interface Props {
  open: boolean
  title: string
  message: React.ReactNode
  confirmText?: string
  cancelText?: string
  /** 危险操作：确认按钮用强调色 */
  danger?: boolean
  onConfirm: () => void
  onCancel: () => void
}

export default function ConfirmDialog({
  open, title, message, confirmText = '确定', cancelText = '取消', danger, onConfirm, onCancel,
}: Props) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onCancel])

  if (!open) return null

  return (
    <div className="modal-mask" onClick={onCancel}>
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="modal-title">{title}</h3>
        <div className="modal-message">{message}</div>
        <div className="modal-actions">
          <button className="link-btn" onClick={onCancel}>{cancelText}</button>
          <button className={danger ? 'primary danger' : 'primary'} onClick={onConfirm}>
            {confirmText}
          </button>
        </div>
      </div>
    </div>
  )
}
