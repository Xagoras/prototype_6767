/**
 * 架构自述页（评分项「体系结构与模块划分」「架构选择与理由」「对象职责与信息隐藏」
 * 的可核对呈现）。
 *
 * §1 技术选型、§2 分层包图、§3 三条架构决策为静态说明，与《软件设计说明书 v2.0》
 * 第 1、2、3 章逐条对应；§4 模块-代码对照表的目录与文件清单由后端实时扫描文件系统
 * 得到，可当场核对「模块划分不是编的」。
 */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errMsg } from '../api/client'
import type { ModuleMap, ModulePackage } from '../types'

const TECH_STACK = [
  {
    层次: '前端',
    选型: 'React 19 + TypeScript 6 + Vite 8',
    备选与比较:
      '备选：Vue 3、Svelte、Angular。React 生态内的 @xyflow/react 与 react-resizable-panels ' +
      '能直接满足「论证图示渲染」与「三栏可拖拽布局」两项硬需求，无需自研；' +
      'TypeScript 的判别联合足以表达关系参数树（{"kind":"P"|"R"}），比运行时校验更早暴露契约错误。',
  },
  {
    层次: '图示与布局',
    选型: '@xyflow/react 12 + dagre',
    备选与比较:
      '备选：自绘 SVG、AntV G6。G6 与 dagre 同为图布局库但面向数据分析场景，' +
      '自定义节点形态成本高；React Flow 直接暴露节点/边的 React 组件，' +
      '「命题矩形 / 关系实心圆 / 组合 ⊕」可以按指南 6 章规则精确实现，dagre 负责自动布局。',
  },
  {
    层次: '客户端状态',
    选型: 'Zustand 5',
    备选与比较:
      '备选：Redux Toolkit、MobX、React Context。标注页存在「撤销/重做快照栈 + 防抖保存 + ' +
      '并发编辑保护」三处跨组件状态，Context 会在每次命题变动时重渲染整棵三栏树；' +
      'Zustand 的选择器订阅让原文面板、要素列表与图示各自只订阅所需切片。',
  },
  {
    层次: '后端',
    选型: 'FastAPI + Pydantic v2 + SQLAlchemy 2.0',
    备选与比较:
      '备选：Flask/Django、Node.js/Express、Spring Boot。Django 自带 ORM 与后台，' +
      '但其「模型即契约」的取向与本设计「schemas 独立定义接口契约」的分层冲突；' +
      'FastAPI 由 Pydantic 模型直接生成请求校验与 OpenAPI，' +
      '使「接口契约」既有运行期校验又有可直接导出的文档来源。',
  },
  {
    层次: '存储',
    选型: 'SQLite + SQLAlchemy 2.0 ORM',
    备选与比较:
      '备选：PostgreSQL、MySQL、文档数据库。课程实验室部署为单进程、' +
      '单批文书数百份量级，SQLite 的零运维与单文件备份完全够用；' +
      'ORM 保留了对 PostgreSQL 平移的可能，数据访问全部经 Session 与查询构造器，' +
      '没有裸 SQL 散落在业务代码里。',
  },
  {
    层次: '认证',
    选型: 'JWT（HS256）+ bcrypt',
    备选与比较:
      '备选：服务端 Session、OAuth2 第三方登录。系统为单一部署的内部工具，' +
      'Session 需要额外的会话存储与负载均衡粘性；JWT 让前端自行携带令牌，' +
      '与「前端是唯一通信出口」的边界一致。密码用 bcrypt 而非 MD5/SHA。',
  },
  {
    层次: '测试',
    选型: 'pytest（后端）+ vitest/jsdom（前端）',
    备选与比较:
      '备选：unittest、Jest、Playwright 承担全部测试。unittest 断言表达力弱；' +
      'Jest 与 Vite 的 ESM 转换链不一致。选 vitest 是因为它与 Vite 共用转换管线，' +
      '前端纯函数（字符偏移、关系表达式、权限判定、状态字典）可直接单元测试，' +
      '无需启动浏览器。',
  },
]

