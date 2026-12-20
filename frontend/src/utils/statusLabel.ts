/**
 * 状态中文字典：把后端英文枚举翻译为用户可读的中文。
 * 界面直接显示 ADJUDICATED / OUTPUT 之类内部状态既看不懂，
 * 也会把后端字段名固化成对外契约，改名时全站都要跟着改。
 */

type Scope = 'task' | 'doc' | 'version'

const TASK_LABELS: Record<string, string> = {
  CREATED: '已创建',
  ANNOTATING: '标注中',
  ADJUDICATING: '裁定中',
  OUTPUT: '已输出',
}

const DOC_LABELS: Record<string, string> = {
  CREATED: '已创建',
  ASSIGNED: '已分配',
  ANNOTATING: '标注中',
  SUBMITTED: '待裁定',
  ADJUDICATED: '已裁定',
  OUTPUT: '已锁定',
}

const VERSION_LABELS: Record<string, string> = {
  draft: '草稿',
  submitted: '已提交',
}

const DICTS: Record<Scope, Record<string, string>> = {
  task: TASK_LABELS,
  doc: DOC_LABELS,
  version: VERSION_LABELS,
}

/** 取状态中文名；未知状态原样返回（便于发现遗漏而不显示空白） */
export function statusLabel(status: string, scope: Scope = 'doc'): string {
  return DICTS[scope][status] ?? status
}
