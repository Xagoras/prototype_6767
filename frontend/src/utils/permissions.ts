/**
 * 第四批权限收口的判定口径（前端统一从这里取，避免各页面各写一套）。
 * 依据后端下发的标志位：Document.can_manage / Task.can_manage。
 */
import type { Document, User } from '../types'

/** 能否对该文档执行导出 / 定稿 / 图示导出（管理员、任务创建者、该文档裁定者） */
export function canManageDoc(doc: Pick<Document, 'can_manage'> | null | undefined): boolean {
  return !!doc?.can_manage
}

/** 任务内是否至少有一个可管理的文档（决定导出中心是给权限还是给引导） */
export function hasManageableDoc(docs: Pick<Document, 'can_manage'>[]): boolean {
  return docs.some((d) => d.can_manage)
}

/** 指南页是否只读：指南的导入 / 保存 / 激活仅限管理员 */
export function guideIsReadOnly(user: Pick<User, 'is_admin'> | null | undefined): boolean {
  return !user?.is_admin
}
