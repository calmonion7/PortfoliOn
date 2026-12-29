/**
 * 히스토리 탭의 「최근 한 달, 크게 움직인 날」 — 네 상태(불러오는 중·실패·0건·목록)와 티커 전환 레이스.
 *
 * 실패를 0건으로 말하면 「움직인 날이 없다」는 거짓 진술이 된다. 그래서 상태마다 자기 문구만
 * 보이는지를 함께 단언한다.
 */
import { render, screen, within, act } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'

vi.mock('../api', () => ({ default: { get: vi.fn() } }))

import api from '../api'
import PriceMovesSection from '../components/reports/PriceMovesSection'
import HistoryTab from '../components/reports/HistoryTab'

const LOADING = '움직인 날 찾는 중…'
const FAILED = '움직인 날을 불러오지 못했습니다.'
const ZERO = '최근 한 달 동안 하루 5% 이상 움직인 날이 없습니다.'
const NO_NEWS = '모아 둔 소식이 없습니다.'
// 그림 위의 설명. jsdom 은 recharts 를 그리지 않으므로 그림이 있는지는 이 글로 본다.
const CAPTION = '한 달 종가 · 점은 크게 움직인 날'
const CAPTION_ZERO = '한 달 종가'

const news = (n, over = {}) => ({ title: `가상 뉴스 ${n}`, link: `https://news.example/${n}`, publisher: '가상일보', date: '2026-12-18', ...over })
const disclosure = (n) => ({
  rcept_no: `2026121800000${n}`, rcept_dt: '2026-12-17', report_nm: `가상 공시 ${n}`, pblntf_ty: 'B',
  dart_url: `https://dart.example/${n}`,
})
const move = (over = {}) => ({ date: '2026-12-18', change_pct: 6.2, news: [], disclosures: [], ...over })
const CLOSES = [{ date: '2026-12-17', close: 100 }, { date: '2026-12-18', close: 106.2 }]
const body = (moves, closes = CLOSES) => ({ data: { threshold_pct: 5.0, moves, closes } })
const range = (n, make) => Array.from({ length: n }, (_, i) => make(i + 1))

