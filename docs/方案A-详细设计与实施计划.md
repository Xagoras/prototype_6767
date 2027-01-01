# 方案 A 详细设计与实施计划

> 方向：**可解释 AI + 人机协同 + 教学反馈**，默认完全离线可用；LLM 能力作为可选增强，配置后启用、失败自动回退。
> 前置状态：已回退「说理结构分析引擎」；保留 v1.2 地基优化与智能预标注助手。

---

## 0. 目标与原则

### 0.1 方案 A 包含的三个功能
1. **论证反事实分析**：模拟移除某个要素/关系，判断哪些结论失去支持，识别关键前提与可替代前提（无需 LLM）。
2. **AI 论证讲评（离线模板 + 可选 LLM）**：把当前结构翻译成带 P 编号引用的自然语言讲评与改进建议；未配置 LLM 时使用离线模板。
3. **AI 预标注评测看板**：统计规则预标注的采纳率、标签修改率、忽略率与关系命中情况，证明辅助标注是否有效。

附加演示资产：
4. 可上传测试文书 `docs/测试文书-合同货款与违约金.txt`
5. 预标注规则微调（引导句合并、SM 判定优先）与对应测试

### 0.2 原则
- **不自动改数据**：三个功能全部是只读分析/生成，不写入标注 payload。
- **可解释**：所有结论可回溯到 `P序号`、关系表达式或命中规则。
- **离线兜底**：无网络、无 API Key 时所有页面与演示仍完整可用。
- **不改数据库结构**：所有计算基于现有 `FormalAnnotation.payload` JSON，无需迁移。
- **不干扰现有流程**：选区、撤销/重做、保存、提交只读、练习、裁定、导出行为不变。

---

## 1. 功能一：论证反事实分析

### 1.1 用户价值
- 教学：直观解释“组合 J 缺一不可”和“独立支持可替代”的区别。
- 标注复核：找出哪些前提是结论成立的关键（单点依赖），哪些支持关系是脆弱环节。
- 不依赖大模型也能体现“可解释推理”，比单纯打分更有说服力。

### 1.2 语义模型（明确规则，避免歧义）
输入为前端当前 payload：`{ propositions: [...], relations: [...] }`（关系以嵌套树表示，命题参数为 0 基下标）。

**表达式成立判定（给定仍存活的命题集合 alive）**
```
holds(P_i) = i in alive
holds(J(a1..an)) = 所有 ai 都 holds（缺一不可）
holds(I(a1..an)) = 至少一个 ai holds（同一表达，存活成员仍可代表）
holds(M(a,b)) = holds(a) 且 holds(b)
holds(S(a,b)) = holds(a) 且 holds(b)
holds(A(a,b)) = holds(a) 且 holds(b)
```

**支持与结论**
- 支持：对所有去重后的 S 关系节点 `S(premise, target)`，若 `holds(premise)` 且 `holds(target)`，则 target 中的命题获得一条支持。
- 结论候选：`type_code == "SM"` 的要素 ∪ 所有作为 S 关系 target 叶子的命题。
- 结论基线状态：
  - `supported`：至少 1 条有效支持；
  - `contested`：存在 A 关系攻击该结论或其支持关系（只作提示，不自动取消支持）；
  - `unsupported`：无有效支持（例如 SM 未接入任何 S 关系）。
- 反对关系当前作为 **attacked 标记** 输出，不改变“结构上是否存在支持”，避免过度推断。

**反事实动作**
1. **移除命题 i**：`alive = 全部命题 - {i}`
   - 对每个仍存活的结论重新计算支持状态；
   - 若某结论基线 supported、移除后 unsupported → 记录“失去支持”；
   - 若所有受影响结论都能由其他支持替代 → 记为“可替代要素/非关键”。
2. **移除关系根 r**：禁用 `payload.relations[r]` 后重新计算同上。

