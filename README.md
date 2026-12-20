# 法律论证标注系统（原型）

面向中文裁判文书"裁判理由"部分的法律论证结构标注与图示系统。依据《中文裁判文书说理部分法律论证结构标注与图示指南（v1.1）》，支持命题标注（SF/GF/SM/GM 及子类型）、五种论证关系（支持 S / 反对 A / 组合 J / 匹配 M / 同一 I，含嵌套结构）、论证图示自动生成、多版本裁定与数据导出，并提供**讲解模式（逐条讲评）**、**标注一致性实时反馈**、**标签速查**、**操作审计日志**与**比对报告导出**等教学支持能力。

## 技术栈

| 层 | 选型 | 版本 |
|---|---|---|
| 前端 | React + Vite + TypeScript | 19.2 / 8.3 / 6.0 |
| 图示 | @xyflow/react + @dagrejs/dagre | 12.12 / 3.1 |
| 状态 / 路由 | Zustand / react-router-dom | 5.0 / 7.18 |
| 后端 | FastAPI + SQLAlchemy + Pydantic | 0.143 / 2.1 / 2.13 |
| 存储 | SQLite（文件库，WAL） | 单文件 |
| 鉴权 | JWT（python-jose）+ bcrypt | — |
| 测试 | pytest（后端 62 例）/ vitest（前端 43 例） | 8.x / 5.0 |

前端另有 axios、html-to-image（图示导出）、react-resizable-panels（三栏可调）；静态检查用 tsc + oxlint。

## 快速开始

### 0. 一键启动（推荐）

```bash
双击 启动.bat
```

`启动.bat` 会自动：检查并清理占用 8000/5173 的残留进程 → 创建/初始化 SQLite 库 → 导入演示数据（幂等）→ 启动后端与前端 → 打开浏览器首页。管理面板为 `start_manager.py`（可单独 `python start_manager.py` 启动，带端口占用自愈与心跳看门狗）。

### 1. 启动后端

```bash
cd backend
pip install -r requirements.txt
python -m app.seed --reset     # 重置并导入演示数据
python -m uvicorn app.main:app --port 8000
```

后端健康检查：`http://localhost:8000/api/health`；Swagger：`http://localhost:8000/docs`。

### 2. 启动前端

```bash
cd frontend
npm install
npm run dev                    # http://localhost:5173（/api 代理到 8000）
```

### 3. 演示账号（密码均为 demo123）

| 账号 | 角色 | 用途 |
|---|---|---|
| admin | 管理员 | 用户管理、指南导入 |
| teacher | 教师（任务创建者/标准答案/裁定者） | 建任务、标标准答案、裁定 |
| stu1 | 学生（含 3 处故意标注差异） | 独立标注 |
| stu2 | 学生（与标准答案一致） | 独立标注（演示"一致性通过"） |
| arbiter | 裁定员 | 冲突裁定 |

## 演示流程（E2E 走查）

1. **teacher 登录** → 工作台可见"演示任务：劳务合同纠纷标注（文书一）"
2. 任务详情 → 文档"文书一"（已自动提取裁判理由、已切割、已分配）
3. **teacher 进入标注**（标准答案 P1–P13 / R1–R10 已预置）→ 右栏可见两个论证子图（支持●、反对○、组合/匹配⊕、嵌套结构）→ 拖拽节点、导出 PNG/SVG
4. **stu1 登录** → "我的任务队列" → 查看比对 → 与最终版差异（P4 类型差异、缺 R5、R9 方向反）
5. **teacher** → 裁定页 → 三个版本并排 → 差异清单 → 生成最终版工作副本 → 编辑 → 提交定稿
6. **teacher** → 导出中心 → 导出 JSON / Excel → 文档锁定（再编辑返回 403）→ 导出记录
7. **teacher** → 标准答案标注页 → 右上角「写讲评」→ 逐条填写考点/法律依据/易错点 → 保存
8. **stu1**（已提交标注后）→ 比对页 → 「一致性反馈」卡 + 「讲解模式」查看标准答案逐条讲评
9. **teacher** → 导出中心 → 「比对报告（教学材料）」下载 HTML 报告（**不触发导出锁定**）
10. **admin** → 右上角「操作日志」/ 任务详情页「操作日志」区块 → 查看全局或本任务操作留痕

