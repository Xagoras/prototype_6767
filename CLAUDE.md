# CLAUDE.md — 项目速览（供 Claude Code 快速进入工作状态）

法律论证标注系统原型：对中文裁判文书“裁判理由”做法律论证结构标注与图示。
当前活动实现为 V3.x：`frontend-vue/`（Vue 3 + Element Plus）+ `backend/app/api/secure.py`（安全 API）。
旧 React 原型源码保留在 `frontend/` 与 `backend/app/api/` 其他模块中；旧业务路由已不在 FastAPI 装配中注册，仅作历史参考。

## 技术栈与结构

- **后端** `backend/`：FastAPI + SQLAlchemy 2 + SQLite（`backend/data/legal_reasoning.db`）
  - `app/main.py`：只注册 `secure.router`；启动时建表、迁移用户列并 `seed_secure_demo()`；`/api/health`、`/api/heartbeat`
  - `app/api/secure.py`：唯一业务 API（auth / user / task / label / review / practice / export / evaluation / taxonomy）
  - `app/auth.py`：JWT（仅 `user_id` + `exp`）+ bcrypt；每个请求回查数据库用户行（停用立即失效）
  - `app/models/secure.py`：`SecureTask` / `FormalAnnotation` / `PracticeCase` / `PracticeDraft` / `SecureExportRecord` 等
  - `app/secure_seed.py`：演示账号 admin / leader / labeler / student（统一密码 `123456`）、演示任务与两个练习案例
  - `app/label_taxonomy.py`：v1.2 标签元数据（`GET /api/taxonomy`）
  - `app/services/`：parser（上传文件解析+规范化）、segmentation（颗粒度切割）、preannotate（规则预标注）、
    counterfactual（反事实分析）、argument_commentary（模板讲评 + 可选大模型）、llm_preannotate（大模型预标注）、llm_provider、suggestion_eval、
    expr / diff / extraction 等（后几者为旧 React 时代保留的纯函数）
- **前端** `frontend-vue/`：Vue 3 + Vite + Element Plus（中文 locale）+ Pinia + Vue Router
  - `src/api/client.ts`：axios 实例、401/403 拦截、`apiError`（整理 FastAPI 字符串/数组 detail）、`blobApiError`
  - `src/stores/auth.ts`：token、当前用户、`homePath`（按角色落到默认工作区）
  - `src/router/index.ts`：角色 / `reviewPermit` 路由守卫；`/` 在守卫中落到 `auth.homePath`
  - `src/views/`：LoginView、LeaderTasksView、AdminUsersView、LabelTasksView、LabelWorkView（标注工作台 + 智能预标注 / 智能辅助弹窗）、
    ReviewView、PracticeView、ExportsView、ForbiddenView
  - `src/utils/charIndex.ts`（码点偏移/高亮/选区）、`src/utils/status.ts`（任务状态中文展示）
  - `src/constants/taxonomy.ts` 与后端 `label_taxonomy.py` 口径一致
  - `tests/`：`node --test`（charIndex / taxonomy / status / client）

## 常用命令（Windows，Git Bash）

```bash
# 一键启动（backend 8000 + Vite 5173 + 打开浏览器；关闭网页 12s 后自动停服务）
./启动.bat            # 或：python start_manager.py

# 后端
cd backend && ../.venv/Scripts/python.exe -m app.secure_seed
cd backend && ../.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
cd backend && ../.venv/Scripts/python.exe -m pytest tests/test_v12_base.py tests/test_preannotate.py \
  tests/test_secure_api.py tests/test_counterfactual.py tests/test_commentary.py \
  tests/test_suggestion_eval.py tests/test_task_guards.py \
  tests/test_llm_config.py tests/test_llm_preannotate.py -q       # 当前 57 passed

# 前端
cd frontend-vue && npm test        # node --test，20 passed
cd frontend-vue && npm run build   # vue-tsc --noEmit && vite build
```

注意：`backend/tests/` 下 `test_flow.py`、`test_e2e_demo.py`、`test_acl_*.py`、`test_batch*.py` 是已下线的旧 React API 测试，
现在会失败，不属于验证范围（与 V3.0 前的 `conftest.py` 旧 fixture 配套）。

## 关键设计约定（修改代码前必读）

1. **字符偏移 = Unicode 码点**，相对 `task.document_content`。保存/裁定/练习端点通过
   `validate_annotation(..., require_offsets=True)` 强制校验 `document_content[start:end] == text`（422）。
   前端用 `src/utils/charIndex.ts`（`Array.from` 计数）。
2. **服务器文本是唯一权威**：文本规范化只在上传时由 parser.py 做，前端不二次规范化。
3. **命题顺序按 char_start 插入排序**；关系 `args` 为 0 基命题下标或嵌套关系对象 `{type, args:[...]}`。
   删除命题时级联重映射/删除关系（`LabelWorkView.removeProp`），关系下拉 `p:n` / `r:n` 必须同步修复
   （`repairRelationSelects` / `resetRelationSelects`），否则会带着越界下标保存 422。
