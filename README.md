# 裁判文书法律论证标注系统

本地运行的前后端演示项目：Vue 3 + Element Plus + Vue Router + Pinia，Python FastAPI，SQLite。无需云服务。旧 React 原型源码仍保留在 `frontend/`，当前启动器运行 `frontend-vue/`；旧版业务路由已从 FastAPI 装配中移除，数据访问统一使用新的安全 API。

## 启动

### Windows 一键启动

双击根目录 `启动.bat`。首次运行会创建 `.venv`、安装 `backend/requirements.txt` 和 `frontend-vue/package.json` 依赖，然后启动 API、SQLite 演示数据和 Vite 页面。浏览器地址：<http://localhost:5173>。关闭启动控制台或网页后服务会停止。

需要本机安装 Python 3、Node.js 和 npm。若自动依赖安装失败，可手动执行：

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Push-Location frontend-vue
npm install
Pop-Location
.venv\Scripts\python.exe start_manager.py
```

### 分开运行

终端一：

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

终端二：

```powershell
Push-Location frontend-vue
npm run dev
Pop-Location
```

开发 API 文档：<http://127.0.0.1:8000/docs>，健康检查：<http://127.0.0.1:8000/api/health>。新版默认 SQLite 文件位于 `backend/data/legal_reasoning.db`，与旧 React 原型的 `app.db` 分离；测试或演示可通过 `DB_URL` 使用临时库。

## 演示账号

统一密码：`123456`。

| 账号 | 角色 | 附加裁定权限 | 可演示内容 |
|---|---|---:|---|
| `admin` | `admin` | 否 | 用户角色配置、全局任务与导出管理 |
| `leader` | `project_leader` | 是 | 建任务、上传文书、任务分配、冲突裁定与导出 |
| `labeler` | `labeler` | 否 | 已分配任务的标注、撤销重做、关系图 |
| `student` | `student` | 否 | 独立练习案例、提交并与参考答案比对 |

演示账号由 `backend/app/secure_seed.py` 幂等创建；启动时会补齐预置演示账号与案例。管理员也可新增账号、禁用账号、组合角色并切换 `review_permit`。

## 安全边界

- JWT 只包含用户标识和标准过期声明，不含角色或权限。每个 API 请求都用 token 中的用户 ID 回查 SQLite 用户行，停用账号立即失效。
- 每个业务 API 在后端检查功能权限，并按任务 ID 验证创建人、标注分配名单或裁定分配名单。前端路由、菜单、`v-permission` 只优化体验，不能授权数据访问。
- 学生只能访问 `/api/practice/*`。`practice_cases` 与 `practice_drafts` 独立于正式任务和标注表，正式数据 API 对学生返回 403。
- 裁定 API 必须同时满足 `review_permit=True` 和任务 `assign_review_users` 包含当前用户 ID；仅有项目负责人角色不自动获得裁定权限。
- 正式标注提交后由服务端锁为只读；导出只允许管理员或任务创建者读取已确认终版，并写入导出记录。
- 老 React 业务 API 不再注册到应用，避免旧权限实现绕过新规则。健康检查和心跳接口不返回业务数据。

## 核心流程

1. 项目负责人创建任务并粘贴或上传 PDF、Word、TXT 文书；可为任务分别分配标注人和裁定人。
2. 标注员只看到分配给自己的任务，选择原文生成命题，配置 SF/GF/SM/GM 与 GM 二级标签，创建 S/A/J/M/I 关系（支持关系嵌套），实时调整论证图，保存并提交。
3. 获得附加裁定权限且被分配到该任务的裁定者读取各标注版本，采纳版本或编辑 JSON 终稿，填写专家备注并确认入库。
4. 任务负责人或管理员导出 JSON，记录留在导出列表。
5. 学生打开独立练习案例，完成命题标注、保存草稿或提交后查看标准答案。练习永不进入正式数据集。

标注工作台用可拖拽分隔线调整四区大小：裁判理由原文、命题列表、关系操作、论证图示；图中命题节点可拖拽。非命题标签为 IS、AS、SS、JG、JD、Non-O；GM 子标签为 GM-L、GM-I、GM-U、GM-M、GM-O。

## API 范围

| 路径 | 功能权限 | 数据权限 |
|---|---|---|
| `POST /api/auth/login`、`GET /api/auth/me` | 登录 / 当前认证账号 | 后端从 user 表读取角色与状态 |
| `/api/user/*` | 仅 `admin` | 管理员操作用户记录；不能停用当前账号 |
| `/api/task/*` | `admin` 或 `project_leader` | 负责人仅访问自己创建的任务 |
| `/api/label/*` | `labeler` | 任务 `assign_label_users` 必须包含本人 |
| `/api/review/*` | `review_permit=True` | 任务 `assign_review_users` 必须包含本人 |
| `/api/practice/*` | `student` | 草稿查询始终附加当前学生 ID |
| `/api/export/*` | `admin` 或 `project_leader` | 负责人只能导出自己创建且已有终版的任务 |

请求需携带 `Authorization: Bearer <access_token>`。未认证返回 401；已登录但角色或行权限不足返回 403。

## 检查

安装后端依赖后，在仓库根目录运行：

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest tests/test_secure_api.py -q
Pop-Location
```

检查前端类型和生产构建：

```powershell
Push-Location frontend-vue
npm run build
npm audit
Pop-Location
```

安全回归覆盖 JWT 不含角色、数据库角色变更对旧 token 即时生效、学生正式数据隔离、未分配任务 403、裁定附加权限与行级名单双重校验、正式标注提交后只读、练习答案提交后可见、非法关系引用拒绝及旧路由未注册。