function deferred() {
  let resolve, reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

// 늦은 응답을 실제로 착지시킨 뒤 판정한다(waitFor 는 착지 전에 통과할 수 있다 — stale-response-guard 참조).
const settle = (fn) => act(async () => {
  fn()
  await new Promise(r => setTimeout(r, 25))
})

const renderWith = async (response) => {
  api.get.mockResolvedValue(response)
  await settle(() => render(<PriceMovesSection ticker="ZZCHECK" />))
}

/** 네 상태의 문구 가운데 이것만 보인다. */
const expectOnly = (text) => {
  for (const t of [LOADING, FAILED, ZERO]) {
    if (t === text) expect(screen.getByText(t)).toBeInTheDocument()
    else expect(screen.queryByText(t)).toBeNull()
  }
}

beforeEach(() => { api.get.mockReset() })

describe('PriceMovesSection — 네 상태', () => {
  it('불러오는 중에는 없다고도 실패했다고도 하지 않는다', () => {
    api.get.mockReturnValue(new Promise(() => {}))
    render(<PriceMovesSection ticker="ZZCHECK" />)
    expect(api.get).toHaveBeenCalledWith('/api/report/ZZCHECK/moves')
    expect(screen.getByText('최근 한 달, 크게 움직인 날')).toBeInTheDocument()
    expectOnly(LOADING)
  })

  it('조회가 실패하면 실패라고 한다', async () => {
    api.get.mockRejectedValue(new Error('502'))
    await settle(() => render(<PriceMovesSection ticker="ZZCHECK" />))
    expectOnly(FAILED)
  })

  it.each([[{}], [[]], [null], [{ threshold_pct: 5, moves: null }]])('moves 가 배열이 아니면(%j) 0건이 아니라 실패다', async (data) => {
    await renderWith({ data })
    expectOnly(FAILED)
  })

  it('0건이면 서버가 준 기준값으로 없다고 한다', async () => {
    await renderWith(body([]))
    expectOnly(ZERO)
  })

  it('움직인 날이 있으면 날짜와 등락률을 받은 순서대로 보인다', async () => {
    await renderWith(body([
      move({ date: '2026-12-18', change_pct: 6.2 }),
      move({ date: '2026-12-04', change_pct: -5.41 }),
    ]))
    expectOnly(null)
    expect(screen.getAllByText(/^12\.\d\d$/).map(e => e.textContent)).toEqual(['12.18', '12.04'])
    expect(screen.getByText('▲ 6.2%')).toHaveClass('badge--up')
    expect(screen.getByText('▼ 5.4%')).toHaveClass('badge--down')
  })
})

describe('PriceMovesSection — 한 달 주가 그림', () => {
  const noCaption = () => expect(screen.queryByText(/^한 달 종가/)).toBeNull()

  it('종가가 2개 이상이면 목록 위에 그림이 있다', async () => {
    await renderWith(body([move()]))
    const caption = screen.getByText(CAPTION)
    expect(caption.compareDocumentPosition(screen.getByText('12.18')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('움직인 날이 없어도 그림은 있고, 점 이야기는 하지 않는다', async () => {
    await renderWith(body([]))
    const caption = screen.getByText(CAPTION_ZERO)
    expect(caption.compareDocumentPosition(screen.getByText(ZERO)) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.queryByText(CAPTION)).toBeNull()
  })

  it.each([
    ['없으면', undefined], ['null 이면', null], ['비었으면', []], ['1개면', CLOSES.slice(0, 1)],
  ])('종가가 %s 그림만 빠지고 목록은 보인다', async (_, closes) => {
    await renderWith({ data: { threshold_pct: 5.0, moves: [move()], closes } })
    noCaption()
    expect(screen.getByText('12.18')).toBeInTheDocument()
    expect(screen.getByText('▲ 6.2%')).toBeInTheDocument()
  })

  it('불러오는 중과 실패에는 그림이 없다', async () => {
    const { promise, reject } = deferred()
    api.get.mockReturnValue(promise)
    render(<PriceMovesSection ticker="ZZCHECK" />)
    expectOnly(LOADING)
    noCaption()
    await settle(() => reject(new Error('502')))
    expectOnly(FAILED)
    noCaption()
  })
})

describe('PriceMovesSection — 그 무렵 소식', () => {
  it('뉴스와 공시 제목이 원문을 새 창으로 연다', async () => {
    await renderWith(body([move({
      news: [news(1, { title: '&quot;가상&quot; 신제품 &amp; 실적' })],
      disclosures: [disclosure(1)],
    })]))
    expect(screen.getByText('그 무렵 소식')).toBeInTheDocument()
    expect(screen.queryByText(NO_NEWS)).toBeNull()
    for (const [name, href] of [['"가상" 신제품 & 실적', 'https://news.example/1'], ['가상 공시 1', 'https://dart.example/1']]) {
      const link = screen.getByRole('link', { name })
      expect(link).toHaveAttribute('href', href)
      expect(link).toHaveAttribute('target', '_blank')
      expect(link).toHaveAttribute('rel', 'noreferrer')
    }
  })

  it('뉴스와 공시 줄은 링크 밖의 배지로 구분된다', async () => {
    await renderWith(body([move({ news: [news(1)], disclosures: [disclosure(1)] })]))
    for (const [label, title, meta, variant] of [
      ['뉴스', '가상 뉴스 1', '가상일보 · 12.18', 'badge--neutral'], ['공시', '가상 공시 1', '12.17', 'badge--info'],
    ]) {
      const badge = screen.getByText(label)
      expect(badge).toHaveClass(variant)
      expect(badge.closest('a')).toBeNull()
      const row = within(badge.closest('li'))
      expect(row.getByRole('link', { name: title })).toBeInTheDocument()
      expect(row.getByText(meta)).toBeInTheDocument()
    }
  })

  it('링크가 없는 뉴스는 글로만 보인다', async () => {
    await renderWith(body([move({ news: [news(1, { link: '' })] })]))
    expect(screen.getByText('가상 뉴스 1').closest('a')).toBeNull()
  })

  it('공시만 있는 날도 소식이 있는 날이다', async () => {
    await renderWith(body([move({ disclosures: [disclosure(1)] })]))
    expect(screen.getByText('그 무렵 소식')).toBeInTheDocument()
    expect(screen.queryByText(NO_NEWS)).toBeNull()
  })

  it('뉴스와 공시를 각각 5건까지 보이고 나머지는 건수로 적는다', async () => {
    await renderWith(body([move({ news: range(6, news), disclosures: range(7, disclosure) })]))
    expect(screen.getAllByRole('link').map(a => a.textContent)).toEqual([
      ...range(5, n => `가상 뉴스 ${n}`), ...range(5, n => `가상 공시 ${n}`),
    ])
    expect(screen.getByText('외 1건')).toBeInTheDocument()
    expect(screen.getByText('외 2건')).toBeInTheDocument()
  })

  it('딱 5건이면 남은 건수를 적지 않는다', async () => {
    await renderWith(body([move({ news: range(5, news) })]))
    expect(screen.getAllByRole('link')).toHaveLength(5)
    expect(screen.queryByText(/^외 /)).toBeNull()
  })

  it('소식이 없는 날은 없다고 한다', async () => {
    await renderWith(body([move()]))
    expect(screen.getByText('12.18')).toBeInTheDocument()
    expect(screen.getByText(NO_NEWS)).toBeInTheDocument()
    expect(screen.queryByText('그 무렵 소식')).toBeNull()
  })
})

describe('PriceMovesSection — 티커를 바꾼다', () => {
  const OLD = body([move({ news: [news(1, { title: '옛 종목 소식' })] })])
  const NEW = body([move({ date: '2026-12-10', news: [news(2, { title: '새 종목 소식' })] })])

  /** ZZOLD 를 연 채 ZZNEW 로 바꾼다. 두 응답이 오는 때는 테스트가 정한다. */
  const switchTicker = () => {
    const old = deferred(), fresh = deferred()
    api.get.mockImplementation((url) => (url.includes('/ZZOLD/') ? old.promise : fresh.promise))
    const { rerender } = render(<PriceMovesSection ticker="ZZOLD" />)
    return { old, fresh, change: () => rerender(<PriceMovesSection ticker="ZZNEW" />) }
  }

  it('늦게 온 옛 응답이 보이지 않고, 새 응답은 보인다', async () => {
    const { old, fresh, change } = switchTicker()
    change()
    await settle(() => old.resolve(OLD))
    expect(screen.queryByText('옛 종목 소식')).toBeNull()
    expectOnly(LOADING)

    await settle(() => fresh.resolve(NEW))   // 대조군 — 가드가 새 응답까지 막지 않는다
    expect(screen.getByText('새 종목 소식')).toBeInTheDocument()
  })

  it('늦게 온 옛 실패가 보이지 않고, 새 실패는 보인다', async () => {
    const { old, fresh, change } = switchTicker()
    change()
    await settle(() => old.reject(new Error('옛 실패')))
    expectOnly(LOADING)

    await settle(() => fresh.reject(new Error('새 실패')))   // 대조군
    expectOnly(FAILED)
  })

  it('이미 보이던 옛 목록은 새 응답을 기다리는 동안 남지 않는다', async () => {
    const { old, change } = switchTicker()
    await settle(() => old.resolve(OLD))
    expect(screen.getByText('옛 종목 소식')).toBeInTheDocument()   // 대조군 — 바꾸기 전에는 보인다

    await settle(change)
    expect(screen.queryByText('옛 종목 소식')).toBeNull()
    expectOnly(LOADING)
  })

  it('이미 보이던 옛 실패는 새 종목이 물려받지 않는다', async () => {
    const { old, fresh, change } = switchTicker()
    await settle(() => old.reject(new Error('옛 실패')))
    expectOnly(FAILED)

    await settle(change)
    expectOnly(LOADING)
    await settle(() => fresh.resolve(NEW))
    expect(screen.getByText('새 종목 소식')).toBeInTheDocument()
  })
})

describe('HistoryTab 안의 자리', () => {
  it('추이 차트와 날짜 비교 사이에 있고, 실패해도 둘은 그대로다', async () => {
    api.get.mockImplementation((url) => {
      if (url.endsWith('/history')) return Promise.resolve({ data: [{ date: '2026-12-17', has_snapshot: true }, { date: '2026-12-18', has_snapshot: true }] })
      if (url.endsWith('/moves')) return Promise.reject(new Error('502'))
      return Promise.resolve({ data: { summary: { price: 100 } } })
    })
    const { container } = render(<HistoryTab ticker="ZZCHECK" market="US" />)
    const failed = await screen.findByText(FAILED)
    const after = (a, b) => a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING
    expect(after(screen.getByRole('button', { name: 'RSI' }), failed)).toBeTruthy()
    expect(after(failed, container.querySelector('select'))).toBeTruthy()
    expect(await within(container.querySelector('table')).findAllByText('$100.00')).toHaveLength(2)
  })
})
