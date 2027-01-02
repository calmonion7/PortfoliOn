/**
 * 화면 폭이 768px 경계를 넘어도 구루 목록과 상세 안의 화면은 다시 만들어지지 않는다 — 고른 것, 적은 검색어, 받은 자료가 남는다.
 *
 * `useIsMobile`은 목으로 바꾸지 않는다. market-hub-width.test.jsx와 같이 가짜 `matchMedia`로 진짜 훅을 태운다.
 * 도넛의 크기는 jsdom이 재지 못한다. verify-portfolion의 screen-width.mjs가 브라우저에서 본다.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import Guru from '../pages/Guru'
import GuruDetail from '../pages/GuruDetail'

const getMock = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: vi.fn(), delete: vi.fn() } }))
vi.mock('../components/Toast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))

const listeners = new Set()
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

const holding = (rank, ticker) => ({ rank, ticker, name: `가짜 ${ticker}`, weight_pct: 2 })
const manager = (id, name, portfolio_value) => ({ id, name, portfolio_value, num_stocks: 1, top10: [holding(1, `ZZ${id.toUpperCase()}`)] })
const stat = (ticker) => ({ ticker, name: `가짜 ${ticker}`, count: 3, score: 1.5 })
const allocation = (tickers) => ({
  total_value: 1e9, all_total_value: 2e9, manager_count: 10, all_manager_count: 30, ticker_count: tickers.length,
  periods: { 'Q3 2026': 10 }, estimated_count: 0, last_updated: '2026-12-31T09:00:00',
  rows: tickers.map(ticker => ({ ticker, name: `가짜 ${ticker}`, value: 1e8, ratio: 10, holder_count: 2 })),
})
const HOLDINGS = Array.from({ length: 25 }, (_, i) => holding(i + 1, `ZZ${i + 1}`))
const REPLIES = {
  '/api/stocks': [],
  '/api/guru/managers': { last_updated: null, managers: [manager('b', '지어낸 나', 3e9), manager('a', '지어낸 가', 2e9), manager('c', '다른 펀드', 1e9)] },
  '/api/guru/stats/popularity': [stat('ZZA'), stat('ZZB')],
  '/api/guru/stats/weighted': [stat('ZZA'), stat('ZZB')],
  '/api/guru/stats/allocation': allocation(['ZZA', 'ZZB']),
  '/api/guru/stats/allocation?top=10': allocation(['ZZA']),
  '/api/guru/managers/zz': { id: 'zz', name: '지어낸 운용역 - 지어낸 펀드', portfolio_value: 1e9, num_stocks: 25, top10: HOLDINGS.slice(0, 10), holdings: HOLDINGS },
}
const reply = (url) => Promise.resolve({ data: REPLIES[url] })
/** 이 주소만 다르게 답한다 */
const answer = (target, make) => getMock.mockImplementation((url) => url === target ? make() : reply(url))
const calls = (url) => getMock.mock.calls.filter(([u]) => u === url).length

const open = async (path = '/guru') => {
  const view = render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/guru" element={<Guru />} />
        <Route path="/guru/:id" element={<GuruDetail />} />
      </Routes>
    </MemoryRouter>
  )
  await settle()
  return view
}
const button = (name) => screen.getByRole('button', { name })
const click = (name) => settle(() => fireEvent.click(button(name)))
const search = () => screen.getByPlaceholderText(/검색/)
const type = (value) => settle(() => fireEvent.change(search(), { target: { value } }))
const texts = (selector) => [...document.querySelectorAll(selector)].map(el => el.textContent)

const originalWidth = window.innerWidth

beforeEach(() => {
  getMock.mockReset()
  getMock.mockImplementation(reply)
  listeners.clear()
  window.innerWidth = 390
  window.matchMedia = () => ({
    get matches() { return window.innerWidth <= 768 },
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
  })
})

afterEach(() => {
  window.innerWidth = originalWidth
  delete window.matchMedia
})

