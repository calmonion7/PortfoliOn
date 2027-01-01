import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import FinancialsChart from '../components/reports/FinancialsChart.jsx'

// jsdom 에서는 recharts 가 눈금을 그리지 않는다. 금액 축(width="auto")이 받은 포매터를 잡아 값을 넣어 본다
const axes = vi.hoisted(() => [])
vi.mock('recharts', () => {
  const Pass = ({ children }) => <>{children}</>
  const None = () => null
  return {
    ResponsiveContainer: Pass, LineChart: Pass, ComposedChart: Pass,
    Line: None, Bar: None, XAxis: None, CartesianGrid: None, Tooltip: None, ReferenceLine: None, LabelList: None,
    YAxis: (props) => { if (props.width === 'auto') axes.push(props); return null },
  }
})

const rows = [{ period: '2025', revenue: 1.4e12, operating_income: 1e11, net_income: 9e10, fcf: 3e8 }]

/** 연간 실적 축·연간 FCF 축·분기 실적 축의 포매터 */
function moneyAxes(market) {
  axes.length = 0
  render(<FinancialsChart financials={rows} financialsAnnual={rows} market={market} />)
  const annual = [...axes]
  expect(annual.map((a) => a.yAxisId)).toEqual([undefined, 'left'])
  axes.length = 0
  fireEvent.click(screen.getByRole('button', { name: /분기$/ }))
  expect(axes.map((a) => a.yAxisId)).toEqual([undefined])
  return [...annual, ...axes].map((a) => a.tickFormatter)
}

describe('실적 그래프 금액 눈금', () => {
  beforeEach(() => { axes.length = 0 })

  it('국내: 조·억 눈금을 둘째 자리까지 적고 끝의 0 은 뺀다', () => {
    const cases = [
      [1e12, '1조'], [1.05e12, '1.05조'], [1.4e12, '1.4조'], [-1.5e12, '-1.5조'],
      [3500e8, '3500억'], [1.5e8, '1.5억'], [2.25e8, '2.25억'], [3e8, '3억'], [-1.5e8, '-1.5억'],
      [7.5e7, '75,000,000'], [0, '0'],
    ]
    for (const fmt of moneyAxes('KR')) {
      expect(cases.map(([v]) => fmt(v))).toEqual(cases.map(([, s]) => s))
    }
  })

  it('미국: B 눈금은 첫째 자리까지다', () => {
    for (const fmt of moneyAxes('US')) {
      expect([fmt(1.5e9), fmt(260e9)]).toEqual(['1.5B', '260.0B'])
    }
  })
})
