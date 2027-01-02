import { Line as RechartsLine, useChartWidth } from 'recharts'
import usePrefersReducedMotion from '../hooks/usePrefersReducedMotion'

// 차트의 선. recharts 의 Line 은 폭이 바뀌면 옛 폭에서 잰 길이로 선을 잘라 가운데가 빈다.
// 그래서 폭이 바뀌면 선만 새로 만들고, 움직임을 줄인 기기에서는 길이로 자르지 않게 끈다('auto' 는 움직임만 끄고 계속 자른다).
export function Line(props) {
  const reduced = usePrefersReducedMotion()
  return <RechartsLine key={useChartWidth()} {...props} isAnimationActive={reduced ? false : 'auto'} />
}
