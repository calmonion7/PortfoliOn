// 화면은 오류 응답의 detail을 그대로 보여 준다. 여기는 api를 모킹하지 않고 adapter만 갈아 끼워
// 실제 axios와 인터셉터를 지난 뒤 화면이 받는 값을 본다.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { AxiosError } from 'axios'

vi.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ role: 'user' }) }))

import api from '../api'
import { ToastProvider, useToast } from '../components/Toast'
import StockModal from '../components/StockModal'
import useStockManagement from '../hooks/useStockManagement'

const NOTICE = '입력한 값을 확인해 주세요.'
// 서버의 검증 오류 모양(API_SPEC.md)
const VALIDATION_DETAIL = [
  { type: 'value_error', loc: ['body', 'ticker'], msg: 'Value error, not allowed', input: 'ZZCHECK', ctx: { error: {} } },
]

const originalAdapter = api.defaults.adapter
const respond = (status, data) => {
  api.defaults.adapter = vi.fn(async (config) => {
    const response = { status, data: JSON.stringify(data), headers: {}, config }
    if (status < 400) return response
    throw new AxiosError(`status ${status}`, AxiosError.ERR_BAD_REQUEST, config, null, response)
  })
}
const failure = () => api.post('/api/watchlist', {}).then(() => { throw new Error('실패해야 한다') }, (err) => err)

beforeEach(() => localStorage.clear())
afterEach(() => { api.defaults.adapter = originalAdapter })

describe('오류 응답의 detail', () => {
  it('서버가 입력값을 거절하면 detail이 안내 글이 되고 상태 코드는 그대로다', async () => {
    respond(422, { detail: VALIDATION_DETAIL })
    const err = await failure()
    expect(err.response.data.detail).toBe(NOTICE)
    expect(err.response.status).toBe(422)
  })

  it.each([
    [422, '상장폐지 종목입니다. 등록할 수 없습니다.'],
    [400, '이미 등록된 종목입니다'],
  ])('서버가 준 글은 그대로 둔다 (%i)', async (status, detail) => {
    respond(status, { detail })
    const err = await failure()
    expect(err.response.data.detail).toBe(detail)
    expect(err.response.status).toBe(status)
  })

  it('detail이 없는 500은 원래 오류 그대로다', async () => {
    respond(500, { error: 'internal' })
    const err = await failure()
    expect(err).toBeInstanceOf(AxiosError)
    expect(err.response.status).toBe(500)
    expect(err.response.data).toEqual({ error: 'internal' })
  })

  it('응답이 없는 오류는 원래 오류 그대로다', async () => {
    const original = new AxiosError('Network Error', AxiosError.ERR_NETWORK)
    api.defaults.adapter = async () => { throw original }
    const err = await failure()
    expect(err).toBe(original)
    expect(err.response).toBeUndefined()
  })
})

describe('종목 추가 창', () => {
  const noop = () => {}
  function AddStock() {
    const { showToast } = useToast()
    const m = useStockManagement({
      holdingMap: {}, watchMap: {}, fetchList: noop, fetchAll: noop,
      showToast, activeTab: 'watchlist', setActiveTab: noop,
    })
    return (
      <>
        {m.mutError && <p data-testid="mut-error">{m.mutError}</p>}
        <button onClick={m.openAdd}>추가 창 열기</button>
        {m.modalOpen && <StockModal stock={m.editing} mode={m.addMode} onSave={m.handleSave} onClose={noop} />}
      </>
    )
  }

  it('서버가 입력값을 거절하면 안내를 보여 주고, 적은 값으로 다시 저장할 수 있다', async () => {
    render(<ToastProvider><AddStock /></ToastProvider>)
    fireEvent.click(screen.getByText('추가 창 열기'))
    fireEvent.change(screen.getByPlaceholderText(/^티커/), { target: { value: 'ZZCHECK' } })
    fireEvent.change(screen.getByPlaceholderText(/^저장하면/), { target: { value: '점검용' } })

    respond(422, { detail: VALIDATION_DETAIL })
    fireEvent.click(screen.getByText('저장'))
    // 토스트, 목록 위, 창 안 세 자리
    await waitFor(() => expect(screen.getAllByText(NOTICE)).toHaveLength(3))
    expect(screen.getByTestId('mut-error')).toHaveTextContent(NOTICE)
    expect(screen.getByRole('heading', { name: '관심종목 추가' })).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/^티커/)).toHaveValue('ZZCHECK')
    expect(screen.getByPlaceholderText(/^저장하면/)).toHaveValue('점검용')
    expect(screen.getByText('저장')).toBeEnabled()

    respond(201, { ticker: 'ZZCHECK' })
    fireEvent.click(screen.getByText('저장'))
    expect(await screen.findByText('ZZCHECK 추가됐습니다')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: '관심종목 추가' })).not.toBeInTheDocument()
    expect(screen.queryByTestId('mut-error')).not.toBeInTheDocument()
    expect(JSON.parse(api.defaults.adapter.mock.calls[0][0].data)).toMatchObject({ ticker: 'ZZCHECK', name: '점검용' })
  })
})
