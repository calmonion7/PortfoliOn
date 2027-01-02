/**
 * 차트의 선은 폭이 바뀌어도 가운데가 끊기지 않는다(시장 카드, 리포트 상세, 기술 리포트).
 *
 * recharts는 그리는 움직임을 위해 stroke-dasharray를 「보일 길이, 선 전체 길이」로 준다. 옛 폭의 길이가 남으면
 * 새 선이 더 길 때 가운데가 빈다. 진짜 recharts를 쓰고, jsdom에 없는 두 가지(차트의 폭, 선의 길이)만 흉내 낸다.
 */
import { cloneElement, useSyncExternalStore } from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import MarketHub from '../pages/MarketHub'
import { ToastProvider } from '../components/Toast'
import BacklogChart from '../components/reports/BacklogChart'
import ConsensusChart from '../components/reports/ConsensusChart'
import FinancialsChart from '../components/reports/FinancialsChart'
import HistoryTab from '../components/reports/HistoryTab'
import InvestorTrendSection from '../components/reports/InvestorTrendSection'
import KeyResourceChart from '../components/reports/KeyResourceChart'
import ShortSellSection from '../components/reports/ShortSellSection'
import MarketGrowthChart from '../components/tech/MarketGrowthChart'

const listeners = vi.hoisted(() => new Set())
const getMock = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: vi.fn() } }))
vi.mock('recharts', async (importOriginal) => {
  const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn) }
  return {
    ...await importOriginal(),
    ResponsiveContainer: ({ height, children }) =>
      cloneElement(children, { width: useSyncExternalStore(subscribe, () => window.innerWidth), height }),
  }
})

globalThis.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }
// jsdom 은 창을 만든 때부터 센 시각을 넘겨 performance.now() 와 어긋난다. recharts 는 둘을 견주므로 움직임이 한참 늦게 시작한다
globalThis.requestAnimationFrame = (fn) => setTimeout(() => fn(performance.now()), 16)
globalThis.cancelAnimationFrame = clearTimeout

// 36개월치. 값은 거의 평평해 선의 길이가 가로 범위와 비슷하다
const DATES = Array.from({ length: 36 }, (_, i) => new Date(Date.UTC(2024, i, 1)).toISOString().slice(0, 10))
const rows = (...keys) => DATES.map((date, i) => ({ date, ...Object.fromEntries(keys.map((k, n) => [k, 10 * (n + 1) + i * 0.1])) }))
const history = rows('value')
const price = { current: 10, change_pct: 0.4, unit: 'USD', history }
const quarters = Array.from({ length: 8 }, (_, i) => ({ q: `${2024 + Math.floor(i / 4)}Q${i % 4 + 1}`, estimated: i > 5, m7: 100 + i, top2: 100 + i, rest: 300 + i }))
const REPLIES = {
  indices: { indices: { gspc: price, sox: price } },
  semiconductor: { categories: [{ key: 'dram', label: 'DRAM', items: [{ id: 'dram:475', name: 'DDR5', avg: 3, change_pct: 1, history }] }] },
  'kospi-futures': { current: { price: 900, change_pct: 0.4, basis: 1.2 }, history: rows('close') },
  treasury: { rates: {}, history: { '3m': history, '10y': history } },
  fx: { rates: {}, history: { usdkrw: history } },
  vix: { current: 18, history },
  'fear-greed': { score: 52, rating: 'neutral', history },
  commodities: { prices: {}, history: { gold: history, oil: history, copper: history } },
  'econ-indicators': { cpi: history, unemployment: history },
  'macro-signals': { yield_curve: history, hy_spread: history, m2: history, fed_funds: history },
  'trimmed-inflation': Object.fromEntries(['core_pce', 'headline_pce', 'dallas_trimmed', 'cleveland_trimmed'].map(k => [k, { history }])),
  'labor-surveys': { household: { history }, establishment: { history } },
  'business-formation': { information: { ma3: history }, professional: { ma3: history } },
  'kospi-signal': { current: { date: DATES.at(-1), signal: 'neutral' }, history: rows('composite_pct', 'actual_close_pct') },
  'm7-earnings': { unit: '십억달러', quarters },
  'kr-top2-earnings': { quarters },
  'kr-exports': { months: DATES.map((d, i) => ({ month: d.slice(0, 7).replace('-', ''), semiconductor: 100 + i, non_semiconductor: 400 + i })) },
  leverage: { history: rows('total_credit', 'liquidation_ratio') },
  lending: { history: rows('foreign_borrow', 'domestic_borrow', 'foreign_lend', 'domestic_lend') },
}