### 从零开始创建任务

1. `/guides` 导入标注指南（PDF/Word/纯文本，taxonomy 可校对）
2. `/tasks/new` 五步向导：基本信息 → 上传/粘贴文书 → 裁判理由提取校正（边界把手）→ 颗粒度切割确认（合并/拆分）→ 案例信息 + 分配
3. 标注员从工作台"下一条"进入标注 → 提交
4. 裁定者进入裁定 → 最终版 → 导出

## 教学支持与治理功能（评审报告 4.3 / 4.4）

| 需求 | 功能 | 入口 | 实现位置 |
|---|---|---|---|
| 4.3-⑦ 讲解模式 | 标准答案版本逐条写讲评（考点 / 法律依据 / 易错点），学生在比对页与裁定页查看 | 教师：标注页「写讲评」；学生：比对页/裁定页「讲解模式」 | 写入口 `PUT /versions/{id}/teaching`（与标注提交状态解耦，标准答案定稿后仍可补写）、读入口 `GET /documents/{id}/teaching`；前端 `annotate/TeachingEditor.tsx`、`adjudicate/TeachingPanel.tsx` |
| 4.3-⑧ 一致性实时反馈 | 本人提交后可见与标准答案的差异统计（类型一致率 / 颗粒度差异率 / 要素差异 / 关系差异 + 逐条定位） | 比对页顶部「一致性反馈」卡 | `services/consistency.py` + `api/annotations.py` `/consistency`；前端 `common/ConsistencyCard.tsx` |
| 4.3-⑨ 标签速查 | 由指南 taxonomy 派生（要素类型 / 非命题要素 / 论证关系三段，含说明、提示语、形式化写法） | 标注页右上角「标签速查」抽屉 | 前端 `annotate/LabelCheatsheet.tsx`（taxonomy 已含 description/cues，无需后端改动） |
| 4.3-⑩ 审计日志 | 统一操作日志（登录/建任务/流转/分配/提交/裁定/导出/写讲评），管理员可见全局、任务创建者见本任务、其他人仅本人 | 全局：`/audit-logs`；任务级：任务详情页「操作日志」区块 | `models/audit.py` + `services/audit.py` + `api/audit.py`；前端 `common/AuditLogTable.tsx`、`utils/auditLabels.ts` |
| 4.3-⑪ 前端测试 | deleteProp / mergeProps（seq 重映射 + 悬空引用修复）、relationExpr / relationTree（环检测） | `npm test` | `stores/annotationStore.props.test.ts`、`utils/expr.test.ts` |
| 4.3-⑫ 文档与启动 | README（本文）+ `启动.bat` 一键启动 + `start_manager.py` 管理面板 | 仓库根目录 | `启动.bat`、`start_manager.py` |
| 4.2-⑤ 比对报告导出 | 单文件 HTML 比对报告（概览卡片 / 版本谱系 / 逐版本差异 / 裁定记录），可作教学材料归档 | 导出中心「比对报告（教学材料）」 | `services/compare_report.py` + `api/exports.py` `/compare-report`（**只写审计，不锁定文档**） |

**权限边界（教学数据不得提前泄露）**：讲评与一致性反馈均要求"本人已提交标注"后才可见，且只返回差异定位与统计量，不整体返回标准答案原文；写讲评仅标准答案（`kind=reference`）持有者与管理者可用。

## 核心规则实现（对照指南 v1.1）

- **颗粒度**（§2.3）：句号第一次切割、句内逗号/分号考查子句、双引号内容为基本单位、过渡语词（"因此，"等）并入后一要素
- **要素类型**（§4）：IS / Non / SF / GF / SM（SM、SM-C）/ GM（GM-L、GM-I、GM-U、GM-M、GM-O），由指南 taxonomy 驱动，不硬编码
- **关系与嵌套**（§5.2/5.3）：`S(J(p1,p2),p3)`、`M(J(p1,p2),p3)`、`J(M1,M2)`、`S(M(p1,p2),p3)`、`A(p3,S(p1,p2))`、多层嵌套自内而外逐层构造
- **图示**（§6）：矩形=命题（仅序号）；●=支持、○=反对、⊕=组合/匹配、框内"/"=同一；嵌套按层级独立成节点
- **一致性控制**（§8）：双人独立标注、颗粒度差异率 10% 阈值提示、多版本比对裁定

