/**
 * 全局类型定义（与后端 schemas/models 对应）
 */

// ---------- 用户与认证 ----------
export interface User {
  id: number
  username: string
  display_name: string
  is_admin: boolean
  roles: ('system_admin' | 'project_manager' | 'annotator' | 'practice_student')[]
  can_adjudicate: boolean
  is_active: boolean
  created_at: string
}

export interface TokenResponse {
  token: string
  token_type: string
}

// ---------- 指南与标签体系 ----------
/** 要素类型定义（由指南 taxonomy 决定，不硬编码） */
export interface ElementDef {
  code: string // 如 "GM"、"IS"
  name: string
  kind: 'prop' | 'non_prop' // 命题要素 / 非命题要素
  description?: string
  cues?: string[] // 标志性表述
  subtypes?: ElementDef[] // GM/SM 的子类型
}

export interface RelationDef {
  code: string // S/A/J/M/I
  name: string
  arity: number // S/A/M=2，J/I>=2
  ordered: boolean // 参数顺序是否有语义（方向）
  formal?: string // 形式化表达示例
  description?: string
}

export interface Taxonomy {
  elements: ElementDef[]
  relations: RelationDef[]
}

export interface Guide {
  id: number
  version: string
  name: string
  source_filename: string
  content_text: string
  taxonomy: Taxonomy
  is_active: boolean
  created_at: string
}

export interface GuidePreview {
  version: string
  name: string
  source_filename: string
  text_preview: string
  content_text: string
  taxonomy: Taxonomy
  duplicate_warning: string | null
}

// ---------- 任务与文档 ----------
export type TaskStatus = 'CREATED' | 'ANNOTATING' | 'ADJUDICATING' | 'OUTPUT'
export type DocStatus =
  | 'CREATED'
  | 'ASSIGNED'
  | 'ANNOTATING'
  | 'SUBMITTED'
  | 'ADJUDICATED'
  | 'OUTPUT'
export type DocType = 'judgment' | 'guiding_case' | 'ref_case'

export interface Task {
  id: number
  name: string
  guide_id: number
  created_by: number
  status: TaskStatus
  annotators_per_doc: number
  settings: Record<string, unknown>
  created_at: string
  // 展示冗余字段
  guide_version?: string
  document_count?: number
  /** 当前用户是否可管理该任务（管理员或创建者） */
  can_manage?: boolean
}

/** 案例信息：按 doc_type 三套字段 */
export interface JudgmentCaseInfo {
  案号: string
  裁判法院: string
  法院层级: string
  审级: string
  裁判日期: string
  案件性质: string
  案由: string
  裁判结果类型: string
}

export interface CaseCaseInfo {
  案例类型: '指导性案例' | '参考案例'
  案件名称: string
  发布时间?: string
  入库编号?: string
  案件类型: string
  相关法条: string
  裁判要点?: string
  裁判要旨?: string
}

export type CaseInfo = JudgmentCaseInfo | CaseCaseInfo | Record<string, string>

/** 颗粒度切割片段（要素区） */
export interface Segment {
  start: number // 相对 reasoning_text 的码点偏移
  end: number
  text: string
}

export interface Document {
  id: number
  task_id: number
  name: string
  doc_type: DocType
  source_filename: string
  original_text: string
  reasoning_text: string
  reasoning_start: number | null
  reasoning_end: number | null
  extraction_method: 'auto' | 'manual_corrected' | 'manual' | 'manual_required'
  case_info: CaseInfo
  base_segments: Segment[]
  guide_version_snapshot: string
  status: DocStatus
  created_at: string
  /** 当前用户在该文档上的角色（annotator/reference/arbiter/creator） */
  my_role?: string | null
  /** 当前用户可否导出/定稿该文档（管理员、创建者或该文档裁定者） */
  can_manage?: boolean
  taxonomy?: Taxonomy | null
}

// ---------- 分配 ----------
export type AssignmentRole = 'annotator' | 'reference' | 'arbiter'

export interface Assignment {
  id: number
  task_id: number
  document_id: number
  user_id: number
  role: AssignmentRole
  assigned_by: number | null
  assigned_at: string
  // 冗余展示字段
  username?: string
  display_name?: string
  document_name?: string
}