4. **提交后只读**：`PUT /api/label/task/{id}` 对已提交版本返回 409；前端「提交标注」先二次确认。
5. **任务状态** `created → assigned → finalized`；已有终版的任务重新分配不降级；已有任意标注/终版的任务禁止替换文书（409）。
   `DELETE /api/task/{id}`（仅管理员或任务创建者，`leader_task` 门禁）级联删除该任务的 `FormalAnnotation`（含终版）与 `SecureExportRecord`；其他负责人 403。
6. **权限**：JWT 不含角色，逐请求回查 DB；每个端点先功能权限（`require_roles`）再行级校验
   （`leader_task` / `labeler_task` / `reviewer_task`）；裁定需 `review_permit=True` 且 `assign_review_users` 含本人；
   学生只能访问 `/api/practice/*`。
7. **分析类接口只读不落库**（counterfactual / commentary / suggestion-evaluation），权限为已分配标注员，
   先 `validate_annotation(require_offsets=True)`。
8. **标签体系不硬编码**：后端 `label_taxonomy.py` 与前端 `constants/taxonomy.ts` 保持同一口径；
   GM 必须有 `GM-L/I/U/M/O`，SM 可空或 `SM-C`。
9. **LLM 账号级配置**：`/api/llm/config`（GET/PUT/DELETE，按登录账号读写 `user_llm_settings` 表：base_url/model/api_key/timeout_sec）优先于环境变量 `LLM_BASE_URL / LLM_API_KEY / LLM_MODEL / LLM_TIMEOUT_SEC`；账号未填 Key 时继承环境变量 Key；接口**永不回显 api_key**（只给 `api_key_set`）；讲评接口按当前账号生效配置调用 `generate_commentary(..., llm_settings=)`，未配置或失败自动回退离线模板。前端讲评「使用大模型增强」在未配置时先弹「大模型配置（当前账号）」窗口（智能辅助菜单「大模型配置…」/ 弹窗内「大模型设置」也可打开）。`GET /api/label/task/{id}/suggestions?use_llm=true` 用同一账号配置做大模型预标注（`services/llm_preannotate.py`：模型输出经服务端按原文逐字定位换算码点偏移、校验标签/关系后返回 `engine="llm"`；未配置或失败回退规则引擎并带 `fallback_reason`）；预标注弹窗开关「使用大模型生成候选」未配置时也先弹配置窗口。UI 命名：`智能辅助 ▾`（论证讲评 / 反事实分析 / 预标注评测 / 大模型配置…）。 讲评的内置 system 提示词在 `argument_commentary.COMMENTARY_SYSTEM_PROMPT`，user 消息带 `analysis` 结构化摘要（结论/关键前提/可替代前提/关键关系/单点依赖）；模型返回缺节时由 `_merge_template_sections` 用模板补齐五节。
10. **教学数据与导出**：导出仅允许管理员或任务创建者，且必须有 `is_final=True` 终版；每次导出写 `SecureExportRecord`。

## 易错点 / 历史 bug

- bcrypt 与 passlib 不兼容 → 已直接使用 bcrypt 库（auth.py），不要引回 passlib
- Git Bash 下 `taskkill /F` 会被路径转换 → 用 `taskkill //F //PID`
- `vue-tsc -b` 曾把编译结果写到 `src/` 下的同名 `.js`（遮蔽 `.ts` 源文件）→ build 脚本改为
  `vue-tsc --noEmit && vite build`，tsconfig 已设 `noEmit`；不要再改回 `-b`
- Element Plus `el-tag` 默认带过渡动画：`v-if`/`v-else` 切换时新旧标签会短暂同时存在，测试/截图需等待 ≥400ms；
  弹窗打开动画同理
- FastAPI 422 的 `detail` 是数组 → 统一走 `apiError`，不要直接渲染 `detail`
- 中文文件名 HTTP 下载头需 RFC 5987 编码（旧导出模块），当前导出文件名 `task-{id}.json`
- PDF 提取的中文间空格由 parser.py 规范化清除
- FastAPI TestClient 需 `with TestClient(app)` 才触发启动钩子；测试用 `DB_URL` 环境变量隔离数据库
- 心跳机制：`frontend-vue/src/main.ts` 模块级 `fetch('/api/heartbeat')`（3s），`start_manager.py` 12s 超时自动关停——不要移进组件
- `validate_annotation` 也用于终版裁定：`relations` 中 S/A/M 恰 2 个参数、J/I 至少 2 个，嵌套深度 ≤ 24

## 验证改动

- 后端：上述 9 个测试文件（当前 57 passed）
- 前端：`cd frontend-vue && npm test`（20 passed）+ `npm run build`
- 端到端：可用 `docs/测试文书-合同货款与违约金.txt`（11 条候选 + 4 条“因此”关系）在临时库走
  预标注 → 全部采纳 → 反事实/讲评/评测 → 提交 → 裁定 → 导出 → 学生练习 → 管理员建账号
- 演示库操作前备份 `backend/data/legal_reasoning.db`，测试用临时库（`DB_URL`）

## Git / GitHub

- 远程：`https://github.com/Xagoras/prototype_6767`（SSH 不可用，走 HTTPS，凭据由 Git Credential Manager 管理）
- 提交信息中文，格式：`M# 主题：内容`；每个里程碑/功能完成即提交推送
- Issue / triage / 领域文档约定见 `docs/agents/`、`GLOSSARY.md`、`docs/adr/`
