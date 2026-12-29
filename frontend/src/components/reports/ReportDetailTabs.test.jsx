import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import api from '../../api'
import ReportDetailTabs from './ReportDetailTabs'

// task#324 (ADR-0047) — 심층 리포트를 리포트 상세의 탭으로 흡수한다.
// 채택 조건은 컴포넌트 자신이 판정한다(publications.length > 0) → publications를 넘기지 않는
// 호출부(Ranking.jsx 모달)는 손대지 않아도 4탭이 유지된다. 그 「손대지 않음」을 대조군으로 못박는다.

const PUB = { ticker: '005930', published_date: '2026-07-25', name: '삼성전자' }

// v2(구조 축·9렌즈) 판 — 발행 계약은 v2뿐이다(task#370)
const REPORT_DOC = {
  ticker: '005930', published_date: '2026-07-25', format: 2,
  title: '한줄 논지', name: '삼성전자', market: 'KR',
  tally: { go: 0, wait: 9, stop: 0, na: 0 },
  structure: { revenue_engine: { value: 'volume', rationale: '판매량×가격' } },
  lenses: Array.from({ length: 9 }, (_, i) => ({ id: i + 1, summary: `요약${i + 1}`, body: `본문${i + 1}`,
    signal: 'wait', flip: `바뀜${i + 1}` })),
  data: { snapshot_date: '2026-07-25', price: 90000, market: 'KR', name: '삼성전자' },
}