/** 上传处理结果（单文件） */
export interface UploadResult {
  filename: string
  ok: boolean
  error: string | null
  document_id: number | null
  extraction_method: string | null
}

// ---------- 标注版本 ----------
export type VersionKind = 'normal' | 'reference' | 'final'
export type VersionStatus = 'draft' | 'submitted'

export interface AnnotationVersion {
  id: number
  document_id: number
  annotator_id: number
  kind: VersionKind
  status: VersionStatus
  graph_layout: GraphLayout
  note: string
  created_at: string
  updated_at: string
  submitted_at: string | null
  // 展示冗余字段
  annotator_name?: string
  document_name?: string
  // my-version / PUT content 返回的完整内容
  propositions?: Proposition[]
  relations?: RelationNode[]
  editable?: boolean
}

/** 图示拖拽结果：visualId（命题 id 或关系 id）→ 坐标 */
export interface GraphLayout {
  positions: Record<string, { x: number; y: number }>
}

export interface Proposition {
  id: number
  version_id: number
  segment_id: number | null
  char_start: number
  char_end: number
  text: string
  edited_text: string | null
  type_code: string | null
  subtype_code: string | null
  flagged: boolean
  flag_note: string
  /** 序号：按 char_start 排序实时计算（后端返回，不落库） */
  seq?: number
  /** 讲评三要素（讲解模式，仅标准答案版本使用） */
  teaching_point?: string | null
  legal_basis?: string | null
  pitfall?: string | null
}

/** 关系参数：命题或嵌套关系节点 */
export interface RelationArg {
  kind: 'P' | 'R'
  id: number
}

export type RelType = 'S' | 'A' | 'J' | 'M' | 'I'

export interface RelationNode {
  id: number
  version_id: number
  rel_type: RelType
  args: RelationArg[]
  note: string
  flagged: boolean
  flag_note: string
  /** 形式化表达式（后端计算，如 "S(M(J(P1,P2,P3),P4),P5)"） */
  expr?: string
}

export interface VersionContent {
  propositions: Proposition[]
  relations: RelationNode[]
  graph_layout: GraphLayout
}

// ---------- 差异比对 ----------
export type DiffCategory =
  | 'identical' // 完全一致
  | 'boundary' // 边界差异
  | 'type' // 类型差异
  | 'subtype' // 子类型差异
  | 'edited_text' // 文字已编辑
  | 'only_a' // 仅基准有
  | 'only_b' // 仅此版本有

export interface PropDiffItem {
  category: DiffCategory
  a_seq: number | null
  b_seq: number | null
  a_text: string | null
  b_text: string | null
  a_type: string | null
  b_type: string | null
  a_subtype: string | null
  b_subtype: string | null
  /** 码点偏移：供热力图按原文顺序排布色带 */
  a_start: number | null
  a_end: number | null
  b_start: number | null
  b_end: number | null
}

export interface RelDiffItem {
  category: DiffCategory | 'direction' | 'nested' | 'missing' | 'extra'
  a_expr: string | null
  b_expr: string | null
}

export interface CompareGroup {
  version_id: number
  annotator_name: string | null
  kind: string
  status: string
  proposition_count: number
  relation_count: number
  granularity_rate: number | null
  prop_diffs: PropDiffItem[]
  relation_diffs: RelDiffItem[]
}

export interface ComparePayload {
  base_version_id: number
  warn_threshold_exceeded: boolean
  groups: CompareGroup[]
}

// ---------- 导出 ----------
export interface ExportRecord {
  id: number
  document_id: number
  task_id: number
  user_id: number
  format: string
  filename: string
  guide_version: string
  created_at: string
  username?: string
}

// ---------- 接口契约（后端由路由表反射派生） ----------

export interface ContractField {
  name: string
  type: string
  required: boolean
  description: string
}

export interface ContractParam {
  name: string
  in: 'path' | 'query'
  type: string
  required: boolean
  description: string
}

export interface ContractAuth {
  name: string
  meaning: string
}

export interface ContractError {
  code: number
  message: string
}

