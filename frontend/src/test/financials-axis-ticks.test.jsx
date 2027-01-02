import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import FinancialsChart from '../components/reports/FinancialsChart.jsx'

// jsdom 에서는 recharts 가 눈금을 그리지 않는다. 금액 축(width="auto")이 받은 포매터를 잡아 값을 넣어 본다
const axes = vi.hoisted(() => [])
// 증감률 글자도 마찬가지라 LabelList 가 받은 content 를 잡아 점을 넣어 본다
const labels = vi.hoisted(() => [])
vi.mock('recharts', () => {
  const Pass = ({ children }) => <>{children}</>
  const None = () => null
  return {
    ResponsiveContainer: Pass, LineChart: Pass, ComposedChart: Pass,
    Line: Pass, Bar: None, XAxis: None, CartesianGrid: None, Tooltip: None, ReferenceLine: None,
    LabelList: (props) => { labels.push(props); return null },
    YAxis: (props) => { if (props.width === 'auto') axes.push(props); return null },
    useChartWidth: () => 390,
  }
})
// 선(ChartLine)이 「동작 줄이기」를 읽는데 jsdom 에는 matchMedia 가 없다
window.matchMedia = () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} })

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

describe('실적 그래프 증감률 글자', () => {
  const periods = [2025, 2024, 2023].map((y) => ({ ...rows[0], period: String(y) }))

  /** 매출·영업이익 글자가 점 셋(처음·가운데·마지막)과 빈 값에 그리는 것 */
  function expectLabels() {
    expect(labels.map((l) => l.dataKey)).toEqual(['rev_chg_pct', 'op_chg_pct'])
    for (const { content } of labels) {
      const draw = (index, value = 35.14) => content({ x: 100, y: 50, value, index })
      expect(draw(0)).toBeNull()
      expect(draw(1, null)).toBeNull()
      expect(draw(2, null)).toBeNull()
      expect(draw(1).props).toMatchObject({ x: 100, textAnchor: 'middle' })
      // 마지막 점은 그림 오른쪽 끝(점에서 여백 8 만큼)에 글자 끝을 맞춘다
      expect(draw(2).props).toMatchObject({ x: 108, textAnchor: 'end' })
      expect(draw(2).props.children.join('')).toBe('+35.1%')
    }
  }

  it('마지막 점의 글자만 오른쪽 끝에 맞춘다(연간·분기)', () => {
    labels.length = 0
    render(<FinancialsChart financials={periods} financialsAnnual={periods} market="KR" />)
    expectLabels()
    labels.length = 0
    fireEvent.click(screen.getByRole('button', { name: /분기$/ }))
    expectLabels()
  })
})
