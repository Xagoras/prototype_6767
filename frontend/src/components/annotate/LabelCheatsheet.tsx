/**
 * 标签速查抽屉（评审报告 4.3 第 9 条）：
 * 标签体系是核心业务知识，原本只存在于指南文件里；这里把当前任务绑定指南的
 * taxonomy 展开成可折叠速查卡——要素定义 + cues 例句 + 关系符号说明。
 *
 * 数据来源：指南 taxonomy（不硬编码），故换指南版本速查内容随之变化。
 */
import type { Taxonomy } from '../../types'

interface Props {
  taxonomy: Taxonomy | null
  open: boolean
  onClose: () => void
}

export default function LabelCheatsheet({ taxonomy, open, onClose }: Props) {
  if (!open) return null
  const props = (taxonomy?.elements ?? []).filter((e) => e.kind === 'prop')
  const nonProps = (taxonomy?.elements ?? []).filter((e) => e.kind === 'non_prop')
  const relations = taxonomy?.relations ?? []

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="cheatsheet-drawer" role="dialog" aria-label="标签速查">
        <div className="drawer-head">
          <b>标签速查</b>
          <span className="muted-note">来自本任务绑定的指南版本</span>
          <button className="link-btn" onClick={onClose}>关闭</button>
        </div>
        <div className="drawer-body">
          <section>
            <h4 className="cheat-title">命题要素</h4>
            {props.map((e) => (
              <div key={e.code} className="cheat-item">
                <div className="cheat-head">
                  <span className="cheat-code">{e.code}</span>
                  <span className="cheat-name">{e.name}</span>
                </div>
                {e.description && <div className="cheat-desc">{e.description}</div>}
                {e.cues && e.cues.length > 0 && (
                  <div className="cheat-cues">
                    例句：{e.cues.map((c) => `「${c}」`).join('、')}
                  </div>
                )}
                {e.subtypes && e.subtypes.length > 0 && (
                  <div className="cheat-subtypes">
                    {e.subtypes.map((s) => (
                      <div key={s.code} className="cheat-subtype">
                        <span className="cheat-code sub">{s.code}</span>
                        <span className="cheat-name">{s.name}</span>
                        {s.description && <div className="cheat-desc">{s.description}</div>}
                        {s.cues && s.cues.length > 0 && (
                          <div className="cheat-cues">
                            例句：{s.cues.map((c) => `「${c}」`).join('、')}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </section>

          {nonProps.length > 0 && (
            <section>
              <h4 className="cheat-title">非命题要素</h4>
              {nonProps.map((e) => (
                <div key={e.code} className="cheat-item">
                  <div className="cheat-head">
                    <span className="cheat-code">{e.code}</span>
                    <span className="cheat-name">{e.name}</span>
                  </div>
                  {e.description && <div className="cheat-desc">{e.description}</div>}
                </div>
              ))}
            </section>
          )}

          <section>
            <h4 className="cheat-title">论证关系</h4>
            {relations.map((r) => (
              <div key={r.code} className="cheat-item">
                <div className="cheat-head">
                  <span className="cheat-code">{r.code}</span>
                  <span className="cheat-name">{r.name}</span>
                  {r.formal && <span className="cheat-formal">{r.formal}</span>}
                  <span className="cheat-dir">{r.ordered ? '有向' : '无向'}</span>
                </div>
                {r.description && <div className="cheat-desc">{r.description}</div>}
              </div>
            ))}
          </section>
        </div>
      </aside>
    </>
  )
}
