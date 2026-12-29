// 다이제스트의 「향후 7일 이벤트」 줄은 이벤트 종류마다 제 이름을 보인다.
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

vi.mock('../api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
vi.mock('../hooks/useIsMobile', () => ({ default: () => false }))

import api from '../api'
import Digest from '../pages/Digest'

const ROWS = [
  ['ZZEARN', 'earnings', '실적발표'],
  ['ZZDIV', 'dividend', '배당락일'],
  ['ZZAGM', 'agm', '주주총회'],
  ['FOMC', 'econ', '경제지표'],
  ['NYSE', 'holiday_us', '휴장'],
  ['KRX', 'holiday_kr', '휴장'],
  ['ZZNEW', 'zz_unknown', '일정'],
]

describe('다이제스트 이벤트 종류 이름', () => {
  it('종류마다 제 이름을 보이고 모르는 종류는 일정으로 보인다', async () => {
    api.get.mockResolvedValue({ data: {
      date: '2026-01-05',
      portfolio_summary: { total_value_krw: 0, daily_change_pct: 0, daily_change_krw: 0 },
      stocks: [],
      events_7d: ROWS.map(([ticker, event_type], i) => ({ ticker, event_type, date: '2026-01-06', days_until: i + 1 })),
      anomalies: [],
    } })
    render(<Digest />)
    for (const [ticker, , label] of ROWS) {
      const row = (await screen.findByText(ticker)).parentElement.parentElement
      expect([ticker, row.lastElementChild.textContent]).toEqual([ticker, label])
    }
    expect(screen.getAllByText('배당락일')).toHaveLength(1)
  })
})