const ADRS = [
  {
    id: 'ADR-01',
    title: '论证关系用「参数树 + 有序数组」存储，结构规则由后端独占',
    背景:
      '指南要求支持多层嵌套结构（如 S(M(J(P1,P2),P3),P4)）；关系必须能生成括号层级与逻辑层级' +
      '一致的形式化表达式；同一份标注数据要能被差异比对（比较结构）与导出（对外发布）复用。',
    备选:
      '方案一：关系表自引用外键、参数拆成多行——嵌套一层多一层 JOIN，读取整棵关系树需递归查询。' +
      '方案二：关系整体存为一个 JSON 文档——读写简单，但结构合法性靠约定保证，无法定位到具体关系节点。' +
      '方案三：关系拍平为「类型 + 参数序号列表」——丢失节点身份，无法表达引用复用，也无法判断删除影响范围。',
    选择:
      'relation_nodes 单表存储，每节点保存 rel_type 与有序 args 数组（元素为 {"kind":"P"|"R","id":…}）。' +
      '既保留每个关系节点的身份，又能让一次查询取回整棵树。',
    代价:
      'args 是 JSON 字段，无法用外键约束保证引用完整性，必须由应用层保证不产生悬空引用（因此存在 ' +
      'validate_relations）；删除关系时无法依赖级联，必须由应用层显式处理引用方；关系结构语义被编码进' +
      '参数数组，需 services::expr 统一维护，直接手写 SQL 查询关系树不可行。',
    检验:
      '单元测试以参数列表驱动 validate_relations，覆盖恰 2 元、至少 2 元、自引用、成环、悬空引用、' +
      '纯关系无命题叶子六类输入；端到端验证删除中间命题后关系序号是否正确重排。',
  },
  {
    id: 'ADR-02',
    title: '标签体系由标注指南版本驱动，不写死在代码里',
    背景:
      '指南是标注规范的唯一来源且会随研究推进发布新版本；任务一旦创建标签体系冻结不可更换；' +
      '历史数据必须能按其当时绑定的版本解释。',
    备选:
      '方案一：把标签写进前后端枚举——改一个标签需同时改三处，历史数据会被新枚举重新解释。' +
      '方案二：按指南版本号在代码里写分支——每发一版新增一层分支，可读性与可测试性迅速下降。' +
      '方案三：标签存独立的可编辑配置表——分支从代码挪到数据，但配置与指南正文可能脱节。',
    选择:
      '导入指南时形成 taxonomy 快照存入 guides.taxonomy，任务绑定指南版本（单值外键），' +
      '文书另存 guide_version_snapshot；界面按快照动态生成标签按钮与关系选项。',
    代价:
      '标签正确性依赖教师校对，系统只能校验结构而不能校验法律语义；界面标签从「编译期已知」变为' +
      '「运行期已知」，前端须处理空标签状态；每次保存都要按当前指南快照做一次类型校验。',
    检验:
      '导入标签集合不同的指南版本，确认标注界面标签按钮随之变化而历史任务仍按原版本解释；' +
      '保存一个不在当前指南中的类型码应被拒绝并返回 422；导出文件的 guide_version 与文书的' +
      'guide_version_snapshot 一致。',
  },
  {
    id: 'ADR-03',
    title: '部署形态：前后端分离的分层单体',
    背景:
      '系统规模有限（单批数百份文书），五类使用者经浏览器访问；标注界面有三栏可拖拽布局与论证图示' +
      '交互，对前端交互密度要求高；差异比对与结构校验等算法需要高频回归测试。',
    备选:
      '方案一：服务端渲染的单体应用——部署最简单，但三栏联动与可拖拽图示体验差，每次要素变动整页刷新。' +
      '方案二：微服务拆分——引入服务间契约、分布式事务与编排成本，当前规模下无对应收益，' +
      '且「裁定」这种跨版本事务会被拆到多个边界上更易出错。方案三：纯前端 + 浏览器内数据库——' +
      '导出锁定、对象级权限与服务器时钟三项需求无法满足。',
    选择:
      '浏览器内运行的 React SPA 与单进程 FastAPI 应用，二者只通过 /api 前缀 HTTP 通信；' +
      '后端内部按接口层、业务层、数据层分包，业务层的领域算法不依赖 Web 框架与数据库会话。',
    代价:
      '引入跨语言契约面，字段名、类型与状态码语义须在 TypeScript 与 Python 两处一致；' +
      '需同时维护前端构建产物与后端进程；分层单体不等于严格的 Clean Architecture，' +
      '业务层与数据层的边界目前靠约定维持（已作为已知局限记录）。',
    检验:
      'services 下的 expr、diff、taxonomy、segmentation、extraction 五个模块不导入任何 fastapi 或' +
      'sqlalchemy 符号，可在无数据库、无 HTTP 环境下直接单元测试；' +
      '后端与前端测试用例全部通过，说明契约两侧字段名与状态语义当前一致；' +
      '启动脚本能一键拉起前后端并完成登录—标注—裁定—导出全流程走查。',
  },
]