**自动归纳输出**
- `critical_propositions`：移除后会导致至少一个结论失去支撑的命题（关键前提）。
- `substitutable_propositions`：参与支持但移除后不影响任何结论的命题（可替代前提）。
- `critical_relations`：移除后导致结论失去支撑的根关系。
- `single_point_conclusions`：只有 1 条有效支持来源的结论（脆弱点）。
- `teaching_notes`：解释性提示，例如：
  - “P1、P2 通过组合 J 共同支持 P3，任一缺失都会使 P3 失去支撑（缺一不可）”；
  - “P1、P2 分别独立支持 P3，移除 P1 后 P3 仍由 P2 支持（可替代前提）”。

### 1.3 后端设计
- 新模块：`backend/app/services/counterfactual.py`
  - `analyze_counterfactual(payload: dict) -> dict`
  - `simulate_remove(payload: dict, target: {"kind": "proposition"|"relation", "index": int}) -> dict`
  - 内部复用纯函数：表达式解析/去重、`holds`、叶子收集、结论状态计算。
- 新接口：`POST /api/label/task/{task_id}/counterfactual`
  - 权限：`labeler_task`（仅任务分配标注员）
  - 请求体：`{ "payload": {...}, "action"?: { "kind": "proposition"|"relation", "index": 0 } }`
  - 校验：`validate_annotation(payload, task.document_content, require_offsets=True)`
  - 返回结构（草案）：
    ```json
    {
      "conclusions": [
        {
          "index": 3, "seq": 4, "text": "...", "type_code": "SM",
          "status": "supported|contested|unsupported",
          "support_count": 1,
          "supporters": [{"expression": "S(J(P1,P2),P4)", "premises": [1, 2], "attacked": false}]
        }
      ],
      "critical_propositions": [{"index": 0, "seq": 1, "text": "...", "affects": [4]}],
      "substitutable_propositions": [{"index": 1, "seq": 2, "text": "...", "targets": [4]}],
      "critical_relations": [{"index": 0, "expression": "S(J(P1,P2),P4)", "affects": [4]}],
      "single_point_conclusions": [4],
      "teaching_notes": ["..."],
      "scenario": null,
      "disclaimer": "以上仅为基于标注结构的反事实分析，不构成法律评价。"
    }
    ```
    - 带 `action` 时返回 `scenario`：
      ```json
      {
        "action": {"kind": "proposition", "index": 1},
        "before": [{"seq": 4, "status": "supported"}],
        "after": [{"seq": 4, "status": "unsupported"}],
        "lost_support": [{"seq": 4, "reason": "组合前提 P2 缺失，J 不成立"}],
        "explanation": "若移除 P2：P4 失去支撑（P1 与 P2 为组合关系，缺一不可）"
      }
      ```

### 1.4 前端设计
- 工作台操作区增加「反事实分析」入口（放在“分析 ▾”下拉或独立按钮，避免顶栏过挤；细节见 §4）。
- 弹窗「反事实分析」：
  - 顶部说明 + 免责声明；
  - 结论卡片：`P# + 状态标签（有支撑/被反对/无支持）+ 支持来源表达式`；
  - 关键前提 / 可替代前提 / 关键支持关系 chips；
  - 交互模拟：下拉或点击选择“移除某命题/某关系”→ 调接口展示 `若移除 P2：P4 失去支撑…`，可点击“恢复基线”；
  - 点击任意 `P#` 引用：关闭弹窗并高亮定位原文（复用现有 `focusProposition`）；
  - 教学提示卡片：突出 J 组合 vs 独立支持对比。
- 样式沿用现有弹窗体系（`analysis-*` 样式可重新定义或命名为 `counterfactual-*`）。

### 1.5 测试用例
后端 `backend/tests/test_counterfactual.py`（TDD）：
1. 独立支持 `S(P1,P3), S(P2,P3)`：移除 P1 后 P3 仍 supported；P1/P2 均非关键。
2. 组合支持 `S(J(P1,P2),P3)`：移除 P1 后 P3 unsupported；P1、P2 都列为关键前提；teaching_note 含“缺一不可”。
3. 链式结构 `S(P1,P2), S(P2,P3)`：P2 关键；结论状态正确。
4. 反对关系 `A(P1,P3)`：`attacked` / contested 标记正确。
5. 无关系要素：SM 结论 unsupported；孤立提示正确。
6. 移除关系模拟：禁用关键根关系后结论失去支撑。
7. 接口权限：标注员可访问、leader/student 403；payload 非法偏移 422。