// 컨센서스는 오늘부터 거꾸로 기간을 자른다. 목표가는 60~90일 전에만 비어, 3M 의 선은 가운데서 시작하고 ALL 의 선은 처음부터다
const daysAgo = (n) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10)
const consensus = Array.from({ length: 30 }, (_, i) => i * 10).map((ago, i) => ({
  date: daysAgo(ago), target_mean: ago >= 60 && ago <= 90 ? null : 100 + i, buy: 20 + i, hold: 10, sell: i % 3,
}))
const REPORT_REPLIES = {
  ZZCHECK: consensus,
  history: rows('target_high', 'target_mean', 'target_low', 'price', 'rsi_daily', 'rsi_weekly', 'rsi_monthly'),
  moves: { threshold_pct: 5, moves: [], closes: [] },
  'investor-trend': { items: DATES.map((d, i) => ({ base_date: d, foreign_net: 5, organ_net: -3, individual_net: -2, foreign_hold_ratio: 50 + i * 0.1 })) },
  'short-sell': { items: DATES.map((d, i) => ({ base_date: d, short_volume: 100 + i, short_ratio: 3 + i * 0.1, short_value: 1e8, short_balance: 1000 })) },
}
const PERIODS = ['2026', '2025', '2024', '2023', '2022']
const financials = PERIODS.map((period, i) => ({
  period, revenue: 5e12 - i * 1e11, operating_income: 5e11 - i * 1e10, net_income: 4e11, eps: 5000 - i * 100, bps: 40000, per: 12 + i, pbr: 1.2,
  operating_margin: 10, net_margin: 8, roe: 9 + i, debt_ratio: 50, quick_ratio: 120, fcf: 3e11, interest_coverage: 8 + i,
}))
const metric = (label, unit) => ({ label, unit, series: PERIODS.map((period, i) => ({ period, value: 100 + i })) })
const size = (value) => ({ value, currency: 'USD', unit: 'bn' })
const growth = {
  history: [2022, 2023, 2024].map((year, i) => ({ year, size: size(10 + i) })),
  forecast: [2025, 2026, 2027].map((year, i) => ({ year, size: size(13 + i) })),
}

// press: 그 차트를 보려면 누르는 단추, dashes: 점선으로 그리는 선(그리는 차례)
const CONSENSUS = <ToastProvider><ConsensusChart ticker="ZZCHECK" market="KR" /></ToastProvider>
const HISTORY = <HistoryTab ticker="ZZCHECK" market="KR" />
const FINANCIALS = <FinancialsChart financials={financials} financialsAnnual={financials} market="KR" />
const MIXED = <KeyResourceChart metrics={[metric('직원수', '명'), metric('1인당 매출', '천USD'), metric('연구 인력', '명')]} />
const REPORT_CHARTS = [
  { name: '수주잔고(부문 없음)', lines: 1, chart: <BacklogChart data={DATES.map((quarter, i) => ({ quarter, amount: 100 + i }))} /> },
  { name: '수주잔고(부문 있음)', lines: 1, chart: <BacklogChart data={DATES.map((quarter, i) => ({ quarter, segments: [{ sector: '방산', amount: 100 + i }, { sector: '해양', amount: 50 }] }))} /> },
  { name: '컨센서스 목표가', lines: 1, chart: CONSENSUS, press: '목표가' },
  { name: '컨센서스 의견', lines: 3, chart: CONSENSUS, press: '의견' },
  { name: '컨센서스 비교', lines: 2, chart: CONSENSUS, press: '비교' },
  { name: '실적 연간', lines: 13, chart: FINANCIALS, press: '📈 연간', dashes: ['4 2', '5 3'] },
  { name: '실적 분기', lines: 12, chart: FINANCIALS, press: '📊 분기', dashes: ['4 2'] },
  { name: '히스토리 목표가', lines: 4, chart: HISTORY, press: '목표가', dashes: ['4 2'] },
  { name: '히스토리 RSI', lines: 3, chart: HISTORY, press: 'RSI' },
  { name: '수급 추이', lines: 4, chart: <InvestorTrendSection ticker="ZZCHECK" />, dashes: ['4 2'] },
  { name: '공매도 추이', lines: 1, chart: <ShortSellSection ticker="ZZCHECK" /> },
  { name: '핵심자원(단위 1개)', lines: 2, chart: <KeyResourceChart metrics={[metric('직원수', '명'), metric('연구 인력', '명')]} /> },
  { name: '핵심자원(단위 2개)', lines: 1, chart: MIXED },
  { name: '기술 시장 성장', lines: 2, chart: <MarketGrowthChart market={growth} />, dashes: ['5 3'] },
]

