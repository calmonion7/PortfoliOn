/**
 * 화면 폭이 768px 경계를 넘어도 설정 안의 화면은 다시 만들어지지 않는다 — 펼친 배치, 고치던 일정과 권한, 받은 자료가 남는다.
 *
 * `useIsMobile`은 목으로 바꾸지 않는다. market-hub-width.test.jsx와 같이 가짜 `matchMedia`로 진짜 훅을 태운다.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent, within } from '@testing-library/react'
import Settings from '../pages/Settings'

const getMock = vi.fn()
const postMock = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: (...a) => postMock(...a), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../components/Toast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ role: 'admin' }) }))

globalThis.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }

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

const RUN = '/api/zz/run'
const batch = (id, label, market) => ({
  id, label, market, category: 'market', editable: true, schedule: { enabled: true, type: 'daily', time: '08:00' },
  schedule_desc: '매일 08:00', usage: [], source: [], recent_runs: [], next_run: null, manual_endpoint: RUN,
})
const user = (id, email) => ({ id, email, role: 'user', permissions: { portfolio: true } })
const REPLIES = {
  '/api/batches': [batch('zz_kr', '지어낸 국내 배치', 'KR'), batch('zz_us', '지어낸 해외 배치', 'US')],
  '/api/batches/fomc-coverage': { needs_update: false },
  '/api/admin/users': [user('1', 'zz-one@example.invalid'), user('2', 'zz-two@example.invalid')],
  '/api/admin/default-permissions': { portfolio: true },
}
const calls = (url) => getMock.mock.calls.filter(([u]) => u === url).length

const open = async () => {
  const view = render(<Settings />)
  await settle()
  return view
}
const button = (name) => screen.getByRole('button', { name })
const click = (name) => settle(() => fireEvent.click(button(name)))
/** 「해외」의 배치를 펼친다 */
const openBatch = async () => {
  await click('해외')
  await click(/지어낸 해외 배치/)
}
const time = () => document.querySelector('input[type="time"]')
/** 고치는 사람의 권한 단추. 이름이 같은 「신규 가입 기본 권한」의 단추가 앞에 있다 */
const chip = (name) => screen.getAllByRole('button', { name }).at(-1)
const isOn = (el) => el.style.background === 'var(--text)'

const originalWidth = window.innerWidth

beforeEach(() => {
  getMock.mockReset()
  getMock.mockImplementation((url) => Promise.resolve({ data: REPLIES[url] }))
  postMock.mockReset()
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

describe('Settings — 폭이 바뀌어도 보던 것이 남는다', () => {
  it('고른 「해외」와 펼친 배치와 저장 전 일정이 남고 다시 받지 않는다', async () => {
    await open()
    await openBatch()
    await settle(() => fireEvent.change(time(), { target: { value: '21:45' } }))

    for (const width of [844, 390]) {
      await resize(width)
      expect(button('해외').className).toBe('is-active')
      expect(time()?.value).toBe('21:45')
    }
    expect(calls('/api/batches')).toBe(1)
  })

  it('실행한 답이 오기 전에 폭을 바꿔도 늦게 온 결과가 보이고 요청은 1번이다', async () => {
    let resolve
    postMock.mockReturnValue(new Promise(res => { resolve = res }))
    await open()
    await openBatch()
    await click('지금 실행')
    await cross()
    expect(button('실행 중...')).toBeDisabled()
    await settle(() => resolve({ data: { ok: true, points: 11 } }))

    expect(screen.getByTestId('run-result').textContent).toContain('11')
    expect(button('지금 실행')).toBeEnabled()
    expect(postMock.mock.calls).toEqual([[RUN]])
  })

  it('실행이 실패한 뒤 폭을 바꾸면 오류가 남고, 다시 누르면 결과가 보인다', async () => {
    postMock.mockRejectedValueOnce({ response: { data: { detail: '지어낸 실패' } } })
    postMock.mockResolvedValueOnce({ data: { ok: true, points: 11 } })
    await open()
    await openBatch()
    await click('지금 실행')
    await cross()
    expect(screen.getByText('지어낸 실패')).toBeInTheDocument()

    await click('지금 실행')
    expect(screen.queryByText('지어낸 실패')).toBeNull()
    expect(screen.getByTestId('run-result').textContent).toContain('11')
  })

  it('권한·계정의 검색어와 저장 전 권한이 남고 다시 받지 않는다', async () => {
    await open()
    await click('권한·계정')
    const search = () => screen.getByPlaceholderText('이메일로 검색...')
    await settle(() => fireEvent.change(search(), { target: { value: 'two' } }))
    await settle(() => fireEvent.click(screen.getByText('zz-two@example.invalid')))
    expect([isOn(chip('종목관리')), isOn(chip('시장'))]).toEqual([true, false])
    await settle(() => fireEvent.click(chip('시장')))

    for (const width of [844, 390]) {
      await resize(width)
      expect(search().value).toBe('two')
      expect(screen.queryByText('zz-one@example.invalid')).toBeNull()
      expect(button('저장')).toBeInTheDocument()
      expect([isOn(chip('종목관리')), isOn(chip('시장'))]).toEqual([true, true])
    }
    expect(calls('/api/admin/users')).toBe(1)
  })
})

describe('Settings의 틀 — 좁은 폭에는 appbar와 seg, 넓은 폭에는 page-head와 tab-btn만 있다', () => {
  for (const tab of ['배치', '권한·계정']) {
    it(tab, async () => {
      const { container } = await open()
      await click(tab)
      const count = (selector) => container.querySelectorAll(selector).length
      const log = screen.getByTestId('diag-log-pre')
      for (const [width, mobile] of [[390, true], [768, true], [769, false], [390, true]]) {
        await resize(width)
        expect(['.appbar', '.seg-pad > .seg', '.page-head', '.tab-btn', '.page'].map(count)).toEqual(mobile ? [1, 1, 0, 0, 0] : [0, 0, 1, 2, 1])
        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
        expect(within(container.querySelector(mobile ? '.seg-pad' : '.page')).getByRole('button', { name: tab }).className).toContain(mobile ? 'is-active' : 'active')
        expect(screen.getAllByText('진단 로그')).toHaveLength(1)
        expect(screen.getByTestId('diag-log-pre')).toBe(log)
      }
    })
  }
})
