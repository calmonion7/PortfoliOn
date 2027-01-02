/**
 * 화면 폭이 768px 경계를 넘어도 Portfolio 안의 화면은 다시 만들어지지 않는다 — 고른 것, 적던 것, 받은 자료가 남는다.
 *
 * `useIsMobile`은 목으로 바꾸지 않는다. market-hub-width.test.jsx와 같이 가짜 `matchMedia`로 진짜 훅을 태운다.
 * recharts도 진짜를 쓰고, jsdom에 없는 차트의 폭만 흉내 낸다.
 */
import { cloneElement, useSyncExternalStore } from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Portfolio from '../pages/Portfolio'

const listeners = vi.hoisted(() => new Set())
const getMock = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../components/Toast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('../utils/analytics', () => ({ trackEvent: vi.fn() }))
vi.mock('recharts', async (importOriginal) => {
  const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn) }
  return {
    ...await importOriginal(),
    ResponsiveContainer: ({ width, height, children }) => {
      const full = useSyncExternalStore(subscribe, () => window.innerWidth)
      return cloneElement(children, { width: typeof width === 'number' ? width : full, height })
    },
  }
})

globalThis.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }
// jsdom 은 창을 만든 때부터 센 시각을 넘겨 performance.now() 와 어긋난다. recharts 는 둘을 견주므로 움직임이 한참 늦게 시작한다
globalThis.requestAnimationFrame = (fn) => setTimeout(() => fn(performance.now()), 16)
globalThis.cancelAnimationFrame = clearTimeout

const held = (ticker, quantity, target_mean, sector) => ({ ticker, name: `가짜 ${ticker}`, market: 'US', quantity, avg_cost: 90, current_price: 100, target_mean, sector })
const HOLDINGS = [held('ZZA', 10, 130, 'Technology'), held('ZZB', 5, 80, 'Energy')]
const delta = (indicator, step) => [-2, -1, 1, 2].map((n, i) => ({ indicator, date: `2026-12-0${i + 1}`, macro_delta: n * step, portfolio_return: n * 0.5 }))
const sectors = (name) => ({ sectors: [{ name, etf: 'ZZE', return_1w: 1, return_1mo: 2, return_3mo: 3 }], portfolio_sectors: {} })
const REPLIES = {
  '/api/portfolio': () => ({ stocks: HOLDINGS, watchlist: [] }),
  '/api/portfolio/prices': () => ({}),
  '/api/stocks/dashboard': () => ({ holdings: HOLDINGS, totals: null }),
  '/api/market/fx': () => ({ rates: { usdkrw: { current: 1400 } } }),
  '/api/analysis/sector': ({ params }) => sectors(params.market === 'KR' ? '지어낸 업종' : '지어낸 섹터'),
  '/api/analysis/macro-correlation': () => ({
    correlations: [{ ticker: 'TLT', indicator: '미국 10년물', corr_90d: -0.4 }, { ticker: 'UUP', indicator: '달러', corr_90d: 0.3 }],
    scatter: [...delta('TLT', 0.5), ...delta('UUP', 1)],
  }),
  '/api/analytics/correlation': () => ({ tickers: ['ZZA', 'ZZB'], matrix: [[1, 0.5], [0.5, 1]] }),
  '/api/portfolio/rebalance': () => ({
    holdings: HOLDINGS.map(({ ticker, name, market }) => ({ ticker, name, market, current_weight: 50, target_weight: 50, drift_pp: 0, suggested_trade_krw: 0, suggested_shares: 0 })),
  }),
}
// 여기서 보는 자료만 답하고 나머지는 불러오는 중으로 둔다
const reply = (url, config) => url in REPLIES ? Promise.resolve({ data: REPLIES[url](config) }) : new Promise(() => {})
const calls = (url) => getMock.mock.calls.filter(([u]) => u === url).length

const settle = async (fn = () => {}) => {
  await act(async () => {
    fn()
    await new Promise(r => setTimeout(r, 0))
  })
}
const resize = (width) => settle(() => { window.innerWidth = width; listeners.forEach(fn => fn({})) })
const cross = async () => {
  await resize(844)
  await resize(390)
}

const renderPortfolio = async () => {
  const view = render(<MemoryRouter><Portfolio /></MemoryRouter>)
  await settle()
  return view
}
const click = (name) => settle(() => fireEvent.click(screen.getByRole('button', { name })))
const openAnalysis = async (name) => {
  const view = await renderPortfolio()
  await click('분석')
  await click(name)
  return view
}

let reduced
const originalWidth = window.innerWidth

beforeEach(() => {
  getMock.mockReset()
  getMock.mockImplementation(reply)
  listeners.clear()
  window.innerWidth = 390
  reduced = true
  window.matchMedia = (query) => ({
    get matches() { return query.includes('prefers-reduced-motion') ? reduced : window.innerWidth <= 768 },
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
  })
})

afterEach(() => {
  window.innerWidth = originalWidth
  delete window.matchMedia
})

