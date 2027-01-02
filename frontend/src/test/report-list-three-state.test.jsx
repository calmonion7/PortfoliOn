/**
 * §7.4 — 리포트 목록의 3상태: 「미조회 · 0건 · 실패」 (task#343 S2)
 *
 * **결함**: `useReportList::fetchList`와 `Reports.jsx`의 `?scope=all` fetch에 `.catch`가 없어,
 * 백엔드 blip이 `reportList={}` / `othersData=null` + `loading=false`로 붕괴했다. 그러면 화면이
 *
 *     「리포트가 없습니다.」
 *     「설정 페이지에서 "지금 생성" 버튼을 눌러 첫 리포트를 만드세요.」
 *
 * 를 렌더한다 — 앞줄은 **사실이 아닌 단정**이고 뒷줄은 그 위에 **잘못된 행동을 지시**한다.
 * 사용자는 "내 리포트가 사라졌다"로 읽고 불필요한 재생성을 누른다(task#307의 3상태 규율).
 *
 * **왜 훅 반환값이 아니라 렌더를 재는가.** 같은 훅의 `hasFetched`가 정확히 반례다 — 상태는
 * 있는데 **아무도 구조분해하지 않아** 화면에 아무 영향이 없다. 3상태를 만들고 소비처가 안 읽으면
 * 이 결함은 그대로다. 그래서 축은 전부 「화면에 무엇이 렌더되는가」로 쓴다.
 *
 * **대조군이 쌍으로 필요한 이유**: 음성 축(실패 시 빈 상태 부재)만 두면 「항상 실패로 표시」라는
 * 과잉교정이 통과한다. 성공+0건에서 빈 상태가 **그대로 렌더되는지**를 함께 못박는다
 * (빈 결과는 사실이므로 지우면 안 된다).
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, act, fireEvent, within } from '@testing-library/react'

const getMock = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ role: 'admin', loading: false }) }))
vi.mock('../components/Toast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('../hooks/useIsMobile', () => ({ default: () => false }))
vi.mock('../hooks/usePortfolioData', () => ({ default: () => ({ stocks: [], watchlist: [], fetchAll: vi.fn() }) }))
// 고정·수정·삭제 뒤의 재조회는 이 훅이 받은 fetchList로 한다 — 잡아 두고 테스트가 직접 부른다.
let refetchList
vi.mock('../hooks/useStockManagement', () => ({
  default: ({ fetchList }) => {
    refetchList = fetchList
    return {
      modalOpen: false, setModalOpen: vi.fn(), editing: null, setEditing: vi.fn(), addMode: 'holding',
      promoteTarget: null, setPromoteTarget: vi.fn(), mutError: '',
      handleSave: vi.fn(), handleDelete: vi.fn(), handleGlobalDelete: vi.fn(), handlePromote: vi.fn(),
      handlePinToggle: vi.fn(), openEdit: vi.fn(), openAdd: vi.fn(),
    }
  },
}))
vi.mock('../hooks/useReportGeneration', () => ({
  default: () => ({ generating: null, genProgress: { done: 0, total: 0, failed: [] }, generateOne: vi.fn(), generateBatch: vi.fn(), cleanup: vi.fn() }),
}))
// 상세/카드 렌더는 이 파일의 관심(빈 상태 vs 실패 상태)과 무관하므로 스텁.
vi.mock('../components/reports/ReportDetailTabs', () => ({ default: () => null }))
vi.mock('../components/reports/ReportDetailHeader', () => ({ default: () => null }))
vi.mock('../components/reports/StockCard', () => ({ default: () => null }))
vi.mock('../components/reports/TickerListItem', () => ({ default: ({ ticker }) => <div>{`SIDEBAR_${ticker}`}</div> }))
// ⚠️ `useReportList`·`useReportFilters`·`ReportFilters`는 **일부러 실물**을 쓴다 —
//    `.catch` 부재가 바로 그 훅의 결함이고, 탭 전환도 실제 버튼으로 해야 others 경로를 탄다.

import { MemoryRouter } from 'react-router-dom'
import Reports from '../pages/Reports'

const renderReports = () => render(<MemoryRouter><Reports /></MemoryRouter>)

/** 마이크로/매크로태스크를 모두 배수한다(`waitFor`는 재시도가 타이밍을 세탁해 이빨을 지운다). */
const settle = async (fn) => {
  await act(async () => {
    if (fn) fn()
    await Promise.resolve()
    await new Promise(r => setTimeout(r, 25))
  })
}