vi.mock('../../hooks/useIsMobile', () => ({ default: () => false }))   // jsdom엔 matchMedia가 없다
vi.mock('../Toast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))   // 지표 탭의 컨센서스 차트가 쓴다
vi.mock('../../api', () => ({
  default: {
    get: vi.fn((url) => {
      if (/\/api\/analyst-reports\/[^/]+\/[^/]+$/.test(url)) return Promise.resolve({ data: REPORT_DOC })
      if (/\/api\/analyst-reports\/[^/]+$/.test(url)) return Promise.resolve({ data: { reports: [{ published_date: '2026-07-25' }, { published_date: '2026-06-30' }] } })
      if (url.endsWith('/earnings-comparison')) return Promise.resolve({ data: { quarters: [
        { period: '2026-06', metrics: [{ key: 'operating_income', estimate: 1e12, actual: 1.1e12, diff: 1e11, diff_pct: 10 }] },
      ] } })
      return Promise.resolve({ data: {} })
    }),
  },
}))

const SUMMARY = { market: 'KR', name: '삼성전자', price: 90000 }

const renderTabs = (props = {}) => render(
  <MemoryRouter>
    <ReportDetailTabs summary={SUMMARY} ticker="005930" {...props} />
  </MemoryRouter>
)

const tabLabels = (container) =>
  [...container.querySelectorAll('button.tab-btn')].map(b => b.textContent.trim())

beforeEach(() => vi.clearAllMocks())

describe('리포트 상세 탭 — 심층 리포트 흡수 (task#324)', () => {
  it('발행물이 있으면 탭 5개이고 「심층 리포트」가 그중 하나다', () => {
    const { container } = renderTabs({ publications: [PUB] })
    const labels = tabLabels(container)
    expect(labels.length).toBe(5)
    expect(labels.some(l => l.includes('심층 리포트'))).toBe(true)
  })

  it('탭을 누르면 발행물 본문이 실제로 렌더된다 — 렌즈 신호 + 발행 시점 숫자', async () => {
    // 「탭이 5개다」만 세면 내용이 빈 탭도 통과한다 → 본문 렌더까지 단언한다(계획서의 자기반박 항목).
    const { container } = renderTabs({ publications: [PUB] })
    const deep = [...container.querySelectorAll('button.tab-btn')].find(b => b.textContent.includes('심층 리포트'))
    fireEvent.click(deep)
    expect(await screen.findByText('한줄 논지')).toBeTruthy()
    expect(screen.getByText('렌즈 신호')).toBeTruthy()          // 렌즈 본문(LensReport)
    expect(screen.getByText('발행 시점 숫자')).toBeTruthy()      // 서버 숫자 블록
    expect(screen.queryByTestId('legacy-format-notice')).toBeNull()   // 옛 형식 안내로 빠지지 않았다
  })

  it('탭 안에서 이전 판으로 갈아탄다 — 라우팅으로 탭을 벗어나지 않는다', async () => {
    const { container } = renderTabs({ publications: [PUB] })
    fireEvent.click([...container.querySelectorAll('button.tab-btn')].find(b => b.textContent.includes('심층 리포트')))
    await screen.findByText('한줄 논지')
    const older = [...container.querySelectorAll('button.mono')].find(b => b.textContent.trim() === '2026-06-30')
    expect(older).toBeTruthy()                                  // Link가 아니라 button — 탭 안에서 판을 바꾼다
    expect(container.querySelector('a[href^="/analyst-report/"]')).toBeNull()
    fireEvent.click(older)
    await screen.findByText('한줄 논지')
    expect(tabLabels(container).length).toBe(5)                 // 여전히 탭 안이다
  })

  it('발행물이 없으면 탭 4개 (대조군)', () => {
    const { container } = renderTabs({ publications: [] })
    const labels = tabLabels(container)
    expect(labels.length).toBe(4)
    expect(labels.some(l => l.includes('심층 리포트'))).toBe(false)
  })

  it('publications를 아예 안 넘기면(랭킹 모달 경로) 탭 4개 (대조군)', () => {
    const { container } = renderTabs()
    expect(tabLabels(container).length).toBe(4)
    expect(tabLabels(container).some(l => l.includes('심층 리포트'))).toBe(false)
  })

  it('ETF 필터는 불변 — 요약·사업분석이 빠지고 발행물이 있으면 심층 리포트는 남는다', () => {
    const { container } = renderTabs({ summary: { ...SUMMARY, is_etf: true }, publications: [PUB] })
    const labels = tabLabels(container)
    expect(labels.some(l => l.includes('요약'))).toBe(false)
    expect(labels.some(l => l.includes('사업분석'))).toBe(false)
    expect(labels.some(l => l.includes('지표'))).toBe(true)
    expect(labels.some(l => l.includes('히스토리'))).toBe(true)
  })
})

describe('enrich 탭 개명 — 옛 이름을 「사업분석」으로 (task#324 S3)', () => {
  it('「사업분석」 라벨이 렌더된다 (양성 축 — grep 0은 라벨 삭제로도 만들어진다)', () => {
    const { container } = renderTabs({ publications: [] })
    // 옛 이름의 *부재*를 문자열로 단언하면 그 문자열이 소스에 남아 개명 감사(grep)를 오염시킨다.
    // 그래서 라벨 **집합 전체**를 못박는다 — 부재 단언보다 강하다(순서·오탈자·유령 탭까지 잡는다).
    expect(tabLabels(container)).toEqual(['📊 요약', '📈 지표', '📝 사업분석', '📅 히스토리'])
  })

  it('발행물이 있으면 라벨 집합은 5개이고 「심층 리포트」가 사업분석 다음이다', () => {
    const { container } = renderTabs({ publications: [PUB] })
    expect(tabLabels(container)).toEqual(['📊 요약', '📈 지표', '📝 사업분석', '🎯 심층 리포트', '📅 히스토리'])
  })

  it('탭 key는 report로 유지된다 — 개명은 라벨만이고 분석 이벤트 페이로드는 불변이다(task#251)', () => {
    const onTabChange = vi.fn()
    const { container } = renderTabs({ publications: [], onTabChange })
    fireEvent.click([...container.querySelectorAll('button.tab-btn')].find(b => b.textContent.includes('사업분석')))
    expect(onTabChange).toHaveBeenCalledWith('report')
  })
})

// task#358 (ADR `260921-091825` 결정 1) — 사업분석 탭은 7단 뼈대로 읽는다.
// 그룹 헤더 이름·순서가 주요기술 리포트와의 **계약**이므로, 존재가 아니라 **순서**를 단언한다.
describe('사업분석 탭 7단 그룹 헤더 (task#358)', () => {
  // 7단이 전부 렌더되도록 각 단의 입력을 하나씩 채운 픽스처.
  const FULL = {
    ...SUMMARY,
    insights: { stance: '진입', one_liner: '결론 한 줄' },
    market_outlook: { size_current: { value: 10, unit: 'bn', currency: 'USD' } },
    competitors_data: [{ name: '경쟁사A', ticker: '000660' }],
    moat: '해자 서술',
    growth_plan: '성장 계획 서술',
    risks: '리스크 서술',
  }

  const openAnalysis = (props = {}) => {
    const r = renderTabs({ summary: FULL, ...props })
    fireEvent.click(screen.getByText('📝 사업분석'))
    return r
  }

  it('그룹 헤더가 「시장 → 경쟁 → 우위 → 전망 → 리스크 → 확인할 것」 순서로 렌더된다', () => {
    openAnalysis()
    expect(screen.getAllByTestId('group-header').map(e => e.textContent))
      .toEqual(['시장', '경쟁', '우위', '전망', '리스크', '확인할 것'])
  })

  it('결론 단은 그룹 헤더 없이 최상단 — stance 칩 + 한 줄이 첫 헤더보다 앞선다', () => {
    const { container } = openAnalysis()
    const body = container.textContent
    expect(body).toContain('결론 한 줄')
    // 「결론」이라는 헤더는 없어야 한다(결정 1: 결론 단은 헤더 없이 최상단).
    expect(screen.getAllByTestId('group-header').map(e => e.textContent)).not.toContain('결론')
    // 순서 — 결론 한 줄이 첫 그룹 헤더('시장')보다 먼저 나온다.
    expect(body.indexOf('결론 한 줄')).toBeLessThan(body.indexOf('시장'))
  })

  // ⚠️ 라이브 실측(005930)이 `insights: null`이라 결론 블록이 안 뜬다 — 그건 정상이다.
  //    그런데 stance만으로 게이트하면 **one_liner만 있는 발행물에서 한 줄이 통째로 사라진다**.
  //    픽스처가 stance를 늘 갖고 있어 vitest가 못 보던 구멍이라 세 경우를 갈라 못박는다.
  it('결론 — stance 없이 한 줄만 있어도 렌더된다(칩은 장식, 한 줄이 본체)', () => {
    renderTabs({ summary: { ...FULL, insights: { one_liner: '칩 없는 결론' } } })
    fireEvent.click(screen.getByText('📝 사업분석'))
    expect(screen.getByTestId('conclusion-line').textContent).toBe('칩 없는 결론')
  })

  it('결론 — insights가 없으면 결론 블록 자체가 없다(「권고 없음」 문구 금지)', () => {
    renderTabs({ summary: { ...FULL, insights: null } })
    fireEvent.click(screen.getByText('📝 사업분석'))
    expect(screen.queryByTestId('conclusion-line')).toBeNull()
    // 그래도 나머지 7단은 그대로 — 결론 부재가 탭을 망가뜨리지 않는다.
    expect(screen.getAllByTestId('group-header').map(e => e.textContent))
      .toEqual(['시장', '경쟁', '우위', '전망', '리스크', '확인할 것'])
  })

  it('입력이 없는 단은 헤더도 렌더하지 않는다 — 유령 헤더 금지', () => {
    // 시장·경쟁·우위·전망·리스크 입력을 모두 비우면 자체 fetch 섹션이 있는 「확인할 것」만 남는다.
    renderTabs({ summary: { ...SUMMARY } })
    fireEvent.click(screen.getByText('📝 사업분석'))
    expect(screen.getAllByTestId('group-header').map(e => e.textContent)).toEqual(['확인할 것'])
  })

  it('발행물이 있으면 리스크 단에 심층 리포트 탭 전환 줄이 붙고, 없으면 붙지 않는다', () => {
    openAnalysis({ publications: [PUB] })
    expect(screen.getByText('발행 시점 리스크 요인은 심층 리포트 탭 →')).toBeTruthy()
  })

  it('발행물이 없으면 심층 전환 줄이 없다 — 대조군', () => {
    openAnalysis()
    expect(screen.queryByText('발행 시점 리스크 요인은 심층 리포트 탭 →')).toBeNull()
  })
})

describe('지표 탭 재무·수주 — 실적 예상 비교', () => {
  const openFinancials = (props = {}) => {
    renderTabs(props)
    fireEvent.click(screen.getByText('📈 지표'))
  }

  it('재무·수주를 누르면 실적 예상 비교 표가 나온다', async () => {
    openFinancials()
    fireEvent.click(screen.getByText('재무·수주'))

    expect(await screen.findByText('실적 예상 비교')).toBeTruthy()
    expect(screen.getByRole('table').textContent).toContain('26.06 영업이익')
  })

  it('ETF에는 나오지 않는다 — 재무·수주 서브탭이 없고 조회도 하지 않는다', () => {
    openFinancials({ summary: { ...SUMMARY, is_etf: true } })

    expect(screen.queryByText('재무·수주')).toBeNull()
    expect(screen.queryByText('실적 예상 비교')).toBeNull()
    expect(api.get.mock.calls.map(c => c[0]).filter(u => u.endsWith('/earnings-comparison'))).toEqual([])
  })
})
