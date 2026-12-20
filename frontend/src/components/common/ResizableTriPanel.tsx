/**
 * 三栏可调布局（需求：界面各区域比例可调节）。
 * 基于 react-resizable-panels v4（Group/Separator/Panel），
 * 默认比例左 30% | 中 25% | 右 45%。
 * 窄屏（<1100px）改为纵向堆叠，并给中栏（标签与关系）更大高度，
 * 否则标签列表会被压到只剩两三行。
 */
import { Group, Panel, Separator } from 'react-resizable-panels'
import type { ReactNode } from 'react'
import { useMediaQuery } from '../../utils/useMediaQuery'

interface Props {
  left: ReactNode
  middle: ReactNode
  right: ReactNode
  /** 默认比例（百分比数字），如 30 表示 30% */
  defaultLeft?: number
  defaultMiddle?: number
}

export default function ResizableTriPanel({
  left,
  middle,
  right,
  defaultLeft = 30,
  defaultMiddle = 25,
}: Props) {
  const narrow = useMediaQuery('(max-width: 1100px)')
  const orientation = narrow ? 'vertical' : 'horizontal'
  const leftSize = narrow ? 40 : defaultLeft
  const middleSize = narrow ? 40 : defaultMiddle
  const rightSize = 100 - leftSize - middleSize
  const minSize = narrow ? '20' : '15'

  return (
    <Group orientation={orientation} className={`tri-panel${narrow ? ' vertical' : ''}`}>
      <Panel defaultSize={`${leftSize}`} minSize={minSize} className="tri-pane">
        {left}
      </Panel>
      <Separator className="resize-handle" />
      <Panel defaultSize={`${middleSize}`} minSize={minSize} className="tri-pane">
        {middle}
      </Panel>
      <Separator className="resize-handle" />
      <Panel defaultSize={`${rightSize}`} minSize={minSize} className="tri-pane">
        {right}
      </Panel>
    </Group>
  )
}