/** `/api/report/list`(내 목록)만 골라 응답을 정한다. 나머지 부가 조회는 전부 무해한 빈 값. */
function mockList({ mine, others }) {
  getMock.mockImplementation((url) => {
    if (url === '/api/report/list') return mine()
    if (url === '/api/report/list?scope=all') return others ? others() : Promise.resolve({ data: {} })
    if (url === '/api/analyst-reports') return Promise.resolve({ data: { reports: [] } })
    if (url === '/api/guru/stats/popularity') return Promise.resolve({ data: [] })
    return Promise.resolve({ data: {} })
  })
}

const ok = (data) => () => Promise.resolve({ data })
const boom = () => () => Promise.reject(new Error('500 Internal Server Error'))

/** 안내는 오른쪽 칸과 옆 목록에 하나씩이고, 폭에 따라 CSS가 한쪽을 숨긴다(jsdom은 둘 다 본다). */
const MAIN = 'report-list-error', SIDE = 'report-list-error-side'
const retryIn = (testId) => within(screen.getByTestId(testId)).getByRole('button', { name: '다시 시도' })
const callsOf = (url) => getMock.mock.calls.filter(([u]) => u === url).length

beforeEach(() => {
  getMock.mockReset()
  vi.spyOn(console, 'warn').mockImplementation(() => {})
})

// ── 내 목록 (holdings 탭) ──────────────────────────────────────────────────────
describe('리포트 목록 조회 실패는 「없음」이라고 말하지 않는다', () => {
  it('ⓐ /api/report/list 실패 → 「리포트가 없습니다」와 「지금 생성」 오지시가 렌더되지 않는다', async () => {
    mockList({ mine: boom() })
    await settle(renderReports)

    expect(screen.queryByText(/리포트가 없습니다/)).toBeNull()
    // 오지시가 이 결함의 핵심 — 없는 리포트를 "생성하라"고 시키면 사용자가 헛수고를 한다.
    expect(screen.queryByText(/지금 생성/)).toBeNull()
    expect(screen.queryByText('리포트 없음')).toBeNull()   // 사이드바의 형제 빈 상태도 함께
  })

  it('ⓑ 같은 조건에서 실패 배너(role=alert)와 「다시 시도」가 렌더된다', async () => {
    mockList({ mine: boom() })
    await settle(renderReports)

    const banner = screen.getByTestId('report-list-error')
    expect(banner.getAttribute('role')).toBe('alert')
    expect(banner.textContent).toContain('불러오지 못했습니다')
    expect(retryIn(MAIN)).toBeTruthy()
  })

  it('ⓒ 대조군 — 성공 + 0건이면 빈 상태와 「지금 생성」 안내가 **그대로** 렌더된다', async () => {
    mockList({ mine: ok({}) })
    await settle(renderReports)

    // 빈 결과는 사실이다. 이 축이 없으면 「항상 실패로 표시」라는 과잉교정이 통과한다.
    expect(screen.getByText(/리포트가 없습니다/)).toBeTruthy()
    expect(screen.getByText(/지금 생성/)).toBeTruthy()
    expect(screen.queryByTestId('report-list-error')).toBeNull()
  })

  it('ⓓ 「다시 시도」가 목록을 다시 묻고, 성공하면 실패 표시가 걷힌다', async () => {
    let fail = true
    getMock.mockImplementation((url) => {
      if (url === '/api/report/list') {
        return fail ? Promise.reject(new Error('500')) : Promise.resolve({ data: {} })
      }
      if (url === '/api/analyst-reports') return Promise.resolve({ data: { reports: [] } })
      return Promise.resolve({ data: {} })
    })
    await settle(renderReports)
    expect(screen.getByTestId('report-list-error')).toBeTruthy()

    fail = false
    await settle(() => fireEvent.click(retryIn(MAIN)))

    expect(screen.queryByTestId('report-list-error')).toBeNull()
    expect(screen.getByText(/리포트가 없습니다/)).toBeTruthy()   // 이제 「0건」은 사실이다
  })
})