## 测试

```bash
cd backend && python -m pytest tests/ -q    # 62 例（extraction/segmentation/expr/flow/一致性/讲评/审计/报告）
cd frontend && npm test                      # 43 例（treeToGraph 嵌套 13 + expr 环检测 8 + store 删除/合并 10 + charIndex 5 + 权限 3 + 状态 4）
```

## 页面路由

| 路由 | 页面 | 说明 |
|---|---|---|
| `/` | 工作台 | 我的任务队列、演示入口、本人操作日志链接 |
| `/login` | 登录 | JWT 登录，写登录审计 |
| `/guides` | 指南管理 | 导入/校对 taxonomy |
| `/tasks/new` | 任务创建 | 五步向导（抽取→切割→分配） |
| `/tasks/:id` | 任务详情 | 文档列表、分配、状态流转、**本任务操作日志** |
| `/annotate/:documentId` | 标注工作台 | 三栏可调、标签速查、写讲评、撤销/重做 |
| `/compare/:documentId` | 比对页 | 差异清单、**一致性反馈卡**、**讲解模式** |
| `/adjudicate/:documentId` | 裁定页 | 多版本并排、裁定、**讲解模式** |
| `/exports/:taskId` | 导出中心 | JSON/Excel/图示导出、**比对报告 HTML** |
| `/trace/:documentId` | 追溯链 | 要素→关系→版本→裁定的追溯视图 |
| `/audit-logs` | 操作日志 | 全局审计（管理员全部 / 其他人本人） |
| `/api-docs` | 接口契约 | 48 个方法端点 / 43 条路径的契约与参数说明 |
| `/architecture` | 架构自述 | 模块地图、数据流、关键约定 |

## 目录结构

```
prototype_6767/
  启动.bat            # 一键启动（清端口 → 建库 → 播种 → 起服务 → 开浏览器）
  start_manager.py    # 启动管理面板（端口占用自愈 + 心跳看门狗）
  README.md / CLAUDE.md
backend/
  app/
    api/          # auth/users/guides/tasks/documents/assignments/annotations
                  #   adjudication/exports/audit 审计/meta 接口契约/trace 追溯链
    models/       # 11 张表（users/guides/tasks/documents/assignments/
                  #   annotation_versions/propositions/relation_nodes/adjudications/exports/audit_logs）
    schemas/      # pydantic 出入参（含 audit/consistency/teaching/trace）
    services/     # parser 解析+规范化 / extraction 裁判理由提取 / segmentation 颗粒度切割
                  #   expr 关系校验与表达式 / diff 多版本比对 / export_json / export_excel
                  #   audit 审计写入 / consistency 一致性反馈 / compare_report 比对报告 HTML
    main.py       # 应用装配 + 幂等补列（teaching_point/legal_basis/pitfall）
    seed.py       # 演示数据种子
  tests/          # pytest：extraction/segmentation/expr/flow/consistency/audit
frontend/
  src/
    components/
      annotate/   # TextPanel 选区高亮 / PropositionList / LabelPicker / RelationBuilder
                  #   LabelCheatsheet 标签速查 / TeachingEditor 讲评编辑
      graph/      # treeToGraph 关系树→图示（核心）/ ArgumentGraph / 自定义节点
      adjudicate/ # VersionColumn / DiffPanel / DiffHeatmap 差异热力图 / TeachingPanel 讲解面板
      common/     # ConsistencyCard 一致性反馈 / AuditLogTable 操作日志 / SaveIndicator 等
    pages/        # 登录/工作台/指南/任务创建/任务详情/标注/裁定/比对/导出中心
                  #   TracePage 追溯链 / AuditLogPage 操作日志 / ApiDocsPage 接口契约
                  #   ArchitecturePage 架构自述
    stores/       # authStore / annotationStore（undo/redo + 防抖保存 + 讲评写入）
    utils/        # charIndex 码点选区 / layout dagre / expr / permissions / auditLabels
```

## 说明与取舍

