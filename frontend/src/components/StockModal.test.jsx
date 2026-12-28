import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

// 수정 창은 사용자가 고친 이름만 보낸다. 고치지 않은 저장은 이름을 건드리지 않는다.
const auth = vi.hoisted(() => ({ role: 'user' }))
vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ role: auth.role }) }))
vi.mock('../api', () => ({ default: { get: vi.fn() } }))

import StockModal from './StockModal'

const STOCK = { ticker: 'ZZCHECK', name: '내 이름', custom_name: '내 이름', shared_name: '공용 이름', market: 'US', exchange: '', competitors: ['ZZPEER'], quantity: 10, avg_cost: 100 }

const nameField = () => screen.getByText('회사명').parentElement.querySelector('input')
const type = (value) => fireEvent.change(nameField(), { target: { value } })
const save = async (onSave) => {
  fireEvent.click(screen.getByText('저장'))
  await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1))
  return onSave.mock.calls[0][0]
}

describe('StockModal 수정 창의 회사명', () => {
  beforeEach(() => { auth.role = 'user' })

  it.each(['holding', 'watchlist'])('보통 사용자는 내 이름을 보고, 고치지 않으면 이름을 보내지 않는다 (%s)', async (mode) => {
    const onSave = vi.fn()
    render(<StockModal stock={STOCK} mode={mode} onSave={onSave} onClose={() => {}} />)
    expect(nameField().value).toBe('내 이름')
    const body = await save(onSave)
    expect(body).not.toHaveProperty('name')
    expect(body.ticker).toBe('ZZCHECK')
  })

  it.each(['holding', 'watchlist'])('관리자는 공용 이름을 보고, 고치지 않으면 이름을 보내지 않는다 (%s)', async (mode) => {
    auth.role = 'admin'
    const onSave = vi.fn()
    render(<StockModal stock={STOCK} mode={mode} onSave={onSave} onClose={() => {}} />)
    expect(nameField().value).toBe('공용 이름')
    const body = await save(onSave)
    expect(body).not.toHaveProperty('name')
    expect(body.competitors).toEqual(['ZZPEER'])
  })

  it.each(['user', 'admin'])('고친 이름은 앞뒤 빈칸을 떼고 보낸다 (%s)', async (role) => {
    auth.role = role
    const onSave = vi.fn()
    render(<StockModal stock={STOCK} onSave={onSave} onClose={() => {}} />)
    type(' 새 이름 ')
    expect((await save(onSave)).name).toBe('새 이름')
  })

  it('창이 열린 뒤 역할이 바뀌어도 고치지 않은 이름은 보내지 않는다', async () => {
    const onSave = vi.fn()
    const modal = () => <StockModal stock={STOCK} onSave={onSave} onClose={() => {}} />
    const { rerender } = render(modal())
    auth.role = 'admin'
    rerender(modal())
    expect(screen.getByText(/^경쟁사/)).toBeInTheDocument()
    expect(await save(onSave)).not.toHaveProperty('name')
  })

  it('추가 창은 채워진 이름을 그대로 두어도 이름을 보낸다', async () => {
    const onSave = vi.fn()
    render(<StockModal mode="watchlist" prefill={{ ticker: 'ZZCHECK', name: '검색 이름' }} onSave={onSave} onClose={() => {}} />)
    expect((await save(onSave)).name).toBe('검색 이름')
  })
})
