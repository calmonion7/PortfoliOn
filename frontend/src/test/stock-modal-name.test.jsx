// 회사명을 적으면 내 화면에 보이는 이름이 된다. 비워 두면 서버가 공용 이름을 쓴다.
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ role: 'user' }) }))
vi.mock('../components/StockSearchBox', () => ({
  default: ({ onSelect }) => (
    <button type="button" onClick={() => onSelect({ ticker: 'ZZCHECK', name: '검증용 가짜 종목', market: 'US' })}>고르기</button>
  ),
}))

import StockModal from '../components/StockModal'

const nameInput = () => screen.getByText('회사명').parentElement.querySelector('input')
const tickerInput = () => screen.getByPlaceholderText('티커 (예: NFLX)')

describe('StockModal 회사명', () => {
  it('적을 수 있고, 비워도 되며 비어 있으면 자동으로 채워진다고 알린다', () => {
    render(<StockModal onSave={vi.fn()} onClose={vi.fn()} />)
    expect(nameInput().readOnly).toBe(false)
    expect(nameInput().required).toBe(false)
    expect(nameInput().placeholder).toBe('저장하면 자동으로 채워집니다')
  })

  it('이름이 비어도 티커와 수량이 있으면 저장된다', async () => {
    const onSave = vi.fn().mockResolvedValue()
    const { container } = render(<StockModal onSave={onSave} onClose={vi.fn()} />)
    fireEvent.change(tickerInput(), { target: { value: 'zzcheck' } })
    const [quantity, cost] = container.querySelectorAll('input[type="number"]')
    fireEvent.change(quantity, { target: { value: '10' } })
    fireEvent.change(cost, { target: { value: '100' } })
    fireEvent.click(screen.getByText('저장'))   // jsdom도 required 칸이 비면 submit을 막는다
    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ ticker: 'ZZCHECK', quantity: 10, name: '' })))
  })

  it('검색으로 고른 이름은 보이고, 티커를 고치면 지워진다', () => {
    render(<StockModal onSave={vi.fn()} onClose={vi.fn()} />)
    fireEvent.click(screen.getByText('고르기'))
    expect(nameInput().value).toBe('검증용 가짜 종목')
    fireEvent.change(tickerInput(), { target: { value: 'ZZOTHER' } })
    expect(nameInput().value).toBe('')
  })
})