const wait = (ms) => act(() => new Promise(r => setTimeout(r, ms)))
const fire = () => listeners.forEach(fn => fn({}))
const resize = (width) => act(async () => { window.innerWidth = width; fire() })
const curves = () => [...document.querySelectorAll('.recharts-line-curve')]
const dashOf = (path) => path.getAttribute('stroke-dasharray')

/** 선을 다 보이기 전에 긴 공백이 끝나 선이 다시 나오는 것. px 가 없으면 우리가 준 점선 모양 그대로다 */
const broken = () => curves()
  .filter(p => dashOf(p)?.includes('px') && parseFloat(dashOf(p).split(/[,\s]+/).at(-1)) < p.getTotalLength() - 1)
  .map(p => `${p.getTotalLength()}: ${dashOf(p).slice(-40)}`)

const lengths = () => curves().map(p => p.getTotalLength())
/** 그리는 움직임이 끝났다: 마지막 공백 앞까지가 선 전체 길이다 */
const drawn = (p) => dashOf(p).split(/[,\s]+/).slice(0, -1).reduce((sum, n) => sum + parseFloat(n), 0) >= p.getTotalLength() - 1

const openChart = async ({ chart, press, lines }) => {
  render(chart)
  await wait(0)
  if (press) fireEvent.click(screen.getByRole('button', { name: press }))
  await waitFor(() => expect(curves()).toHaveLength(lines))
}

const openAll = async (tab, lines) => {
  render(<MemoryRouter initialEntries={[`/market/${tab}`]}><MarketHub tab={tab} /></MemoryRouter>)
  await wait(0)
  for (const button of screen.getAllByRole('button')) if (button.textContent.endsWith('∨')) fireEvent.click(button)
  await waitFor(() => expect(curves()).toHaveLength(lines))
}

let reduced
const originalWidth = window.innerWidth

beforeEach(() => {
  getMock.mockReset()
  getMock.mockImplementation((url) => Promise.resolve({ data: { ...REPLIES, ...REPORT_REPLIES }[url.split('/').pop()] }))
  listeners.clear()
  window.innerWidth = 390
  window.matchMedia = (query) => ({
    get matches() { return query.includes('prefers-reduced-motion') ? reduced : window.innerWidth <= 768 },
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
  })
  SVGElement.prototype.getTotalLength = function () {
    const xs = [...(this.getAttribute('d') ?? '').matchAll(/(-?[\d.]+),-?[\d.]+/g)].map(m => +m[1])
    return Math.max(...xs) - Math.min(...xs)
  }
})

afterEach(() => {
  window.innerWidth = originalWidth
  delete window.matchMedia
  delete SVGElement.prototype.getTotalLength
})