- **序号不落库**：命题序号按原文字符偏移实时排序计算，删除/合并自动重排（Q8）
- **保存为全量替换**：undo/redo 快照恢复与防抖保存共用同一端点，规避操作逆运算复杂度
- **导出锁定**：任一导出记录产生即文档 OUTPUT，所有写端点 403（"导出后数据可查看但不可修改"）；**比对报告导出是例外**——只写审计不锁文档（作为教学材料归档，不影响继续编辑）
- **讲评按区间对齐保留**：保存是全量替换，若不按 `(char_start, char_end)` 对齐回填，讲评会被普通标注保存抹掉；前端 payload 需携带三个讲评字段
- **图片导出**：前端 html-to-image 截取图示视口（后端不重复实现图元渲染，避免两套图元标准漂移）
- **压缩包下载**：原型以逐文件下载替代（需求 5.2 折衷）
- **审计不单独提交事务**：`services/audit.record()` 只 `db.add`，由调用方在同一事务里 commit，避免半截审计记录

---

# 开发者指南（二次修改 / Bug 修复）

> 使用 Claude Code 开发时请优先阅读仓库根目录的 **CLAUDE.md**（自动加载的项目速览）。
> 本节为人工阅读版，与 CLAUDE.md 内容一致。

## 架构与数据流

```
浏览器（React）
 ├─ TextPanel 选区 → charIndex.ts 计算码点偏移
 ├─ annotationStore（zustand）
 │    ├─ 本地模型：命题 seq / 关系 args 用 seq+下标
 │    ├─ undo/redo 快照栈（上限 50）+ 防抖保存（1.2s）
 │    └─ 保存 = 全量 PUT /versions/{id}/content（delete+insert）
 ├─ treeToGraph.ts：关系树 → React Flow 节点/边（六类嵌套）
 └─ ArgumentGraph：dagre 布局 + 手动位置优先 + 拖拽回写 graph_layout

后端（FastAPI + SQLite）
 ├─ parser.py：文件解析 + 文本规范化（服务器文本是唯一权威）
 ├─ extraction.py：裁判理由自动提取（judgment / guiding_case+ref_case 两套规则）
 ├─ segmentation.py：颗粒度切割（引号保护/句切/子句/过渡词归并）
 ├─ expr.py：关系树校验（元数/环/叶子）+ 形式化表达式
 ├─ diff.py：命题对齐（精确边界→IoU）+ 关系指纹差异 + 颗粒度差异率
 ├─ consistency.py：本人 vs 标准答案的一致性反馈（复用 diff 的对齐结果）
 ├─ compare_report.py：单文件 HTML 比对报告（教学材料）
 ├─ audit.py：操作审计写入（与业务同事务提交）
 └─ 锁定：exports 记录产生 → document.status=OUTPUT → 写端点 403
```

## 按需求找文件（修改指引）

| 想改什么 | 改哪里 |
|---|---|
| 新增/调整标签（要素类型、子类型） | 指南 taxonomy（`backend/app/services/taxonomy.py` + `seed/guide_v1_1.json`），前端自动跟随，**勿在前端硬编码** |
| 新增关系类型 | taxonomy + `treeToGraph.ts` expand + 后端 `expr.py` 校验 + `RelationBuilder` REL_DEFS |
| 图示样式/图元 | `components/graph/nodes/*.tsx`（节点外观）+ `treeToGraph.ts`（结构） |
| 颗粒度切割规则 | `backend/app/services/segmentation.py`（+ `tests/test_segmentation.py`） |
| 裁判理由提取规则 | `backend/app/services/extraction.py`（+ `tests/test_extraction.py`） |
| 差异比对算法 | `backend/app/services/diff.py`（一致性反馈复用它，见 `consistency.py`） |
| 一致性反馈指标口径 | `backend/app/services/consistency.py`（阈值常量与分类计数） |
| 讲评字段与展示 | 后端 `models/annotation.py` 三字段 + `api/annotations.py` `/teaching`；前端 `TeachingEditor.tsx` / `TeachingPanel.tsx` |
| 比对报告版式 | `backend/app/services/compare_report.py`（内联 CSS，单文件自包含） |
| 审计动作与可见范围 | `backend/app/services/audit.py`（动作枚举）+ `api/audit.py`（权限过滤）+ 前端 `utils/auditLabels.ts` |
| 标签速查内容 | 指南 taxonomy 的 `description`/`cues`（前端 `LabelCheatsheet.tsx` 自动派生） |
| 导出格式 | `backend/app/services/export_json.py` / `export_excel.py` |
| 标注交互（选区/命题列表） | `TextPanel.tsx` / `PropositionList.tsx` / `annotationStore.ts` |
| 权限/流程控制 | `backend/app/auth.py`（依赖断言）+ 各 API 模块 |