describe('Portfolio — 폭이 바뀌어도 보던 것이 남는다', () => {
  it('리밸런싱에 적은 저장 전 목표 비중이 남고 다시 받지 않는다', async () => {
    await openAnalysis('리밸런싱')
    const field = () => screen.getAllByPlaceholderText('%')[0]
    fireEvent.change(field(), { target: { value: '12.5' } })

    for (const width of [844, 390]) {
      await resize(width)
      expect(field().value).toBe('12.5')
    }
    expect(calls('/api/portfolio/rebalance')).toBe(1)
  })

  it('섹터에서 고른 「국내」가 남고 요청이 늘지 않는다', async () => {
    await openAnalysis('섹터')
    await click(/국내/)
    const before = calls('/api/analysis/sector')

    for (const width of [844, 390]) {
      await resize(width)
      expect(screen.getByRole('button', { name: /국내/ }).className).toBe('is-active')
      expect(screen.getByText('지어낸 업종')).toBeInTheDocument()
    }
    expect(calls('/api/analysis/sector')).toBe(before)
  })

  it('매크로에서 고른 지표가 남고 다시 받지 않는다', async () => {
    await openAnalysis('매크로')
    await settle(() => fireEvent.click(screen.getByText('달러')))

    for (const width of [844, 390]) {
      await resize(width)
      expect(screen.getByText(/^달러 인덱스 vs 포트폴리오 수익률/)).toBeInTheDocument()
    }
    expect(calls('/api/analysis/macro-correlation')).toBe(1)
  })

  it('대시보드 카드는 같은 카드이고 다시 받지 않는다', async () => {
    await renderPortfolio()
    const card = screen.getByText('ZZA')

    for (const width of [844, 390]) {
      await resize(width)
      expect(screen.getByText('ZZA')).toBe(card)
    }
    expect(calls('/api/stocks/dashboard')).toBe(1)
  })

  it('응답이 오기 전에 폭을 바꿔도 늦게 온 답이 보이고 요청은 1번이다', async () => {
    let resolve
    getMock.mockImplementation((url, config) => url === '/api/portfolio/rebalance' ? new Promise(res => { resolve = res }) : reply(url, config))
    await openAnalysis('리밸런싱')
    await cross()
    expect(screen.queryAllByPlaceholderText('%')).toHaveLength(0)
    await settle(() => resolve({ data: REPLIES['/api/portfolio/rebalance']() }))

    expect(screen.getAllByPlaceholderText('%').map(f => f.value)).toEqual(['50', '50'])
    expect(calls('/api/portfolio/rebalance')).toBe(1)
  })

  it('조회가 실패한 뒤 폭을 바꾸면 오류가 남고, 다른 하위 탭에 갔다 오면 다시 받는다', async () => {
    getMock.mockImplementation((url, config) => url === '/api/portfolio/rebalance' ? Promise.reject(new Error('boom')) : reply(url, config))
    await openAnalysis('리밸런싱')
    await cross()
    expect(screen.getByText('오류: boom')).toBeInTheDocument()
    expect(calls('/api/portfolio/rebalance')).toBe(1)

    getMock.mockImplementation(reply)
    await click('섹터')
    await click('리밸런싱')
    expect(screen.getAllByPlaceholderText('%')).toHaveLength(2)
    expect(calls('/api/portfolio/rebalance')).toBe(2)
  })

  it('좁은 폭에는 appbar·hero·seg, 넓은 폭에는 page-head·kpi-row·tabs만 있고 감싸는 클래스는 m-page·page다', async () => {
    const { container } = await renderPortfolio()
    const count = (selector) => container.querySelectorAll(selector).length
    const check = async (bars, content) => {
      for (const [width, mobile] of [[390, true], [768, true], [769, false], [390, true]]) {
        await resize(width)
        expect(['.appbar', '.hero', '.seg'].map(count)).toEqual(mobile ? [1, 1, bars] : [0, 0, 0])
        expect(['.page-head', '.kpi-row', '.tabs'].map(count)).toEqual(mobile ? [0, 0, 0] : [1, 1, bars])
        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
        expect(container.querySelector(content).parentElement.className).toBe(mobile ? 'm-page' : 'page')
      }
    }
    await check(1, '.anim-stagger')
    await click('분석')
    await click('리밸런싱') // 섹터는 안에 .tabs 를 하나 더 갖는다
    await check(2, '.reveal')
  })
})

// 차트를 진짜로 그리므로 기본 5초로는 모자랄 수 있다
describe('Portfolio 산점도 — 폭이 바뀌면 점이 새 폭에 맞는 자리로 간다', { timeout: 60_000 }, () => {
  /** 점마다 그림 안의 자리. 매크로는 recharts의 기호, 상관관계는 CustomDot의 원이다 */
  const points = () => [...document.querySelectorAll('.recharts-scatter-symbol')].map((el) => {
    const circle = el.querySelector('circle')
    const at = circle ? [circle.getAttribute('cx'), circle.getAttribute('cy')] : el.querySelector('path').getAttribute('transform').match(/-?[\d.]+/g)
    return at.map(v => Math.round(+v * 10) / 10)
  })

  for (const [name, count] of [['매크로', 4], ['상관관계', 2]]) {
    for (const motion of ['켠', '끈']) {
      it(`${name}: 「동작 줄이기」를 ${motion} 기기`, async () => {
        reduced = motion === '켠'
        // 견줄 자리: 그 폭에서 처음부터 그린 그림
        window.innerWidth = 844
        const fresh = await openAnalysis(name)
        await waitFor(() => expect(points()).toHaveLength(count))
        const wide = points()
        fresh.unmount()

        window.innerWidth = 390
        await openAnalysis(name)
        await waitFor(() => expect(points()).toHaveLength(count))
        const narrow = points()
        expect(narrow).not.toEqual(wide)
        // recharts 는 점의 요소를 자리마다 새로 만든다. 차트가 남는지는 그림으로 본다
        const chart = document.querySelector('.recharts-wrapper:has(.recharts-scatter)')
        expect(chart).not.toBeNull()

        for (const [width, want] of [[844, wide], [390, narrow]]) {
          await resize(width)
          await waitFor(() => expect(points()).toEqual(want), { timeout: 20_000 })
          expect(document.querySelector('.recharts-wrapper:has(.recharts-scatter)')).toBe(chart)
        }
      })
    }
  }
})