---

## 2. 功能二：AI 论证讲评（离线模板 + 可选 LLM）

### 2.1 用户价值
- 学生/初学者：把图结构翻译成“人话”，知道每条推理链怎么读、哪里有问题。
- 教师：可直接用于课堂讲评；讲评带 P 编号引用，点击可定位原文。
- 答辩展示：体现“生成式 AI 助教”，同时保留离线可解释模板兜底。

### 2.2 离线模板讲评（默认，无网络/无 Key 可用）
- 新模块：`backend/app/services/argument_commentary.py`
  - `build_template_commentary(payload) -> dict`
  - 内部调用反事实分析结果，生成结构化 sections；每段带 `refs`（P 序号数组）。
- 建议输出结构：
  ```json
  {
    "mode": "template",
    "llm_used": false,
    "llm_available": false,
    "sections": [
      {"id": "overview", "title": "结构概览", "items": [{"text": "当前共标注 8 个要素、4 条关系，其中 2 条支持关系、1 条组合关系。", "refs": []}]},
      {"id": "chains", "title": "推理链讲解", "items": [
        {"text": "P1（原告已依约交付货物…）与 P2（合同约定…）先构成组合关系 J，再共同支持 P4（被告应支付…）。", "refs": [1, 2, 4]}
      ]},
      {"id": "critical", "title": "关键前提与脆弱点", "items": [...]},
      {"id": "suggestions", "title": "改进建议", "items": [...]},
      {"id": "guide_tip", "title": "指南要点提示", "items": [...]}
    ],
    "disclaimer": "讲评由规则模板/可选模型基于标注结构生成，仅供教学参考，不构成法律意见。"
  }
  ```
- 模板覆盖内容：
  1. 概览：要素数、命题类型分布、关系数、结论数；
  2. 推理链：对每个 supported 结论逐条翻译支持表达式（J 用“缺一不可/共同支持”，独立 S 用“分别支持”，M 用“匹配”，A 用“反对/质疑”）；
  3. 关键前提/可替代前提/单点依赖；
  4. 改进建议（规则触发）：
     - SM 无支持 → “P# 是结论性判断，但尚未接入支持关系”；
     - 命题层孤立要素 → “P# 未参与任何关系”；
     - 有 GM 与 SF/SM 但无 M → “规范与事实之间尚未标注匹配关系 M”；
     - 存在重复/环（轻量检查）→ 提示。
  5. 指南要点：按当前结构挑选 1–2 条 v1.2 规则提示（如 `S(J(P1,P2),P3)` 与 `S(P1,P3)+S(P2,P3)` 的区别）。

### 2.3 可选 LLM 实现（默认关闭）
- 新模块：`backend/app/services/llm_provider.py`
  - 配置全部来自环境变量，不引入新依赖（使用已有 `httpx`）：
    - `LLM_BASE_URL`（OpenAI 兼容地址，如 `http://127.0.0.1:11434/v1` 或云端地址）
    - `LLM_API_KEY`（可选）
    - `LLM_MODEL`
    - `LLM_TIMEOUT_SEC`（默认 15）
  - `llm_configured() -> bool`；未配置时返回 false，绝不发起网络请求。
  - `chat_completion(messages, timeout) -> str`：`POST {base}/chat/completions`。
