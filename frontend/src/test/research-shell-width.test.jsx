/**
 * 화면 폭이 768px 경계를 넘어도 ResearchShell 안의 화면은 다시 만들어지지 않는다 — 보던 리포트 상세가 남는다.
 *
 * `useIsMobile`은 목으로 바꾸지 않는다. `window.innerWidth`와 `change`를 쏠 수 있는 가짜 `matchMedia`로
 * 진짜 훅을 태워, 창 크기를 바꿀 때 일어나는 것과 같은 리렌더를 만든다.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { useLayoutEffect } from 'react'
import { render, screen, act } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

const getMock = vi.fn()
const showToast = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: vi.fn() } }))
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ role: 'user', loading: false }) }))
vi.mock('../components/Toast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('../utils/analytics', () => ({ trackEvent: vi.fn() }))
vi.mock('../components/GlobalSearch', () => ({ default: () => <div data-testid="global-search" /> }))
vi.mock('../hooks/usePortfolioData', () => ({ default: () => ({ stocks: [], watchlist: [], fetchAll: vi.fn() }) }))
vi.mock('../hooks/useReportList', () => ({
  default: () => ({
    reportList: { AAA: { category: 'holdings', market: 'US', dates: ['2026-07-01'], summary: { market: 'US' } } },
    listLoading: false, guruMap: {}, fetchList: vi.fn(), applyList: vi.fn(), refreshList: vi.fn(),
    holdingsCount: 1, watchlistCount: 0, watchlistWarnCount: 0, watchlistLowCount: 0, watchlistHighCount: 0,
    _targetPct: () => null, _hasWarning: () => false, _isUngenerated: () => false,
    ungeneratedTickers: [], ungeneratedCount: 0,
  }),
}))
vi.mock('../hooks/useReportFilters', () => ({
  default: () => ({
    activeEntries: [['AAA', { category: 'holdings', market: 'US', dates: ['2026-07-01'], summary: { market: 'US' } }]],
    tabEntries: [], mCountAll: 1, mCountKR: 0, mCountUS: 1,
    sortCol: null, handleSort: vi.fn(), sortArrow: () => '',
    marketFilter: 'ALL', setMarketFilter: vi.fn(),
    watchlistSub: 'low', setWatchlistSub: vi.fn(),
  }),
}))
vi.mock('../hooks/useStockManagement', () => ({
  default: () => ({
    modalOpen: false, setModalOpen: vi.fn(), editing: null, setEditing: vi.fn(), addMode: 'holding',
    promoteTarget: null, setPromoteTarget: vi.fn(), mutError: '',
    handleSave: vi.fn(), handleDelete: vi.fn(), handleGlobalDelete: vi.fn(), handlePromote: vi.fn(),
    handlePinToggle: vi.fn(), openEdit: vi.fn(), openAdd: vi.fn(),
  }),
}))
vi.mock('../hooks/useReportGeneration', () => ({
  default: () => ({ generating: null, genProgress: { done: 0, total: 0, failed: [] }, generateOne: vi.fn(), generateBatch: vi.fn(), cleanup: vi.fn() }),
}))
vi.mock('../components/reports/ReportDetailTabs', () => ({
  default: ({ ticker, summary, loading }) => (
    <div data-testid="detail-tabs">{`${ticker}:${summary?.from ?? (loading ? 'LOADING' : 'NONE')}`}</div>
  ),
}))
vi.mock('../components/reports/ReportDetailHeader', () => ({ default: () => null }))
vi.mock('../components/reports/ReportFilters', () => ({ default: () => null }))
vi.mock('../components/reports/StockCard', () => ({ default: () => null }))
vi.mock('../components/reports/TickerListItem', () => ({
  default: ({ ticker, openDetail }) => <button onClick={() => openDetail(ticker, '2026-07-01')}>{`SIDEBAR_${ticker}`}</button>,
}))

import Reports from '../pages/Reports'
import ResearchShell from '../pages/ResearchShell'

const listeners = new Set()

function setWidth(width) {
  window.innerWidth = width
  listeners.forEach(fn => fn({ matches: width <= 768 }))
}

const settle = async (fn) => {
  await act(async () => {
    fn()
    await new Promise(r => setTimeout(r, 25))
  })
}

const resize = (width) => settle(() => setWidth(width))

const renderShell = () => render(
  <MemoryRouter initialEntries={['/reports']}>
    <ResearchShell><Reports /></ResearchShell>
  </MemoryRouter>
)

const detailCalls = () => getMock.mock.calls.filter(([url]) => url.startsWith('/api/report/AAA/')).length

const originalWidth = window.innerWidth

beforeEach(() => {
  getMock.mockReset()
  getMock.mockImplementation((url) => Promise.resolve(
    url.startsWith('/api/report/AAA/') ? { data: { summary: { from: 'AAA' } } } : { data: {} }
  ))
  listeners.clear()
  window.innerWidth = 1280
  window.matchMedia = () => ({
    matches: window.innerWidth <= 768,
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
  })
})

afterEach(() => {
  window.innerWidth = originalWidth
  delete window.matchMedia
})

describe('ResearchShell — 폭이 바뀌어도 보던 상세가 남는다', () => {
  it('1280→768→1280 내내 같은 종목 상세가 그대로다', async () => {
    renderShell()
    await settle(() => screen.getByText('SIDEBAR_AAA').click())
    const detail = screen.getByTestId('detail-tabs')

    for (const width of [768, 1280]) {
      await resize(width)
      expect(screen.getByTestId('detail-tabs')).toBe(detail)   // 다시 만들지 않았다
      expect(detail.textContent).toBe('AAA:AAA')
    }
    expect(detailCalls()).toBe(1)
  })

  it('응답이 오기 전에 폭을 바꿔도 늦게 온 답이 그 상세에 보이고 요청은 1번이다', async () => {
    let resolve
    getMock.mockImplementation((url) => url.startsWith('/api/report/AAA/')
      ? new Promise(res => { resolve = res })
      : Promise.resolve({ data: {} }))
    renderShell()
    await settle(() => screen.getByText('SIDEBAR_AAA').click())
    await resize(768)
    await resize(1280)
    await resize(768)
    await settle(() => resolve({ data: { summary: { from: 'AAA' } } }))

    expect(screen.getByTestId('detail-tabs').textContent).toBe('AAA:AAA')
    expect(detailCalls()).toBe(1)
  })

  it('조회가 실패한 뒤 폭을 바꿔도 실패 표시가 남고 「다시 시도」로 내용이 뜬다', async () => {
    let fail = true
    getMock.mockImplementation((url) => {
      if (!url.startsWith('/api/report/AAA/')) return Promise.resolve({ data: {} })
      return fail ? Promise.reject(new Error('boom')) : Promise.resolve({ data: { summary: { from: 'AAA' } } })
    })
    renderShell()
    await settle(() => screen.getByText('SIDEBAR_AAA').click())
    await resize(768)
    expect(screen.getByTestId('report-detail-error')).toBeTruthy()

    fail = false
    await settle(() => screen.getByText('다시 시도').click())
    expect(screen.getByTestId('detail-tabs').textContent).toBe('AAA:AAA')
    expect(screen.queryByTestId('report-detail-error')).toBeNull()
  })

  it('좁은 폭에만 .appbar·.seg가 있고, 감싸는 클래스는 좁으면 m-page·넓으면 page다', async () => {
    const { container } = render(
      <MemoryRouter initialEntries={['/reports']}>
        <ResearchShell><div data-testid="child" /></ResearchShell>
      </MemoryRouter>
    )
    for (const [width, mobile] of [[1280, false], [768, true], [1280, false]]) {
      await resize(width)
      expect(!!container.querySelector('.appbar')).toBe(mobile)
      expect(!!container.querySelector('.seg')).toBe(mobile)
      expect(screen.getByTestId('child').parentElement.className).toBe(mobile ? 'm-page' : 'page')
    }
  })

  it.each([
    [1280, 360, true],
    [360, 1280, false],
  ])('첫 렌더와 구독 사이에 폭이 %i→%i 로 바뀌어도 맞는 틀이 된다', async (from, to, mobile) => {
    window.innerWidth = from
    // 자식의 레이아웃 이펙트는 첫 렌더 뒤, 훅이 폭 변화를 듣기 전에 돈다
    let listening
    function ResizeEarly() {
      useLayoutEffect(() => {
        listening = listeners.size
        setWidth(to)
      }, [])
      return <div data-testid="child" />
    }
    const { container, unmount } = render(
      <MemoryRouter initialEntries={['/reports']}>
        <ResearchShell><ResizeEarly /></ResearchShell>
      </MemoryRouter>
    )
    await settle(() => {})

    const expectShell = (narrow) => {
      expect(!!container.querySelector('.appbar')).toBe(narrow)
      expect(!!container.querySelector('.seg')).toBe(narrow)
      expect(screen.getByTestId('child').parentElement.className).toBe(narrow ? 'm-page' : 'page')
    }
    expect(listening).toBe(0)
    expectShell(mobile)

    // 그 뒤에 폭을 다시 바꿔도 따라온다
    await resize(from)
    expectShell(!mobile)

    unmount()
    expect(listeners.size).toBe(0)
  })
})
