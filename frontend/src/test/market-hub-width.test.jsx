/**
 * 화면 폭이 768px 경계를 넘어도 MarketHub 안의 카드는 다시 만들어지지 않는다 — 펼침 상태와 받은 자료가 남는다.
 *
 * `useIsMobile`은 목으로 바꾸지 않는다. research-shell-width.test.jsx와 같이 가짜 `matchMedia`로 진짜 훅을 태운다.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import MarketHub from '../pages/MarketHub'

const getMock = vi.fn()
vi.mock('../api', () => ({ default: { get: (...a) => getMock(...a), post: vi.fn() } }))

globalThis.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }

const listeners = new Set()
const settle = async (fn) => {
  await act(async () => {
    fn()
    await new Promise(r => setTimeout(r, 0))
  })
}
const resize = (width) => settle(() => {
  window.innerWidth = width
  listeners.forEach(fn => fn({ matches: width <= 768 }))
})
const cross = async () => {
  await resize(844)
  await resize(390)
}

// 여기서 보는 카드의 자료만 답하고 나머지는 불러오는 중으로 둔다
const REPLIES = {
  '/api/market/indices': { indices: {} },
  '/api/market/fx': { rates: { usdkrw: { current: 1390, change_pct: 0.4 } }, history: {} },
  '/api/market/lending': { history: [] },
}
const reply = (url) => url in REPLIES ? Promise.resolve({ data: REPLIES[url] }) : new Promise(() => {})
const calls = (url) => getMock.mock.calls.filter(([u]) => u === url).length

const renderHub = async (tab = 'indicators') => {
  const view = render(<MemoryRouter initialEntries={[`/market/${tab}`]}><MarketHub tab={tab} /></MemoryRouter>)
  await settle(() => {})
  return view
}
const titleOf = (title) => screen.getByText(title, { selector: '.mkt-title' })
const cardOf = (title) => titleOf(title).closest('.reveal')
const toggle = (card) => fireEvent.click(card.querySelector('button'))
const isOpen = (card) => card.querySelector('button').textContent.endsWith('∧')

const originalWidth = window.innerWidth

beforeEach(() => {
  getMock.mockReset()
  getMock.mockImplementation(reply)
  listeners.clear()
  window.innerWidth = 390
  // useReveal 도 matchMedia 를 부른다 — 움직임 줄이기로 답해 바로 나타나게 한다
  window.matchMedia = (query) => ({
    matches: query.includes('prefers-reduced-motion') || window.innerWidth <= 768,
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
  })
})

afterEach(() => {
  window.innerWidth = originalWidth
  delete window.matchMedia
})

describe('MarketHub — 폭이 바뀌어도 카드가 남는다', () => {
  it('펼친 「환율」은 390→844→390 내내 같은 카드이고 펼쳐진 채이며 다시 받지 않는다', async () => {
    await renderHub()
    const card = cardOf('환율')
    toggle(card)

    for (const width of [844, 390]) {
      await resize(width)
      expect(cardOf('환율')).toBe(card)
      expect(isOpen(card)).toBe(true)
    }
    expect(calls('/api/market/fx')).toBe(1)
  })

  it('접은 「주요 지수」는 접힌 채다', async () => {
    await renderHub()
    const card = cardOf('주요 지수')
    expect(isOpen(card)).toBe(true)
    toggle(card)
    await cross()

    expect(cardOf('주요 지수')).toBe(card)
    expect(isOpen(card)).toBe(false)
  })

  it('수급지표의 「대차잔고 추이」도 펼친 채 남고 다시 받지 않는다', async () => {
    await renderHub('flow')
    const card = cardOf('대차잔고 추이 (내외국인)')
    toggle(card)
    await cross()

    expect(cardOf('대차잔고 추이 (내외국인)')).toBe(card)
    expect(isOpen(card)).toBe(true)
    expect(calls('/api/market/lending')).toBe(1)
  })

  it('응답이 오기 전에 폭을 바꿔도 늦게 온 답이 그 카드에 보이고 요청은 1번이다', async () => {
    let resolve
    getMock.mockImplementation((url) => url === '/api/market/fx' ? new Promise(res => { resolve = res }) : reply(url))
    await renderHub()
    const loading = titleOf('환율')
    await cross()
    expect(titleOf('환율')).toBe(loading)
    await settle(() => resolve({ data: REPLIES['/api/market/fx'] }))

    expect(cardOf('환율').textContent).toContain('1,390')
    expect(calls('/api/market/fx')).toBe(1)
  })

  it('조회가 실패한 뒤 폭을 바꾸면 「오류」가 남고, 화면을 새로 열면 다시 받는다', async () => {
    getMock.mockImplementation((url) => url === '/api/market/fx' ? Promise.reject(new Error('boom')) : reply(url))
    const { unmount } = await renderHub()
    await cross()
    expect(titleOf('환율').parentElement.textContent).toContain('오류')
    expect(calls('/api/market/fx')).toBe(1)

    unmount()
    getMock.mockImplementation(reply)
    await renderHub()
    expect(cardOf('환율').textContent).toContain('1,390')
    expect(calls('/api/market/fx')).toBe(2)
  })

  it('좁은 폭에만 .appbar·.seg, 넓은 폭에만 .page-head가 있고 감싸는 클래스는 m-page·page다', async () => {
    const { container } = await renderHub()
    for (const [width, mobile] of [[390, true], [768, true], [769, false], [390, true]]) {
      await resize(width)
      expect(!!container.querySelector('.appbar')).toBe(mobile)
      expect(!!container.querySelector('.seg')).toBe(mobile)
      expect(!!container.querySelector('.page-head')).toBe(!mobile)
      // 카드 → Market 의 틀 → 감싸는 div
      expect(cardOf('주요 지수').parentElement.parentElement.className).toBe(mobile ? 'm-page' : 'page')
    }
  })
})