- LLM 讲评流程：
  1. 系统提示：角色为“法律论证结构标注助教”，仅依据 v1.2 指南与提供的结构数据，不得虚构 P 编号；
  2. 用户输入：`payload` 的轻量摘要（要素 P 序号/类型/文本、关系表达式、反事实摘要）+ 输出格式要求（JSON sections）；
  3. 解析返回内容（兼容 ```json 代码块）；校验 sections/refs 结构；
  4. 任意失败（未配置、超时、HTTP 错误、空内容、JSON 解析失败）→ 自动回退离线模板，响应标记 `llm_used=false` + `fallback_reason`。
- 隐私与安全：
  - API Key 不落库、不返回前端、不打日志；
  - 默认离线；仅用户主动勾选“使用 LLM”且配置可用时发送必要文本；
  - LLM 生成内容只展示，不写数据库、不改标注。
- 接口：`POST /api/label/task/{task_id}/commentary`
  - 请求体：`{ "payload": {...}, "use_llm": false }`
  - 权限/校验同反事实接口；
  - 返回：`{ mode, llm_used, llm_available, fallback_reason?, sections[], disclaimer }`
  - 模板与 LLM 都返回统一 sections 结构，前端无需区分渲染。

### 2.4 前端设计
- 入口按钮：「AI 讲评」（推荐放顶栏或“AI 助手 ▾”下拉）。
- 弹窗「AI 论证讲评」：
  - 展示 sections（标题 + 文本段落），`refs` 渲染为可点击 `P#` 徽标，点击定位原文；
  - 若 `llm_available`：显示“使用 LLM 增强生成”开关/按钮，点击重新请求 `use_llm=true`；显示当前模式标签（离线模板 / LLM）；
  - 按钮：「复制讲评」（navigator.clipboard / fallback）与「关闭」；
  - 回退时显示小提示“LLM 不可用，已使用离线模板生成”。
  - 免责声明置底。

### 2.5 测试用例
- `test_commentary.py`：
  1. 组合支持结构模板输出包含“组合/缺一不可”与正确 refs；
  2. 独立支持模板输出包含“分别支持/可替代”；
  3. SM 无支持 → 改进建议包含对应 P 序号；
  4. 无关系/空标注不报错，返回合理概览；
  5. 接口权限 403；非法 payload 422；
  6. 未配置 LLM 时 `use_llm=true` → 返回 template 成功，`llm_used=false`，不发起网络（可通过 monkeypatch 断言）。
  7. LLM provider 解析/回退可用 mock 测（可选）。

---

## 3. 功能三：AI 预标注评测看板

### 3.1 用户价值
- 证明“智能预标注到底有没有用”：采纳率、改标率、忽略率、各标签表现。
- 研究/答辩视角：形成“AI 建议 → 人工确认 → 可量化评测”的数据飞轮叙事。
- 不需要额外埋点/改表：直接对比“当前预标注建议”和“当前/最终标注 payload”。

### 3.2 后端设计
- 新模块：`backend/app/services/suggestion_eval.py`
  - `evaluate_suggestions(document_content, payload) -> dict`
  - 规则：
    1. 调用 `suggest_annotations(document_content)` 获取建议要素与关系；
    2. 要素匹配：按 `(char_start, char_end, text)` 对齐：
       - 存在且 `type_code` + `subtype_code` 一致 → `adopted`；
       - 存在但标签/子类型不同 → `label_modified`；
       - 不存在 → `ignored`；
    3. 关系匹配：将建议 `from_index/to_index` 映射到建议要素的 span，再映射到 payload 中相同 span 的命题下标；在 payload 所有关系节点（含嵌套）的形式化表达式集合中查找 `S(Px,Py)` → `adopted` 或 `ignored`；
    4. `manual_extras`：payload 中不属于任何建议要素（span/text 不匹配）的数量。
  - 指标：
    - `elements`: total / adopted / label_modified / ignored / adoption_rate / modification_rate
    - `by_label`: 按建议标签分组统计 adoption_rate
    - `relations`: total / adopted / ignored / adoption_rate
    - `manual_extras`
  - 输出示例：
    ```json
    {
      "elements": {
        "total": 5, "adopted": 4, "label_modified": 0, "ignored": 1,
        "acceptance_rate": 0.8, "modification_rate": 0.0,
        "by_label": [
          {"label": "GM-L", "total": 2, "adopted": 2, "label_modified": 0, "ignored": 0, "acceptance_rate": 1.0}
        ]
      },
      "relations": {"total": 1, "adopted": 1, "ignored": 0, "acceptance_rate": 1.0},
      "manual_extras": 1
    }
    ```
