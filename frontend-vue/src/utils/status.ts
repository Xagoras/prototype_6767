/** 任务流程状态的中文展示（后端取值：created / assigned / finalized）。 */
const STATUS_LABELS: Record<string, string> = {
  created: '已创建',
  assigned: '已分配',
  finalized: '已定稿',
}

export function taskStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

export function taskStatusTagType(status: string): 'info' | 'primary' | 'success' | 'warning' {
  if (status === 'finalized') return 'success'
  if (status === 'assigned') return 'primary'
  if (status === 'created') return 'info'
  return 'warning'
}