describe('Guru — 폭이 바뀌어도 보던 것이 남는다', () => {
  it('매니저 목록의 검색어와 정렬이 남고 다시 받지 않는다', async () => {
    await open()
    expect(texts('.guru-name')).toEqual(['지어낸 나', '지어낸 가', '다른 펀드'])
    await click('이름순')
    await type('지어낸')

    for (const width of [844, 390]) {
      await resize(width)
      expect(search().value).toBe('지어낸')
      expect(button('이름순 ↑').className).toContain('is-active')
      expect(texts('.guru-name')).toEqual(['지어낸 가', '지어낸 나'])
    }
    expect(calls('/api/guru/managers')).toBe(1)
  })

  it('인기순의 검색어가 남고 다시 받지 않는다', async () => {
    await open()
    await click('인기순')
    await type('ZZB')

    for (const width of [844, 390]) {
      await resize(width)
      expect(search().value).toBe('ZZB')
      expect(texts('.guru-stat-ticker')).toEqual(['ZZB'])
    }
    expect(calls('/api/guru/stats/popularity')).toBe(1)
  })

  it('투자금에서 고른 범위와 펼친 「데이터 기준」이 남고 요청이 늘지 않는다', async () => {
    await open()
    await click('투자금')
    await click('10명')
    await click('데이터 기준')

    for (const width of [844, 390]) {
      await resize(width)
      expect(button('10명').className).toBe('is-active')
      expect(texts('.guru-stat-ticker')).toEqual(['ZZA'])
      expect(screen.getByText('이 화면이 세는 범위')).toBeInTheDocument()
    }
    expect(calls('/api/guru/stats/allocation')).toBe(1)
    expect(calls('/api/guru/stats/allocation?top=10')).toBe(1)
  })

  it('응답이 오기 전에 폭을 바꿔도 늦게 온 답이 보이고 요청은 1번이다', async () => {
    let resolve
    answer('/api/guru/managers', () => new Promise(res => { resolve = res }))
    await open()
    await cross()
    expect(texts('.guru-name')).toEqual([])
    await settle(() => resolve({ data: REPLIES['/api/guru/managers'] }))

    expect(texts('.guru-name')).toHaveLength(3)
    expect(calls('/api/guru/managers')).toBe(1)
  })

  it('조회가 실패한 뒤 폭을 바꾸면 오류가 남고, 화면을 새로 열면 다시 받는다', async () => {
    answer('/api/guru/managers', () => Promise.reject(new Error('boom')))
    const view = await open()
    await cross()
    expect(screen.getByText('구루 운용역 목록을 불러오지 못했습니다.')).toBeInTheDocument()
    expect(calls('/api/guru/managers')).toBe(1)

    getMock.mockImplementation(reply)
    view.unmount()
    await open()
    expect(texts('.guru-name')).toHaveLength(3)
    expect(calls('/api/guru/managers')).toBe(2)
  })
})

describe('GuruDetail — 폭이 바뀌어도 도넛과 목록을 새로 만들지 않는다', () => {
  it('보유 종목과 도넛 칸이 같은 것이고, 펼친 목록이 남고, 다시 받지 않는다', async () => {
    await open('/guru/zz')
    await click('전체 25종목 보기')
    const row = screen.getAllByTestId('holding-row')[0]
    const donut = document.querySelector('.guru-donut')
    expect(donut).not.toBeNull()

    for (const width of [844, 390]) {
      await resize(width)
      expect(screen.getAllByTestId('holding-row')).toHaveLength(25)
      expect(screen.getAllByTestId('holding-row')[0]).toBe(row)
      expect(document.querySelector('.guru-donut')).toBe(donut)
    }
    expect(calls('/api/guru/managers/zz')).toBe(1)
  })
})

describe('구루 두 화면의 틀 — 좁은 폭에는 appbar, 넓은 폭에는 page-head만 있다', () => {
  for (const [name, path, content, segs, pills] of [['목록', '/guru', '.guru-list--mobile, .guru-grid', 1, 0], ['상세', '/guru/zz', '.guru-detail-split', 0, 1]]) {
    it(name, async () => {
      const { container } = await open(path)
      const count = (selector) => container.querySelectorAll(selector).length
      for (const [width, mobile] of [[390, true], [768, true], [769, false], [390, true]]) {
        await resize(width)
        expect(['.appbar', '.seg', '.page-head', '.tabs'].map(count)).toEqual(mobile ? [1, segs, 0, 0] : [0, 0, 1, segs])
        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
        expect(['.m-page', '.page'].map(count)).toEqual(mobile ? [1, 0] : [0, 1])
        expect(container.querySelector(content).closest(mobile ? '.m-page' : '.page')).not.toBeNull()
        expect(count('.list-pill')).toBe(pills)
        if (path !== '/guru') expect(screen.getAllByText('지어낸 펀드')).toHaveLength(1)
      }
    })
  }
})
