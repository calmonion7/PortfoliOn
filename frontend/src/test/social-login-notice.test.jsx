// 소셜 로그인 실패 안내 — 실패하고 로그인되지 않은 채 돌아오면 로그인 화면이 알려 준다.
// 표시(sessionStorage 'oauth_failed')를 남기는 쪽은 auth-bootstrap.test.jsx가 본다. 여기는 읽는 쪽이다.
import { render, screen, fireEvent, act } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

// jsdom엔 matchMedia가 없다 — 폰과 PC를 값으로 바꿔 가며 둘 다 본다.
const view = vi.hoisted(() => ({ mobile: false }))
vi.mock('../hooks/useIsMobile', () => ({ default: () => view.mobile }))
// 되감기는 문서를 떠나는 일이라 jsdom에서 할 수 없다 — 떠난 뒤의 문서는 다시 렌더해서 흉내 낸다.
vi.mock('../utils/oauthHistory', () => ({ markOAuthStart: vi.fn(), returnFromOAuth: vi.fn(), forgetOAuthStart: vi.fn() }))
// 로그인된 앱은 로그아웃 단추만 있으면 된다 — 화면과 서버 호출은 여기서 볼 것이 아니다.
vi.mock('../components/Masthead', () => ({ default: ({ onLogout }) => <button onClick={onLogout}>나가기</button> }))
vi.mock('../components/MobileNav', () => ({ default: () => null }))
vi.mock('../components/MobileTopActions', () => ({ default: () => null }))
vi.mock('../components/GlobalSearch', () => ({ default: () => null }))
vi.mock('../components/InstallPrompt', () => ({ default: () => null }))
vi.mock('../pages/ResearchShell', () => ({ default: () => null }))
vi.mock('../api', () => ({ default: { get: vi.fn(() => new Promise(() => {})) } }))

import App from '../App'
import LoginPage from '../pages/LoginPage'

const NOTICE = '로그인하지 못했어요. 다시 시도해 주세요. 계속 안 되면 이메일이 확인된 계정인지 봐 주세요.'
const UNAVAILABLE = '이 로그인은 지금 안 돼요. 다른 방법을 써 주세요.'
const notice = () => screen.queryByRole('alert')
const mark = () => sessionStorage.getItem('oauth_failed')
const button = (name) => screen.getByRole('button', { name })
const splash = () => document.querySelector('.oauth-splash')
const at = ({ search = '', hash = '' } = {}) => {
  vi.stubGlobal('location', {
    href: `http://localhost/${search}${hash}`, origin: 'http://localhost', pathname: '/', search, hash,
    replace: vi.fn(), assign: vi.fn(), reload: vi.fn(),
  })
}
const firePageShow = () => act(() => { window.dispatchEvent(new Event('pageshow')) })

beforeEach(() => {
  vi.spyOn(window.history, 'replaceState').mockImplementation(() => {})
  localStorage.clear()
  sessionStorage.clear()
  at()
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
  sessionStorage.clear()
})