// ── 옆 목록 — 폰 배치(≤768px)의 목록 화면에서 보이는 것은 이쪽뿐이다 ──────────────
describe('옆 목록의 실패 안내에서도 다시 받을 수 있다', () => {
  const HELD = { AAA: { category: 'holdings', market: 'US', dates: ['2026-07-01'], summary: { market: 'US', price: 1 } } }

  it('ⓐ 누르면 목록을 다시 묻고, 성공하면 두 안내가 모두 걷힌다', async () => {
    let mine = boom()
    mockList({ mine: () => mine() })
    await settle(renderReports)
    expect(screen.getByTestId(SIDE).getAttribute('role')).toBe('alert')
    expect(screen.getByTestId(SIDE).textContent).toContain('목록을 불러오지 못했습니다')
    expect(callsOf('/api/report/list')).toBe(1)

    mine = ok(HELD)
    await settle(() => fireEvent.click(retryIn(SIDE)))

    expect(callsOf('/api/report/list')).toBe(2)
    expect(screen.queryByTestId(SIDE)).toBeNull()
    expect(screen.queryByTestId(MAIN)).toBeNull()
    expect(screen.getByText('SIDEBAR_AAA')).toBeTruthy()
  })

  it('ⓑ 다시 실패하면 안내와 단추가 다시 나오고, 그 뒤 성공하면 걷힌다', async () => {
    let mine = boom()
    mockList({ mine: () => mine() })
    await settle(renderReports)

    await settle(() => fireEvent.click(retryIn(SIDE)))
    expect(callsOf('/api/report/list')).toBe(2)
    expect(retryIn(SIDE)).toBeTruthy()

    mine = ok(HELD)
    await settle(() => fireEvent.click(retryIn(SIDE)))
    expect(screen.queryByTestId(SIDE)).toBeNull()
    expect(screen.getByText('SIDEBAR_AAA')).toBeTruthy()
  })

  it('ⓒ 불러오는 동안에는 단추가 없다', async () => {
    let mine = boom(), resolve
    mockList({ mine: () => mine() })
    await settle(renderReports)

    mine = () => new Promise(res => { resolve = res })
    await settle(() => fireEvent.click(retryIn(SIDE)))
    expect(screen.queryByRole('button', { name: '다시 시도' })).toBeNull()

    await settle(() => resolve({ data: HELD }))
    expect(screen.queryByTestId(SIDE)).toBeNull()
    expect(screen.getByText('SIDEBAR_AAA')).toBeTruthy()
  })

  it('ⓓ 목록을 받은 뒤 재조회가 실패하면 받은 종목과 단추가 함께 있다', async () => {
    let mine = ok(HELD)
    mockList({ mine: () => mine() })
    await settle(renderReports)
    expect(screen.queryByTestId(SIDE)).toBeNull()

    mine = boom()
    await settle(() => refetchList())

    expect(screen.getByText('SIDEBAR_AAA')).toBeTruthy()
    expect(retryIn(SIDE)).toBeTruthy()
  })

  it('ⓔ 대조군 — 성공 + 0건이면 옆 안내가 없다', async () => {
    mockList({ mine: ok({}) })
    await settle(renderReports)

    expect(screen.queryByTestId(SIDE)).toBeNull()
    expect(screen.getByText('리포트 없음')).toBeTruthy()
  })
})

