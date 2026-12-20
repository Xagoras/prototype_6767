/**
 * toast 容器：挂在应用根部，任何页面调用 useToast() 即可弹提示。
 */
import { useToastStore } from '../../stores/toastStore'

export default function ToastHost() {
  const items = useToastStore((s) => s.items)
  if (items.length === 0) return null
  return (
    <div className="toast-host" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind}`}>{t.text}</div>
      ))}
    </div>
  )
}