- 接口：
  1. 单任务（工作台）：`POST /api/label/task/{task_id}/suggestion-evaluation`
     - 权限：`labeler_task`；请求体 `{ "payload": {...} }`；校验偏移；只读。
  2. 汇总看板（负责人/管理员）：`GET /api/evaluation/suggestions`
     - 权限：`admin` / `project_leader`；负责人仅统计自己创建的任务；
     - 对每个任务取 `is_final=True` 终版 payload（没有终版则跳过或标记未定稿），运行同一评测；
     - 返回 `{ "overview": {...按要素数汇总...}, "by_label": [...], "tasks": [{"task_id","name","acceptance_rate",...}] }`。

### 3.3 前端设计
- 工作台「预标注评测」弹窗（放在“分析 ▾”下拉/按钮）：
  - 顶部指标卡：要素采纳率、标签修改率、忽略数、关系采纳率、人工新增数；
  - 按标签表格：建议标签 / 总数 / 采纳 / 改标 / 忽略 / 采纳率（可加简单进度条）；
  - 说明文字：指标由“当前预标注建议 vs 当前标注”计算，保存后刷新。
- 导出中心（`ExportsView.vue`）增加「预标注效果评测」区块：
  - 展示各已定稿任务的采纳率/改标率/关系命中率表格 + 总体汇总；
  - 仅负责人/管理员可见（与导出中心权限一致）。

### 3.4 测试用例
- `test_suggestion_eval.py`：
  1. 全部采纳 → acceptance_rate = 1，label_modified=0，ignored=0；
  2. 改标签 → label_modified 正确；
  3. 删除/不采纳 → ignored 正确；
  4. 人工新增要素 → manual_extras 正确；
  5. 关系建议被采纳/未采纳统计正确；
  6. 空标注返回全 0 不报错；
  7. 接口权限：labeler 单任务可访问；leader/student 403；leader 汇总接口只看到自己的任务。

---

## 4. 前端交互与布局整合

为避免顶栏按钮过多影响正常使用：
- 顶栏保留：`智能预标注`（主按钮 plain） + `AI 助手 ▾`（下拉菜单：`AI 讲评`、`反事实分析`、`预标注评测`） + 原有 撤销/重做/保存/提交。
- 所有弹窗沿用现有 `suggest-*` 弹窗尺寸与配色（`min(880px, 94vw)`、列表内部滚动、底部弹性布局、移动端自动换行）。
- 引用 `P#` 徽标统一为可点击样式：点击后关闭弹窗并 `focusProposition` 高亮原文。
- 只读提交状态下：`智能预标注`隐藏（已有），`AI 讲评 / 反事实分析 / 预标注评测` 仍可打开查看。

---

## 5. 测试文书与预标注规则微调（演示资产）

### 5.1 新增文件
`docs/测试文书-合同货款与违约金.txt`（纯裁判理由正文，可直接上传）：

> 本院认为，本案争议焦点为被告是否应当支付货款及违约金。本案中，原告已依约交付货物并完成验收。因此，根据合同约定，被告应于验收合格后十日内支付全部价款。因此，付款条件已经成就。因此，被告应按照合同约定支付全部价款。被告未按约支付价款。因此，被告应承担继续履行并支付违约金的民事责任。依照《中华人民共和国民法典》第五百七十七条规定，违约方应当承担赔偿损失等违约责任。综上所述，原告请求被告支付价款及违约金的主张，本院予以支持。判决如下：被告于本判决生效之日起十日内支付原告货款及违约金。

预期预标注效果：约 11 条候选（Non-O/IS/SF/SM-C/GM-L/SM/SS/JD 等）+ 4 条“因此”支持关系建议（形成 4 节点推理链）。

### 5.2 规则微调（`backend/app/services/preannotate.py`）
1. 新增引导句合并：`根据合同约定，`、`根据交易习惯，`、`依照……规定，` 与后续句子合并为完整候选；
2. 调整判定优先级：`被告应于/应承担……` 优先判为 `SM`，不被“于/支付”等事实线索误判为 SF；
3. 在 `backend/tests/test_preannotate.py` 增加该文书的候选标签与关系建议断言。

