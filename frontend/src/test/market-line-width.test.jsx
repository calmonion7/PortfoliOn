/**
 * 시장 카드의 선은 폭이 바뀌어도 가운데가 끊기지 않는다.
 *
 * recharts는 그리는 움직임을 위해 stroke-dasharray를 「보일 길이, 선 전체 길이」로 준다. 옛 폭의 길이가 남으면
 * 새 선이 더 길 때 가운데가 빈다. 진짜 recharts를 쓰고, jsdom에 없는 두 가지(차트의 폭, 선의 길이)만 흉내 낸다.
 */
import { cloneElement, useSyncExternalStore } from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import MarketHub from '../pages/MarketHub'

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

const wait = (ms) => act(() => new Promise(r => setTimeout(r, ms)))
const fire = () => listeners.forEach(fn => fn({}))
const resize = (width) => act(async () => { window.innerWidth = width; fire() })
const curves = () => [...document.querySelectorAll('.recharts-line-curve')]
const dashOf = (path) => path.getAttribute('stroke-dasharray')

/** 선을 다 보이기 전에 긴 공백이 끝나 선이 다시 나오는 것. px 가 없으면 우리가 준 점선 모양 그대로다 */
const broken = () => curves()
  .filter(p => dashOf(p)?.includes('px') && parseFloat(dashOf(p).split(/[,\s]+/).at(-1)) < p.getTotalLength() - 1)
  .map(p => `${p.getTotalLength()}: ${dashOf(p).slice(-40)}`)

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
  getMock.mockImplementation((url) => Promise.resolve({ data: REPLIES[url.split('/').pop()] }))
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