describe.each([['폰', true], ['PC', false]])('소셜 로그인 실패 안내 — %s', (_, mobile) => {
  beforeEach(() => { view.mobile = mobile })

  it('실패하고 돌아오면 안내가 보이고, 문서가 한 번 더 바뀌어도 남는다', () => {
    at({ search: '?error=oauth_failed' })
    const { unmount } = render(<App />)
    expect(notice()).toHaveTextContent(NOTICE)
    unmount()

    at()
    render(<App />)
    expect(notice()).toHaveTextContent(NOTICE)
    expect(notice().previousElementSibling).toHaveClass('lead')
  })

  it.each([['스스로 취소', '?error=oauth_denied'], ['일반 로드', '']])('%s → 안내 없음', (_, search) => {
    at({ search })
    render(<App />)
    expect(button('Google로 계속')).toBeInTheDocument()
    expect(notice()).toBeNull()
  })

  describe.each([['로그인', false], ['회원가입', true]])('%s 화면에서 떠났다가 그대로 복원되면', (_, signup) => {
    beforeEach(() => {
      render(<LoginPage />)
      if (signup) fireEvent.click(button('회원가입'))
      fireEvent.click(button('Google로 계속'))
      expect(splash()).not.toBeNull()
    })

    it('실패했을 때 스플래시가 걷히고 안내가 보인다', () => {
      sessionStorage.setItem('oauth_failed', '1')
      firePageShow()
      expect(splash()).toBeNull()
      expect(button('Google로 계속')).toBeInTheDocument()
      expect(notice()).toHaveTextContent(NOTICE)
    })

    it('실패 표시가 없으면 안내 없이 화면만 돌아온다', () => {
      firePageShow()
      expect(splash()).toBeNull()
      expect(notice()).toBeNull()
    })
  })

  describe('안내가 떠 있을 때', () => {
    beforeEach(() => { sessionStorage.setItem('oauth_failed', '1') })

    it.each(['Google로 계속', 'GitHub로 계속'])('%s를 누르면 지워져, 취소하고 돌아와도 다시 보이지 않는다', (name) => {
      render(<LoginPage />)
      expect(notice()).not.toBeNull()
      fireEvent.click(button(name))
      expect(mark()).toBeNull()
      firePageShow()
      expect(notice()).toBeNull()
    })

    it('이메일로 로그인하면 지워지고, 그 로그인의 오류만 보인다', async () => {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401, json: async () => ({ detail: '이메일 로그인 오류' }) }))
      render(<LoginPage />)
      expect(notice()).not.toBeNull()
      fireEvent.submit(document.querySelector('form'))
      expect(mark()).toBeNull()
      expect(notice()).toBeNull()
      expect(await screen.findByText('이메일 로그인 오류')).toBeInTheDocument()
      expect(notice()).toBeNull()
    })

    it('비밀번호 정하기 화면에는 보이지 않는다', () => {
      at({ hash: '#signup=aaa.bbb.ddd' })
      render(<LoginPage />)
      expect(screen.getByRole('heading', { name: '비밀번호 정하기' })).toBeInTheDocument()
      expect(notice()).toBeNull()
    })
  })

  describe('실패한 뒤 다른 길로 로그인됐으면', () => {
    beforeEach(() => {
      sessionStorage.setItem('oauth_failed', '1')
      localStorage.setItem('access_token', 'live')
    })

    it('로그아웃해도 지난 안내가 보이지 않는다', async () => {
      render(<App />)
      fireEvent.click(button('나가기'))
      expect(await screen.findByRole('button', { name: 'Google로 계속' })).toBeInTheDocument()
      expect(notice()).toBeNull()
    })

    it('세션이 만료돼 문서가 다시 열려도 지난 안내가 보이지 않는다', () => {
      const { unmount } = render(<App />)
      expect(button('나가기')).toBeInTheDocument()
      unmount()
      localStorage.clear()
      render(<App />)
      expect(button('Google로 계속')).toBeInTheDocument()
      expect(notice()).toBeNull()
    })
  })
})

describe.each([['폰', true], ['PC', false]])('소셜 로그인 설정이 없을 때 안내 — %s', (_, mobile) => {
  beforeEach(() => {
    view.mobile = mobile
    at({ search: '?error=oauth_unavailable' })
  })

  it('소셜 단추 바로 위에 안내가 보이고, 이메일 칸과 소셜 단추가 그대로 있다', () => {
    render(<App />)
    expect(notice()).toHaveTextContent(UNAVAILABLE)
    expect(document.querySelector('input[type="email"]')).not.toBeNull()
    expect(button('GitHub로 계속')).toBeInTheDocument()
    expect(notice().previousElementSibling).toHaveClass('divider')
    expect(notice().nextElementSibling).toContainElement(button('Google로 계속'))
  })

  it('회원가입 화면으로 바꿔도 소셜 단추 위에 남는다', () => {
    render(<App />)
    fireEvent.click(button('회원가입'))
    expect(notice()).toHaveTextContent(UNAVAILABLE)
    expect(notice().nextElementSibling).toContainElement(button('Google로 계속'))
  })

  it('일반 로드에서는 안내가 없다', () => {
    at()
    render(<App />)
    expect(button('Google로 계속')).toBeInTheDocument()
    expect(notice()).toBeNull()
  })

  it('지난 실패 표시가 있어도 안내는 하나다', () => {
    sessionStorage.setItem('oauth_failed', '1')
    render(<App />)
    firePageShow()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    expect(notice()).toHaveTextContent(UNAVAILABLE)
  })

  it('다른 소셜 로그인으로 떠났다 실패하고 그대로 복원되면 그 실패만 보인다', () => {
    render(<App />)
    expect(notice()).toHaveTextContent(UNAVAILABLE)
    fireEvent.click(button('GitHub로 계속'))
    sessionStorage.setItem('oauth_failed', '1')
    firePageShow()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    expect(notice()).toHaveTextContent(NOTICE)
  })

  it('이메일로 로그인하면 지워지고, 그 로그인의 오류만 보인다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401, json: async () => ({ detail: '이메일 로그인 오류' }) }))
    render(<App />)
    expect(notice()).toHaveTextContent(UNAVAILABLE)
    fireEvent.submit(document.querySelector('form'))
    expect(notice()).toBeNull()
    expect(await screen.findByText('이메일 로그인 오류')).toBeInTheDocument()
    expect(notice()).toBeNull()
  })
})