// ── 그외 탭 (?scope=all, admin 전용) ──────────────────────────────────────────
describe('그외 탭도 동형으로 3상태를 지킨다', () => {
  const openOthers = async () => {
    await settle(renderReports)
    await settle(() => fireEvent.click(screen.getByText(/그외/)))
  }

  it('ⓐ ?scope=all 실패 → 빈 상태 대신 실패 배너가 렌더된다', async () => {
    mockList({ mine: ok({}), others: boom() })
    await openOthers()

    expect(screen.queryByText(/리포트가 없습니다/)).toBeNull()
    expect(screen.getByTestId('report-list-error').getAttribute('role')).toBe('alert')
  })

  it('ⓑ 대조군 — ?scope=all 성공 + 0건이면 빈 상태가 그대로 렌더된다', async () => {
    mockList({ mine: ok({}), others: ok({}) })
    await openOthers()

    expect(screen.getByText(/리포트가 없습니다/)).toBeTruthy()
    expect(screen.queryByTestId('report-list-error')).toBeNull()
    // 그외 탭에는 원래 「지금 생성」 오지시가 없다(남의 종목이므로) — 그 성질을 함께 못박는다.
    expect(screen.queryByText(/지금 생성/)).toBeNull()
  })

  it('ⓒ 옆 안내의 「다시 시도」는 내 목록이 아니라 ?scope=all을 다시 묻는다', async () => {
    let others = boom()
    mockList({ mine: ok({}), others: () => others() })
    await openOthers()
    const before = callsOf('/api/report/list')
    expect(callsOf('/api/report/list?scope=all')).toBe(1)

    others = ok({ ZZZ: { category: 'holdings', market: 'US', dates: ['2026-07-01'], summary: { market: 'US' }, is_mine: false } })
    await settle(() => fireEvent.click(retryIn(SIDE)))

    expect(callsOf('/api/report/list?scope=all')).toBe(2)
    expect(callsOf('/api/report/list')).toBe(before)
    expect(screen.queryByTestId(SIDE)).toBeNull()
    expect(screen.queryByTestId(MAIN)).toBeNull()
    expect(screen.getByText('SIDEBAR_ZZZ')).toBeTruthy()
  })

  // 불러오는 중에 다른 탭을 다녀오면 요청이 둘이 된다 — 마지막에 보낸 요청의 답만 화면을 바꾼다.
  describe('불러오는 중에 다른 탭을 다녀와도 늦게 온 옛 답이 화면을 바꾸지 않는다', () => {
    const ALL = '/api/report/list?scope=all'
    const stock = (ticker) => ({ data: { [ticker]: { category: 'holdings', market: 'US', dates: ['2026-07-01'], summary: { market: 'US' }, is_mine: false } } })
    const clickTab = (name) => settle(() => fireEvent.click(screen.getByRole('button', { name })))

    /** 그외 탭을 연다. `?scope=all` 호출마다 deferred가 하나씩 쌓이고, 착지 순서는 테스트가 정한다. */
    const openDeferred = async () => {
      const reqs = []
      mockList({
        mine: ok({}),
        others: () => new Promise((resolve, reject) => { reqs.push({ resolve, reject }) }),
      })
      await openOthers()
      expect(reqs).toHaveLength(1)
      return reqs
    }
    /** 그외 → 보유 → 그외. 첫 답이 아직 없으므로 요청이 하나 더 나간다. */
    const openTwice = async () => {
      const reqs = await openDeferred()
      await clickTab(/^보유/)
      await clickTab(/^그외/)
      expect(reqs).toHaveLength(2)
      return reqs
    }
    const expectNoError = () => {
      expect(screen.queryByTestId(MAIN)).toBeNull()
      expect(screen.queryByTestId(SIDE)).toBeNull()
    }

    it('ⓓ 요청 2가 성공한 뒤 요청 1이 실패해도 종목이 그대로 보인다', async () => {
      const [r1, r2] = await openTwice()
      await settle(() => r2.resolve(stock('NEW')))
      console.warn.mockClear()
      await settle(() => r1.reject(new Error('500')))

      expect(screen.getByText('SIDEBAR_NEW')).toBeTruthy()
      expectNoError()
      expect(console.warn).not.toHaveBeenCalled()
    })

    it('ⓔ 요청 2를 기다리는 동안 요청 1이 실패해도 불러오는 중으로 남는다', async () => {
      const [r1, r2] = await openTwice()
      await settle(() => r1.reject(new Error('500')))

      expectNoError()
      // 옛 finally가 로딩을 끄면 아직 모르는 목록을 「없음」이라고 말하게 된다.
      expect(screen.queryByText(/리포트가 없습니다/)).toBeNull()
      expect(screen.queryByText('리포트 없음')).toBeNull()

      await settle(() => r2.resolve(stock('NEW')))
      expect(screen.getByText('SIDEBAR_NEW')).toBeTruthy()
      expectNoError()
    })

    it('ⓕ 요청 2가 성공한 뒤 요청 1이 다른 종목으로 성공해도 요청 2의 종목이 남는다', async () => {
      const [r1, r2] = await openTwice()
      await settle(() => r2.resolve(stock('NEW')))
      await settle(() => r1.resolve(stock('OLD')))

      expect(screen.getByText('SIDEBAR_NEW')).toBeTruthy()
      expect(screen.queryByText('SIDEBAR_OLD')).toBeNull()
    })

    it('ⓖ 요청 2가 실패하면 요청 1이 늦게 성공해도 안내가 남고, 「다시 시도」로 받는다', async () => {
      const reqs = await openTwice()
      await settle(() => reqs[1].reject(new Error('500')))
      await settle(() => reqs[0].resolve(stock('OLD')))
      expect(screen.getByTestId(MAIN)).toBeTruthy()
      expect(screen.getByTestId(SIDE)).toBeTruthy()
      expect(screen.queryByText('SIDEBAR_OLD')).toBeNull()

      await settle(() => fireEvent.click(retryIn(MAIN)))
      expect(callsOf(ALL)).toBe(3)
      await settle(() => reqs[2].resolve(stock('NEW')))
      expectNoError()
      expect(screen.getByText('SIDEBAR_NEW')).toBeTruthy()
    })

    it('ⓗ 다른 탭에 있는 동안 온 답은 버리지 않는다 — 돌아오면 다시 묻지 않고 보여 준다', async () => {
      const [r1] = await openDeferred()
      await clickTab(/^보유/)
      await settle(() => r1.resolve(stock('ZZZ')))
      await clickTab(/^그외/)

      expect(callsOf(ALL)).toBe(1)
      expect(screen.getByText('SIDEBAR_ZZZ')).toBeTruthy()
    })
  })
})

