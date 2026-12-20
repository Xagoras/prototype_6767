/** 操作日志动作的中文标签（后端 services/audit.py 的 ACTIONS 对应） */
export const ACTION_LABEL: Record<string, string> = {
  login: '登录',
  task_create: '创建任务',
  task_status: '任务流转',
  assign: '分配标注',
  unassign: '撤销分配',
  version_submit: '提交版本',
  adjudicate: '裁定',
  export: '导出最终版',
  compare_report: '导出比对报告',
  teaching_edit: '编辑讲评',
}