// 차트를 진짜로 그리므로 기본 5초로는 모자랄 수 있다
describe('시장 카드의 선 — 폭이 바뀌어도 이어진다', { timeout: 60_000 }, () => {
  for (const [tab, lines] of [['indicators', 38], ['flow', 5]]) {
    it(`${tab}: 「동작 줄이기」를 켠 기기`, async () => {
      reduced = true
      await openAll(tab, lines)
      const before = curves()[0].getTotalLength()
      for (const width of [844, 390, 844]) {
        await resize(width)
        expect(curves()).toHaveLength(lines)
        expect(broken()).toEqual([])
      }
      expect(curves()[0].getTotalLength()).toBeGreaterThan(before + 400)
    })

    it(`${tab}: 보통 기기에서 선이 움직이는 도중`, async () => {
      reduced = false
      await openAll(tab, lines)
      // 처음 펼칠 때의 움직임이 끝나기를 기다린다: 보일 길이 = 선 전체 길이
      await waitFor(() => { const [shown, total] = dashOf(curves()[0]).split(' '); expect(shown).toBe(total) }, { timeout: 20_000 })
      const before = curves().map(p => p.getTotalLength())
      await resize(844)
      // 선이 길어지기 시작한 뒤에 잰다. 바로 재면 아직 옛 선이라 끊긴 것을 못 본다
      await waitFor(() => expect(curves().every((p, i) => p.getTotalLength() > before[i] + 1)).toBe(true), { timeout: 20_000 })
      expect(curves()).toHaveLength(lines)
      expect(broken()).toEqual([])
    })
  }

  it('보는 도중 「동작 줄이기」를 켜도 이어지고, 점선이던 선은 점선이다', async () => {
    reduced = false
    await openAll('flow', 5)
    await act(async () => { reduced = true; fire() })
    await resize(844)
    expect(broken()).toEqual([])
    expect(curves().map(dashOf).filter(Boolean)).toEqual(['4 2', '4 2'])
  })
})

describe('리포트 차트의 선 — 폭이 바뀌어도 이어진다', { timeout: 60_000 }, () => {
  for (const { name, dashes = [], ...target } of REPORT_CHARTS) {
    it(`${name}: 「동작 줄이기」를 켠 기기, 점선은 점선이다`, async () => {
      reduced = true
      await openChart(target)
      const before = lengths()
      for (const width of [844, 390, 844]) {
        await resize(width)
        expect(curves()).toHaveLength(target.lines)
        expect(broken()).toEqual([])
      }
      expect(lengths().filter((length, i) => length < before[i] * 1.5)).toEqual([])
      expect(curves().map(dashOf).filter(Boolean)).toEqual(dashes)
    })

    it(`${name}: 보통 기기에서 선이 움직이는 도중`, async () => {
      reduced = false
      await openChart(target)
      await waitFor(() => expect(curves().every(drawn)).toBe(true), { timeout: 20_000 })
      const before = lengths()
      await resize(844)
      await waitFor(() => expect(lengths().every((length, i) => length > before[i] + 1)).toBe(true), { timeout: 20_000 })
      expect(curves()).toHaveLength(target.lines)
      expect(broken()).toEqual([])
    })
  }

  it('컨센서스: 「동작 줄이기」에서 기간을 늘려 선이 길어져도 이어진다', async () => {
    reduced = true
    await openChart({ chart: CONSENSUS, lines: 1 })
    const [before] = lengths()
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'ALL' })))
    expect(lengths()[0]).toBeGreaterThan(before * 1.2)
    expect(broken()).toEqual([])
  })

  it('핵심자원: 막대·선·막대의 범례 차례가 폭이 바뀌어도 같다', async () => {
    reduced = true
    await openChart({ chart: MIXED, lines: 1 })
    const legend = () => [...document.querySelectorAll('.recharts-legend-item-text')].map(el => el.textContent)
    for (const width of [390, 844, 390]) {
      await resize(width)
      expect(legend()).toEqual(['직원수 (명)', '1인당 매출 (천USD)', '연구 인력 (명)'])
    }
  })
})