---

## 6. 文件变更预估

### 新增
- `backend/app/services/counterfactual.py`
- `backend/app/services/argument_commentary.py`
- `backend/app/services/llm_provider.py`
- `backend/app/services/suggestion_eval.py`
- `backend/tests/test_counterfactual.py`
- `backend/tests/test_commentary.py`
- `backend/tests/test_suggestion_eval.py`
- `docs/测试文书-合同货款与违约金.txt`
- `docs/方案A-详细设计与实施计划.md`（本文件）

### 修改
- `backend/app/api/secure.py`（3 组新端点；不新增表）
- `backend/app/services/preannotate.py`（规则微调）
- `backend/tests/test_preannotate.py`（测试文书用例）
- `frontend-vue/src/views/LabelWorkView.vue`（AI 助手入口 + 3 个弹窗）
- `frontend-vue/src/views/ExportsView.vue`（评测汇总区块）
- `frontend-vue/src/style.css`（弹窗/下拉/评测表格样式）
- `docs/更新报告-V3.1-地基与智能辅助.md`（完成后更新）

---

## 7. 实施顺序与验收

### 阶段 1：反事实分析（后端 + 接口 + UI）
- [ ] 写失败测试 → 实现 `counterfactual.py` → 接口 → 测试全绿
- [ ] 工作台弹窗 + 模拟移除交互 + 原文定位
- 验收：J 组合与独立支持对比演示正确；无数据变更

### 阶段 2：AI 论证讲评（模板 + 可选 LLM）
- [ ] 模板讲评服务 + 接口 + 测试
- [ ] `llm_provider.py` 环境变量配置 + 超时与回退 + 测试（未配置回退）
- [ ] 前端讲评弹窗、refs 定位、复制、LLM 开关（仅可用时显示）
- 验收：断网/无 Key 正常出模板；LLM 失败不阻断且回退提示明确

### 阶段 3：预标注评测看板
- [ ] 评测服务 + 单任务接口 + 汇总接口 + 测试
- [ ] 工作台评测弹窗 + 导出中心汇总区块
- 验收：采纳/改标/忽略/人工新增/关系命中统计准确

### 阶段 4：测试文书与规则微调 + 总验证
- [ ] 新增测试 txt + 预标注引导句/SM 优先级微调 + 测试
- [ ] 后端相关测试全过、前端 node 测试全过、`npm run build` 通过
- [ ] 临时库 E2E：建议 → 采纳 → 保存 → 反事实 → 讲评 → 评测 → 提交/裁定/导出
- [ ] 网页演示（演示库先备份，测完可恢复）
- [ ] 清理构建产物 `.js`；不提交 GitHub

### 预计工作量
- 约 1 个开发日（阶段 1–4 合计），不新增 Python/前端依赖（`httpx` 已有）。

---

## 8. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| 反事实语义有多种解释 | 结果争议 | 文档明确 holds 规则（J 全成立 / I 任一 / M/S/A 两端存活），界面加免责声明 |
| LLM 不可用/超时/输出乱 | 演示卡住 | 默认离线模板；可配置超时；任何异常回退模板并标记原因 |
| LLM 数据隐私 | 裁判文书外传 | 默认关闭；仅用户主动勾选且配置后才发送必要 payload 文本 |
| 顶栏按钮过多 | 影响正常标注 | 收拢到 `AI 助手 ▾` 下拉，保持响应式换行 |
| 评测指标口径争议 | 数据不可信 | 明确按 span+text+label 对齐，改标 vs 忽略分开统计，页面标注口径说明 |
| 网页演示污染演示库 | 演示数据变乱 | 操作前备份 `legal_reasoning.db`，演示后可恢复；测试默认用临时库 |

---

## 9. 不在本次范围
- 多智能体模拟标注、模型微调、向量数据库 RAG、PDF OCR、数据库表结构变更；
- 旧 React 原型与旧测试套件迁移。