// ── 탭과 시장 단추의 종목 수 — 아직 모르는 것을 0이라고 세지 않는다 ─────────────
describe('목록을 받지 못한 동안 종목 수는 「—」다', () => {
  const ALL = '/api/report/list?scope=all'
  const stock = (category, market, extra) => ({ category, market, dates: ['2026-07-01'], summary: { market, price: 1 }, ...extra })
  const MINE = { AAA: stock('holdings', 'US'), BBB: stock('watchlist', 'KR'), CCC: stock('watchlist', 'US') }
  const OTHERS = { ZZZ: stock('holdings', 'KR', { is_mine: false }) }

  const textsOf = (...names) => names.map(name => screen.getByRole('button', { name }).textContent)
  const tabs = () => textsOf(/^보유[\d—]/, /^관심[\d—]/) // 「보유종목 추가」 단추는 뺀다
  const subTabs = () => textsOf(/^목표≥40%/, /^목표<40%/, /^⚠ 경고/)
  const markets = () => textsOf(/^전체/, /국내/, /해외/)
  const click = (name) => settle(() => fireEvent.click(screen.getByRole('button', { name })))

  const UNKNOWN_TABS = ['보유—', '관심—']
  const UNKNOWN_SUBS = ['목표≥40%—', '목표<40%—', '⚠ 경고—']
  const UNKNOWN_MARKETS = ['전체 (—)', '🇰🇷 국내 (—)', '🇺🇸 해외 (—)']

  /** 관심 탭까지 열어 탭·하위 탭·시장 단추가 모두 「—」인지 본다. */
  const expectAllUnknown = async () => {
    await click(/^관심[\d—]/)
    expect(tabs()).toEqual(UNKNOWN_TABS)
    expect(subTabs()).toEqual(UNKNOWN_SUBS)
    expect(markets()).toEqual(UNKNOWN_MARKETS)
  }

  it('ⓐ 첫 조회가 실패하면 보유·관심·하위 탭·시장 단추가 「—」다', async () => {
    mockList({ mine: boom() })
    await settle(renderReports)
    expect(tabs()).toEqual(UNKNOWN_TABS)
    expect(markets()).toEqual(UNKNOWN_MARKETS)
    await expectAllUnknown()
  })

  it('ⓑ 첫 응답을 기다리는 동안 「—」다', async () => {
    mockList({ mine: () => new Promise(() => {}) })
    await settle(renderReports)
    expect(tabs()).toEqual(UNKNOWN_TABS)
    expect(markets()).toEqual(UNKNOWN_MARKETS)
    await expectAllUnknown()
  })

  it('ⓒ 「다시 시도」를 기다리는 동안과 또 실패한 뒤에도 「—」고, 늦게 성공하면 수가 나온다', async () => {
    let mine = boom(), req
    const held = () => new Promise((resolve, reject) => { req = { resolve, reject } })
    mockList({ mine: () => mine() })
    await settle(renderReports)

    mine = held
    await settle(() => fireEvent.click(retryIn(SIDE)))
    await expectAllUnknown()
    await settle(() => req.reject(new Error('500')))
    await expectAllUnknown()

    await settle(() => fireEvent.click(retryIn(SIDE)))
    await expectAllUnknown()
    await settle(() => req.resolve({ data: MINE }))
    expect(tabs()).toEqual(['보유1', '관심2'])
    expect(subTabs()).toEqual(['목표≥40%0', '목표<40%0', '⚠ 경고2'])
    await click(/^보유[\d—]/)
    expect(markets()).toEqual(['전체 (1)', '🇰🇷 국내 (0)', '🇺🇸 해외 (1)'])
  })

  it('ⓓ 대조군 — 성공 + 0건이면 0이다', async () => {
    mockList({ mine: ok({}) })
    await settle(renderReports)
    expect(tabs()).toEqual(['보유0', '관심0'])
    expect(markets()).toEqual(['전체 (0)', '🇰🇷 국내 (0)', '🇺🇸 해외 (0)'])
  })

  it('ⓔ 받은 뒤 재조회가 실패하면 받은 수가 그대로다', async () => {
    let mine = ok(MINE)
    mockList({ mine: () => mine() })
    await settle(renderReports)

    mine = boom()
    await settle(() => refetchList())
    expect(retryIn(SIDE)).toBeTruthy()
    expect(tabs()).toEqual(['보유1', '관심2'])
    expect(markets()).toEqual(['전체 (1)', '🇰🇷 국내 (0)', '🇺🇸 해외 (1)'])
  })

  it.each([
    ['실패', boom()],
    ['대기 중', () => new Promise(() => {})],
  ])('ⓕ 그외 목록이 %s이면 그외 탭의 시장 단추만 「—」다', async (_, others) => {
    mockList({ mine: ok(MINE), others })
    await settle(renderReports)
    await click(/^그외/)
    expect(callsOf(ALL)).toBe(1)
    expect(markets()).toEqual(UNKNOWN_MARKETS)
    expect(tabs()).toEqual(['보유1', '관심2'])
  })

  it('ⓖ 대조군 — 그외 목록이 성공 + 0건이면 시장 단추는 0이다', async () => {
    mockList({ mine: ok(MINE), others: ok({}) })
    await settle(renderReports)
    await click(/^그외/)
    expect(markets()).toEqual(['전체 (0)', '🇰🇷 국내 (0)', '🇺🇸 해외 (0)'])
  })

  it('ⓗ 내 목록이 실패해도 그외 목록을 받았으면 그외 탭의 시장 단추는 수다', async () => {
    mockList({ mine: boom(), others: ok(OTHERS) })
    await settle(renderReports)
    await click(/^그외/)
    expect(markets()).toEqual(['전체 (1)', '🇰🇷 국내 (1)', '🇺🇸 해외 (0)'])
    expect(tabs()).toEqual(UNKNOWN_TABS)
  })
})