## 关键约定（违反会产生隐蔽 bug）

1. **字符索引 = Unicode 码点**（JS `Array.from` / Python 切片天然一致），偏移相对 `reasoning_text`
2. **前端不二次规范化文本**——渲染与提交的文本一律来自服务器返回，否则偏移错位（保存时后端校验，不一致 409）
3. **关系 args 两套表示**：本地/保存 payload 用「seq + 数组下标」，服务器落库用「数据库主键」。
   前端 `relationsFromServer()` 负责转换——漏转会崩溃（历史 bug）
4. **保存后必须应用服务器响应**（全量替换后 id 已变）
5. **流程不可回退**：任务状态机单向流转（回退 409）；文档导出后锁定（写端点 403）
6. **删除/合并命题必须重映射关系引用**：删除命题后其余命题 seq 前移，关系里的 `P` 引用要按**命题 id** 重映射；
   引用了被删命题的关系连同其引用者一并删除，合并后同时引用两个被合并命题的关系退化为自引用须移除——否则留下悬空引用 → 表达式递归越界 → 整页白屏
7. **教学数据必须后置可见**：讲评与一致性反馈只在"本人已提交"后开放；写讲评仅标准答案持有者/管理者可用

## 调试与排查

```bash
# API 调试：Swagger 文档（可直接调用接口）
http://localhost:8000/docs

# 重置数据（演示账号 demo123：admin/teacher/stu1/stu2/arbiter）
python -m app.seed --reset

# 快速验证一段逻辑（不需要起服务）
cd backend && python -c "from app.services.segmentation import segment_reasoning; print(segment_reasoning('测试。文本，切割。'))"

# 后端测试（62 例）/ 前端测试（43 例）
cd backend && python -m pytest tests/ -q
cd frontend && npm test
```

### 常见问题

| 现象 | 原因与处理 |
|---|---|
| 端口 8000/5173 被占用 | 用"启动.bat"会自愈清理；手动：`netstat -ano` 找 PID 后 `taskkill //F //PID <pid>`（Git Bash 双斜杠） |
| 标注页 RelationBuilder 白屏/报错 | 关系 args 转换遗漏——检查 `relationsFromServer` 调用点；或删除/合并命题后留下悬空引用（见关键约定 6） |
| 保存命题返回 409 | 文本与服务器原文不一致（可能前端做了二次规范化），重新选区 |
| 保存后讲评消失 | 全量替换时未按 `(char_start, char_end)` 回填讲评字段（见关键约定与 `annotations.py` 的 `old_teaching`） |
| 一致性反馈 403「请先提交标注」 | 接口要求本人已提交版本，属预期行为 |
| 操作日志看不到他人记录 | 非管理员只可见本人；任务级日志仅任务创建者可见全量 |
| 测试失败找不到表 | TestClient 需 `with TestClient(app) as c:` 触发建表 |
| 中文文件名下载乱码 | 走 `exports.py` 的 RFC 5987 编码，勿改动 disposition 逻辑 |
| 一键启动 12 秒自动停止 | 浏览器页面未正常打开心跳未上报；确认页面已加载（心跳在 main.tsx 模块级） |

## 验证清单（改动后跑一遍）

1. `cd backend && python -m pytest tests/ -q` 全绿（62 例）
2. `cd frontend && npx tsc -b && npm test` 全绿（43 例），`npx oxlint src` 无新增告警
3. `npx vite build` 构建通过
4. `python -m app.seed --reset` 后按 README"演示流程"手工走查（teacher 标准答案 → 写讲评 → stu1 提交后看一致性反馈与讲解模式 → 裁定 → 导出锁定 → 比对报告不锁定 → 操作日志留痕）