export interface ContractRoute {
  id: string
  method: string
  path: string
  tag: string
  tag_title: string
  handler: string
  summary: string
  description: string
  request_model: string
  request_fields: ContractField[]
  response_model: string
  response_fields: ContractField[]
  params: ContractParam[]
  auth: ContractAuth[]
  infra: string[]
  errors: ContractError[]
}

export interface ApiContract {
  title: string
  api_version: string
  generated_at: string
  total: number
  by_method: Record<string, number>
  tags: { tag: string; title: string; count: number }[]
  routes: ContractRoute[]
}

// ---------- 模块-代码对照表 ----------

export interface ModuleFile {
  path: string
  lines: number
}

export interface ModulePackage {
  name: string
  layer: string
  side: 'backend' | 'frontend'
  path: string
  duty: string
  depends: string[]
  key_types: string[]
  file_count: number
  line_count: number
  files: ModuleFile[]
}

export interface ModuleMap {
  sdd_reference: string
  repo_root: string
  frontend_present: boolean
  generated_at: string
  packages: ModulePackage[]
  totals: { package_count: number; file_count: number; line_count: number }
}

// ---------- 追溯链 ----------

export interface TraceDocument {
  id: number
  name: string
  doc_type: string
  status: string
  guide_version_snapshot: string
  task_id: number
}

export interface TraceTask {
  id: number
  name: string
  status: string
  creator_name: string | null
}

export interface TraceGuide {
  id: number
  version: string
  name: string
  is_active: boolean
}

export interface TraceVersion {
  id: number
  kind: string
  status: string
  annotator_id: number
  annotator_name: string | null
  created_at: string
  submitted_at: string | null
}

export interface TraceProposition {
  id: number
  seq: number
  char_start: number
  char_end: number
  text: string
  type_code: string | null
  subtype_code: string | null
  flagged: boolean
}

export interface TraceArg {
  kind: 'P' | 'R'
  id: number
  seq: number | null
  text: string | null
  type_code: string | null
}

export interface TraceRelation {
  id: number
  index: number
  rel_type: string
  expr: string
  args: TraceArg[]
  flagged: boolean
}

export interface TraceLink {
  relation_index: number
  relation_id: number
  rel_type: string
  expr: string
  role: 'upstream' | 'downstream' | 'peer'
  propositions: TraceProposition[]
}

export interface TracePayload {
  document: TraceDocument
  task: TraceTask
  guide: TraceGuide | null
  version: TraceVersion
  propositions: TraceProposition[]
  relations: TraceRelation[]
  focus_seq: number | null
  links: TraceLink[]
  visible_versions: TraceVersion[]
}

// ---------- 讲解模式与一致性反馈 ----------
/** 标准答案的一条讲评 */
export interface TeachingNote {
  seq: number
  text: string
  type_code: string | null
  subtype_code: string | null
  teaching_point: string | null
  legal_basis: string | null
  pitfall: string | null
}

export interface TeachingPayload {
  version_id: number
  kind: string
  annotator_name: string | null
  notes: TeachingNote[]
}

/** 讲评写入项：按命题序号定位 */
export interface TeachingItem {
  seq: number
  teaching_point: string | null
  legal_basis: string | null
  pitfall: string | null
}

/** 一致性反馈中的一条要素级差异 */
export interface ConsistencyItem {
  category: string
  my_seq: number | null
  my_text: string | null
  my_type: string | null
  my_subtype: string | null
  ref_seq: number | null
  ref_text: string | null
  ref_type: string | null
  ref_subtype: string | null
}

export interface ConsistencyRelItem {
  category: string
  my_expr: string | null
  ref_expr: string | null
}

export interface ConsistencyPayload {
  reference_version_id: number
  reference_annotator: string | null
  granularity_rate: number | null
  threshold_exceeded: boolean
  type_match_rate: number | null
  aligned_count: number
  counts: Record<string, number>
  relation_counts: Record<string, number>
  items: ConsistencyItem[]
  relation_items: ConsistencyRelItem[]
}

// ---------- 操作日志（审计） ----------
export interface AuditLogEntry {
  id: number
  user_id: number | null
  username: string | null
  action: string
  target_type: string
  target_id: number | null
  task_id: number | null
  document_id: number | null
  summary: string
  detail: Record<string, unknown>
  created_at: string
}