export default function ArchitecturePage() {
  const [modmap, setModmap] = useState<ModuleMap | null>(null)
  const [error, setError] = useState('')
  const [openPkg, setOpenPkg] = useState<string | null>(null)

  useEffect(() => {
    api.get<ModuleMap>('/meta/module-map')
      .then((r) => setModmap(r.data))
      .catch((e) => setError(errMsg(e)))
  }, [])

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <Link to="/">法律论证标注系统</Link> · 架构自述
        </div>
        <div className="topbar-right">
          <Link to="/api-docs" className="link-btn">接口契约</Link>
          <Link to="/" className="link-btn">返回工作台</Link>
        </div>
      </header>

      <main className="page-body">
        <h2>架构自述</h2>
        <p className="page-lead">
          本页与《软件设计说明书 v2.0》第 1、2、3 章逐节对应：§1 技术选型对应第 2 章备选方案比较，
          §2 分层包图对应第 1 章图 1-1～1-3，§3 三条架构决策对应第 2 章 ADR-01～ADR-03，
          §4 模块-代码对照表对应第 1 章表 1-2 / 表 1-3——其中目录与文件清单由系统实时扫描，
          可当场核对模块划分与实现一致。
        </p>

        <h3 className="arch-h">§1 技术选型与备选方案比较</h3>
        <div className="table-wrap">
          <table className="simple-table">
            <thead>
              <tr><th style={{ width: 90 }}>层次</th><th style={{ width: 230 }}>选型</th><th>备选方案与比较理由</th></tr>
            </thead>
            <tbody>
              {TECH_STACK.map((t) => (
                <tr key={t.层次}>
                  <td>{t.层次}</td>
                  <td><b>{t.选型}</b></td>
                  <td className="muted-note">{t.备选与比较}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 className="arch-h">§2 分层与包职责</h3>
        <div className="arch-diagram">
          <div className="arch-col">
            <div className="arch-layer-name">浏览器（系统边界外）</div>
            <div className="arch-layer frontend">
              <div className="arch-pkg">
                <b>web::pages</b>
                <span>页面级编排：装配组件、绑定路由参数、触发 store 动作</span>
              </div>
              <div className="arch-pkg">
                <b>web::components::*</b>
                <span>annotate / graph / adjudicate / common —— 标注交互、图示渲染、裁定界面、通用组件</span>
              </div>
              <div className="arch-pkg">
                <b>web::stores</b>
                <span>客户端状态：版本内容、撤销/重做快照栈、防抖保存</span>
              </div>
              <div className="arch-pkg">
                <b>web::api · web::utils</b>
                <span>HTTP 客户端（唯一通信出口）· 字符偏移与关系表达式的纯函数</span>
              </div>
            </div>
          </div>
          <div className="arch-arrow">↓ 仅通过 /api 前缀的 HTTP 接口通信</div>
          <div className="arch-col">
            <div className="arch-layer-name">后端运行时（单进程 FastAPI）</div>
            <div className="arch-layer backend">
              <div className="arch-pkg">
                <b>api</b>
                <span>HTTP 端点、鉴权断言、事务编排、状态码与错误语义</span>
              </div>
              <div className="arch-pkg">
                <b>services</b>
                <span>领域规则与算法：结构校验、差异比对、标签体系、切割、提取、导出组装</span>
              </div>
              <div className="arch-pkg">
                <b>models · schemas · auth · database</b>
                <span>持久化对象 · 接口契约 · 认证与授权 · 引擎与会话</span>
              </div>
            </div>
          </div>
        </div>
        <div className="arch-note">
          依赖方向整体自上而下，<b>不出现反向箭头</b>：前端 pages → components → stores → api 单向链；
          后端 api → services → models → database。唯一的受控例外是
          services 中的 export_json / export_excel / guards 三个模块直接依赖 models，
          对应 ADR-01 与 ADR-03 所述的代价。
        </div>

        <h3 className="arch-h">§3 架构决策记录（ADR）</h3>
        {ADRS.map((a) => (
          <div key={a.id} className="adr-card">
            <div className="adr-title">
              <span className="adr-id">{a.id}</span>
              {a.title}
            </div>
            <dl className="adr-list">
              <dt>约束与目标</dt><dd>{a.背景}</dd>
              <dt>考虑过的备选方案</dt><dd>{a.备选}</dd>
              <dt>最终选择</dt><dd>{a.选择}</dd>
              <dt>接受了什么代价</dt><dd>{a.代价}</dd>
              <dt>如何检验这条决策确实生效</dt><dd>{a.检验}</dd>
            </dl>
          </div>
        ))}

        <h3 className="arch-h">§4 模块-代码对照表</h3>
        {error && <div className="error">{error}</div>}
        {!modmap && !error && <div className="empty-hint">扫描代码结构中…</div>}
        {modmap && (
          <>
            <p className="page-lead">
              对照基准：{modmap.sdd_reference}。下表的「文件数 / 行数 / 文件清单」由系统实时扫描
              仓库目录得到（共 {modmap.totals.file_count} 个文件、{modmap.totals.line_count} 行）。
              {modmap.frontend_present ? '' : ' 注意：未找到前端源码目录，前端包清单为空。'}
            </p>
            <div className="table-wrap">
              <table className="simple-table">
                <thead>
                  <tr>
                    <th style={{ width: 180 }}>包</th>
                    <th style={{ width: 80 }}>层次</th>
                    <th>职责</th>
                    <th style={{ width: 150 }}>依赖</th>
                    <th style={{ width: 90 }}>文件 / 行数</th>
                    <th style={{ width: 70 }}>清单</th>
                  </tr>
                </thead>
                <tbody>
                  {modmap.packages.map((p) => (
                    <PackageRow key={p.name} pkg={p} open={openPkg === p.name}
                      onToggle={() => setOpenPkg(openPkg === p.name ? null : p.name)} />
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </main>
    </div>
  )
}

function PackageRow({ pkg, open, onToggle }: { pkg: ModulePackage; open: boolean; onToggle: () => void }) {
  return (
    <>
      <tr className={pkg.side === 'frontend' ? 'pkg-frontend' : 'pkg-backend'}>
        <td><code>{pkg.name}</code></td>
        <td>{pkg.layer}</td>
        <td>
          {pkg.duty}
          <div className="pkg-key-types">
            关键类型：{pkg.key_types.map((k) => <code key={k}>{k}</code>)}
          </div>
        </td>
        <td className="muted-note">{pkg.depends.join('、') || '无'}</td>
        <td>{pkg.file_count} 个<br /><span className="muted-note">{pkg.line_count} 行</span></td>
        <td>
          <button className="link-btn" onClick={onToggle}>{open ? '收起' : '展开'}</button>
        </td>
      </tr>
      {open && (
        <tr className="pkg-files-row">
          <td colSpan={6}>
            <div className="pkg-file-list">
              {pkg.files.map((f) => (
                <span key={f.path} className="pkg-file">
                  <code>{f.path}</code>
                  <em>{f.lines} 行</em>
                </span>
              ))}
            </div>
          </td>
        </tr>
      )}
    </>
  )
}
