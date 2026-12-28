// 모두가 같은 자료를 보는 화면(비교·랭킹)은 응답의 name(개인 이름일 수 있다)이 아니라 shared_name을 보인다.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api', () => ({ default: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }))
vi.mock('../components/Toast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('../hooks/useIsMobile', () => ({ default: () => false }))

import api from '../api'
import Compare from '../pages/Compare'
import Ranking from '../pages/Ranking'

globalThis.IntersectionObserver = class {
  observe() {} unobserve() {} disconnect() {}
}

const DATE = '2026-01-02'
const stock = (ticker) => ({ ticker, name: `내 ${ticker}`, custom_name: `내 ${ticker}`, shared_name: `공용 ${ticker}`, market: 'US' })
const RESPONSES = {
  '/api/portfolio': { stocks: [stock('ZZHOLD')], watchlist: [stock('ZZWATCH')] },
  '/api/portfolio/prices': {},
  '/api/report/list': { stocks: { ZZHOLD: { dates: [DATE] }, ZZWATCH: { dates: [DATE] } } },
  '/api/rankings': { items: [{ ticker: 'ZZHOLD', name: '랭킹 ZZHOLD', exchange: 'US', price: 1, change_pct: 1, trading_value: 1, trading_volume: 1, rank: 1 }] },
  '/api/report/ZZHOLD/history': [{ date: DATE, has_snapshot: true }],
  [`/api/report/ZZHOLD/${DATE}`]: { summary: { ...stock('ZZHOLD') } },
}

beforeEach(() => {
  api.get.mockImplementation((url) => Promise.resolve({ data: RESPONSES[url] ?? [] }))
})

describe('공용 이름을 보이는 화면', () => {
  it('비교의 후보 목록과 선택 칩은 공용 이름을 보인다', async () => {
    render(<Compare />)
    for (const ticker of ['ZZHOLD', 'ZZWATCH']) {
      const label = (await screen.findByText(ticker)).closest('label')
      expect(within(label).getByText(`공용 ${ticker}`)).toBeInTheDocument()
      fireEvent.click(within(label).getByRole('checkbox'))
      expect(await screen.findByRole('button', { name: `공용 ${ticker} 선택 해제` })).toHaveTextContent(`공용 ${ticker}`)
    }
    expect(screen.queryByText(/^내 ZZ/)).not.toBeInTheDocument()
  })

  it('랭킹에서 연 리포트 창의 제목은 공용 이름을 보인다', async () => {
    render(<MemoryRouter><Ranking /></MemoryRouter>)
    fireEvent.click(await screen.findByText('ZZHOLD'))
    await waitFor(() => expect(document.querySelector('.modal').textContent).toContain(DATE))
    const modal = within(document.querySelector('.modal'))
    expect(modal.getByText('공용 ZZHOLD')).toBeInTheDocument()
    expect(modal.queryByText('내 ZZHOLD')).not.toBeInTheDocument()
  })
})
