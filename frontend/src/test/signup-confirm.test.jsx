// 이메일 가입 화면 — 가입 요청은 이메일만 보내고, 메일의 링크(/#signup=<토큰>)를 연 화면에서 비밀번호를 정한다.
import { StrictMode } from 'react'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

// jsdom엔 matchMedia가 없다 — 폰과 PC를 값으로 바꿔 가며 둘 다 본다.
const view = vi.hoisted(() => ({ mobile: false }))
vi.mock('../hooks/useIsMobile', () => ({ default: () => view.mobile }))

import App from '../App'
import LoginPage from '../pages/LoginPage'

let replaceSpy, reloadSpy, replaceStateSpy
const at = (hash) => {
  vi.stubGlobal('location', {
    href: `http://localhost/${hash}`, origin: 'http://localhost', pathname: '/', search: '', hash,
    replace: replaceSpy, assign: vi.fn(), reload: reloadSpy,
  })
}
const respond = (status, body) => {
  const fetchSpy = vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body })
  vi.stubGlobal('fetch', fetchSpy)
  return fetchSpy
}
const sent = (fetchSpy) => {
  expect(fetchSpy).toHaveBeenCalledTimes(1)
  const [url, init] = fetchSpy.mock.calls[0]
  return { url, body: JSON.parse(init.body) }
}
const field = (type) => document.querySelector(`input[type="${type}"]`)
const type = (kind, value) => fireEvent.change(field(kind), { target: { value } })
const submit = () => fireEvent.submit(document.querySelector('form'))

beforeEach(() => {
  replaceSpy = vi.fn()
  reloadSpy = vi.fn()
  replaceStateSpy = vi.spyOn(window.history, 'replaceState').mockImplementation(() => {})
  localStorage.clear()
  sessionStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
  sessionStorage.clear()
})

describe.each([['폰', true], ['PC', false]])('이메일 가입 — %s', (_, mobile) => {
  beforeEach(() => { view.mobile = mobile })

  describe('회원가입', () => {
    beforeEach(() => {
      at('')
      render(<LoginPage />)
      fireEvent.click(screen.getByRole('button', { name: '회원가입' }))
    })

    it('비밀번호 칸이 없고 요청에 이메일만 싣는다', async () => {
      const fetchSpy = respond(202, { message: 'ok' })
      expect(field('password')).toBeNull()
      expect(screen.getByRole('button', { name: '확인 메일 받기' })).toBeInTheDocument()

      type('email', 'x@y.zz')
      submit()

      expect(await screen.findByText(/확인 메일을 보냈어요/)).toBeInTheDocument()
      const { url, body } = sent(fetchSpy)
      expect(url).toBe('/api/auth/register')
      expect(body).toEqual({ email: 'x@y.zz' })
      expect(localStorage.getItem('access_token')).toBeNull()
      expect(replaceSpy).not.toHaveBeenCalled()
      // 아직 비밀번호가 없으므로 로그인 칸으로 넘기지 않는다
      expect(field('password')).toBeNull()
    })

    it('다시 보내다 실패하면 앞의 성공 글은 지우고 서버 안내를 보인다', async () => {
      respond(202, { message: 'ok' })
      type('email', 'x@y.zz')
      submit()
      await screen.findByText(/확인 메일을 보냈어요/)

      respond(503, { detail: '지금은 확인 메일을 보낼 수 없어요.' })
      submit()
      expect(await screen.findByText('지금은 확인 메일을 보낼 수 없어요.')).toBeInTheDocument()
      expect(screen.queryByText(/확인 메일을 보냈어요/)).toBeNull()
    })
  })

  describe('메일의 링크를 열었을 때', () => {
    beforeEach(() => { at('#signup=aaa.bbb-c_c.ddd') })

    it('비밀번호 정하기 화면을 보이고 주소에서 토큰을 지운다', () => {
      render(<StrictMode><LoginPage /></StrictMode>)
      expect(screen.getByRole('heading', { name: '비밀번호 정하기' })).toBeInTheDocument()
      expect(field('password')).not.toBeNull()
      expect(field('email')).toBeNull()
      expect(replaceStateSpy).toHaveBeenCalledWith({}, '', '/')
    })

    it('비밀번호를 정하면 토큰을 저장하고 앱으로 들어간다', async () => {
      const fetchSpy = respond(200, { access_token: 'a', refresh_token: 'r' })
      render(<LoginPage />)
      type('password', 'my-password')
      submit()

      await waitFor(() => expect(replaceSpy).toHaveBeenCalledWith('/'))
      const { url, body } = sent(fetchSpy)
      expect(url).toBe('/api/auth/register/confirm')
      expect(body).toEqual({ token: 'aaa.bbb-c_c.ddd', password: 'my-password' })
      expect(localStorage.getItem('access_token')).toBe('a')
      expect(localStorage.getItem('refresh_token')).toBe('r')
    })

    it('실패하면 서버 안내를 보이고 저장된 로그인은 건드리지 않는다', async () => {
      localStorage.setItem('access_token', 'mine')
      respond(400, { detail: '링크가 만료됐거나 이미 사용됐어요.' })
      render(<LoginPage />)
      type('password', 'my-password')
      submit()

      expect(await screen.findByText('링크가 만료됐거나 이미 사용됐어요.')).toBeInTheDocument()
      expect(localStorage.getItem('access_token')).toBe('mine')
      expect(replaceSpy).not.toHaveBeenCalled()
    })

    it('로그인 단추로 이 화면을 나갈 수 있다', () => {
      render(<LoginPage />)
      fireEvent.click(screen.getByRole('button', { name: '로그인' }))
      expect(replaceSpy).toHaveBeenCalledWith('/')
    })

    it('이미 로그인돼 있어도 비밀번호 정하기 화면을 먼저 보인다', async () => {
      localStorage.setItem('access_token', 'mine')
      render(<App />)
      expect(await screen.findByRole('heading', { name: '비밀번호 정하기' })).toBeInTheDocument()
    })
  })

  it('화면이 떠 있는 탭에 링크를 붙여 넣으면 문서를 다시 연다', () => {
    at('')
    render(<App />)
    at('#other')
    window.dispatchEvent(new Event('hashchange'))
    expect(reloadSpy).not.toHaveBeenCalled()

    at('#signup=aaa.bbb.ddd')
    window.dispatchEvent(new Event('hashchange'))
    expect(reloadSpy).toHaveBeenCalledTimes(1)
  })
})
