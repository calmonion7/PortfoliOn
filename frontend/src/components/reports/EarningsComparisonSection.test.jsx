import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import api from '../../api'
import EarningsComparisonSection from './EarningsComparisonSection'

vi.mock('../../api', () => ({ default: { get: vi.fn() } }))

const metric = (key, estimate, actual, diff = null, diff_pct = null) => ({ key, estimate, actual, diff, diff_pct })

const KR = [{
  period: '2026-09',
  metrics: [
    metric('revenue', 80e12, 79e12, -1e12, -1.25),
    metric('operating_income', 10e12, 11e12, 1e12, 10),
  ],
}]
const US = [{ period: '2026-06', metrics: [metric('eps', 1.5, 1.6, 0.1, 6.67)] }]

const reply = (quarters) => api.get.mockResolvedValue({ data: { quarters } })

// 표의 본문 행을 칸 글자 배열로 읽는다
const bodyRows = () => [...screen.getByRole('table').querySelectorAll('tbody tr')]
  .map(tr => [...tr.children].map(td => td.textContent))

const show = async (market) => {
  const view = render(<EarningsComparisonSection ticker="ZZCHECK" market={market} />)
  await screen.findByRole('table')
  return view
}

beforeEach(() => vi.resetAllMocks())

describe('실적 예상 비교 표', () => {
  it('한국 종목은 매출·영업이익 2항목을 억·조 단위로 견준다', async () => {
    reply(KR)
    await show('KR')

    expect(api.get).toHaveBeenCalledWith('/api/report/ZZCHECK/earnings-comparison')
    expect(screen.getAllByRole('columnheader').map(th => th.textContent))
      .toEqual(['분기·항목', '예상', '실제', '차이'])
    expect(bodyRows()).toEqual([
      ['26.09 매출', '80.0조', '79.0조', '-1.0조 (-1.3%)'],
      ['26.09 영업이익', '10.0조', '11.0조', '+1.0조 (+10%)'],
    ])
  })

  it('미국 종목은 주당순이익 1항목을 통화 기호 없이 소수 둘째 자리로 쓴다', async () => {
    reply(US)
    await show('US')

    expect(bodyRows()).toEqual([['26.06 EPS', '1.50', '1.60', '+0.10 (+6.7%)']])
  })

  it('차이의 색은 오르면 --up, 내리면 --down이다', async () => {
    reply(KR)
    await show('KR')

    expect(screen.getByText(/-1\.0조/).closest('td').style.color).toBe('var(--down)')
    expect(screen.getByText(/\+1\.0조/).closest('td').style.color).toBe('var(--up)')
  })

  it('예상치가 없는 칸과 그 차이는 「—」다', async () => {
    reply([{ period: '2026-03', metrics: [metric('operating_income', null, 9e12)] }])
    await show('KR')

    expect(bodyRows()).toEqual([['26.03 영업이익', '—', '9.0조', '—']])
  })

  it('예상이 0 이하이면 차이를 금액으로만 쓴다', async () => {
    reply([
      { period: '2026-06', metrics: [metric('eps', -0.2, 0.1, 0.3, null)] },
      { period: '2026-03', metrics: [metric('eps', 0, -0.05, -0.05, null)] },
    ])
    await show('US')

    expect(bodyRows()).toEqual([
      ['26.06 EPS', '-0.20', '0.10', '+0.30'],
      ['26.03 EPS', '0.00', '-0.05', '-0.05'],
    ])
  })

  it('비교할 분기가 없으면 그렇다고 쓴다', async () => {
    reply([])
    render(<EarningsComparisonSection ticker="ZZCHECK" market="KR" />)

    expect(await screen.findByText('아직 비교할 실적이 없습니다')).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('조회에 실패하면 「없음」이 아니라 실패라고 쓴다', async () => {
    api.get.mockRejectedValue(new Error('500'))
    render(<EarningsComparisonSection ticker="ZZCHECK" market="KR" />)

    expect(await screen.findByText('비교 자료를 불러오지 못했습니다')).toBeTruthy()
    expect(screen.queryByText('아직 비교할 실적이 없습니다')).toBeNull()
  })

  it('조회가 끝나기 전에는 아무 말도 하지 않는다', () => {
    api.get.mockReturnValue(new Promise(() => {}))
    const { container } = render(<EarningsComparisonSection ticker="ZZCHECK" market="KR" />)

    expect(container.textContent).toBe('')
  })

  it('티커가 바뀌면 옛 값이 남지 않고, 늦게 온 옛 응답도 버린다', async () => {
    const pending = {}
    api.get.mockImplementation((url) => new Promise((resolve) => { pending[url.split('/')[3]] = resolve }))
    const { rerender, container } = render(<EarningsComparisonSection ticker="ZZAAA" market="US" />)
    pending.ZZAAA({ data: { quarters: US } })
    await screen.findByRole('table')

    rerender(<EarningsComparisonSection ticker="ZZBBB" market="US" />)
    expect(container.textContent).toBe('')

    rerender(<EarningsComparisonSection ticker="ZZCCC" market="US" />)
    pending.ZZCCC({ data: { quarters: [] } })
    await screen.findByText('아직 비교할 실적이 없습니다')
    pending.ZZBBB({ data: { quarters: US } })
    await waitFor(() => expect(screen.queryByRole('table')).toBeNull())
  })
})
