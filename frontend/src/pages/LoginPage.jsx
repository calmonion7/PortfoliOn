import { useState, useEffect } from 'react'
import { flushSync } from 'react-dom'
import useIsMobile from '../hooks/useIsMobile'
import { markOAuthStart } from '../utils/oauthHistory'
import Input from '../components/ui/Input'
import { SketchHero } from '../components/sketches'
import { SPLASH_HTML } from '../oauthSplash'
import '../components/ui/Button.css'
import './LoginPage.css'

const API = import.meta.env.VITE_API_BASE_URL || ''

const COPY = {
  login: {
    title: '다시 만나서 반가워요', lead: '이메일과 비밀번호를 입력해 로그인하세요.',
    submit: '로그인', busy: '로그인 중…',
  },
  signup: {
    title: '계정 만들기', lead: 'Google이나 GitHub 계정으로 가입하세요.',
  },
  confirm: {
    title: '비밀번호 정하기', lead: '앞으로 로그인할 때 쓸 비밀번호를 정해 주세요.',
    submit: '저장하고 시작하기', busy: '저장 중…',
  },
}

// 소셜 로그인 실패 표시(useAuthBootstrap이 남긴다). 읽기만 하고 지우지 않는다 — 콜백 문서도 되감기로
// 떠나기 전에 이 화면을 잠깐 그려서, 읽을 때 지우면 정작 도착한 화면에 안내가 없다.
const readOAuthFailed = () => sessionStorage.getItem('oauth_failed') === '1'

const NOTICE_STYLE = { color: 'var(--color-error)', fontSize: 13, lineHeight: 1.5, margin: '0 0 20px', wordBreak: 'keep-all' }

export default function LoginPage({ oauthUnavailable }) {
  const isMobile = useIsMobile()
  // 확인 메일의 링크(/#signup=<토큰>)로 열렸으면 비밀번호 정하기 화면이다. 토큰은 여기 한 번만 읽는다.
  const [signupToken] = useState(() => /^#signup=(.+)/.exec(window.location.hash)?.[1])
  const [mode, setMode] = useState(signupToken ? 'confirm' : 'login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [oauthFailed, setOAuthFailed] = useState(readOAuthFailed)
  const [unavailable, setUnavailable] = useState(oauthUnavailable)
  // OAuth로 떠나는 순간부터 콜백 문서와 픽셀 동일한 스플래시를 보여준다(task#285 S4) —
  // bfcache가 복원하는 건 '떠나기 직전 DOM'이라 이 상태가 그대로 되살아난다.
  const [leaving, setLeaving] = useState(false)

  // 읽은 토큰을 주소와 히스토리에 남기지 않는다.
  useEffect(() => {
    if (signupToken) window.history.replaceState({}, '', '/')
  }, [signupToken])

  // 취소 복귀 가드 — 구글에서 취소하고 뒤로가기로 돌아오면 이 스플래시가 bfcache로 복원된다.
  // 토큰이 없으면(=취소) 로그인 폼으로 되돌린다. 토큰이 있으면(=성공) 손대지 않는다 — App의
  // useBfcacheAuthGuard가 곧 세션을 뒤집어 이 화면 자체를 교체할 몫이라, 여기서 먼저 걷으면
  // 로그인 폼이 한 프레임 다시 보인다(원래 버그 재발, 레이스 방지를 위해 토큰 유무로만 가른다).
  useEffect(() => {
    const onPageShow = () => {
      if (!localStorage.getItem('access_token')) {
        setLeaving(false)
        // 복원된 화면의 상태는 떠나기 전 값이다 — 그사이 남은 실패 표시를 다시 읽는다.
        setOAuthFailed(readOAuthFailed())
      }
    }
    window.addEventListener('pageshow', onPageShow)
    return () => window.removeEventListener('pageshow', onPageShow)
  }, [])

  const switchMode = (m) => { setMode(m); setError(null) }

  // 두 안내는 다음 로그인 시도까지 남는다. 다른 길로 로그인되면 useAuthBootstrap이 표시를 지운다.
  const clearNotices = () => { sessionStorage.removeItem('oauth_failed'); setOAuthFailed(false); setUnavailable(false) }

  const enterApp = ({ access_token, refresh_token }) => {
    localStorage.setItem('access_token', access_token)
    localStorage.setItem('refresh_token', refresh_token)
    // replace — 로그인 화면 엔트리를 히스토리에 남기지 않는다(뒤로가기 재진입 차단)
    window.location.replace('/')
  }

  const doLogin = async (e) => {
    e.preventDefault()
    clearNotices()
    setLoading(true); setError(null)
    try {
      const res = await fetch(`${API}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })
      if (!res.ok) { setError((await res.json()).detail || '로그인 실패'); return }
      enterApp(await res.json())
    } catch { setError('네트워크 오류') }
    finally { setLoading(false) }
  }

  const doConfirm = async (e) => {
    e.preventDefault()
    setLoading(true); setError(null)
    try {
      const res = await fetch(`${API}/api/auth/register/confirm`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: signupToken, password }),
      })
      if (!res.ok) { setError((await res.json()).detail || '비밀번호 저장 실패'); return }
      enterApp(await res.json())
    } catch { setError('네트워크 오류') }
    finally { setLoading(false) }
  }

  // push(href) — 되감기 착지점을 우리 문서로 남긴다(task#252). IdP가 자기 도메인에 만든 엔트리는
  // 지울 수 없으므로, 로그인 성공 랜딩에서 returnFromOAuth()가 되감아 그것들을 앞으로 밀어낸다.
  // replace로 떠나면 착지점이 IdP 엔트리가 되어 되감기가 성립하지 않는다.
  const startOAuth = (provider) => {
    clearNotices()
    // flushSync로 스플래시를 동기 페인트한 뒤에 떠난다 — 그래야 bfcache 복원 프레임이
    // 로그인 폼이 아니라 스플래시다(task#285 S4, 설계 근거는 위 leaving 상태 주석).
    flushSync(() => setLeaving(true))
    markOAuthStart()
    window.location.href = `${API}/api/auth/oauth/${provider}`
  }
  const handleGoogle = () => startOAuth('google')
  const handleGithub = () => startOAuth('github')

  const isLogin = mode === 'login'
  const isSignup = mode === 'signup'
  const isConfirm = mode === 'confirm'
  const copy = COPY[mode]
  const onSubmit = isConfirm ? doConfirm : doLogin
  // 비밀번호 정하기 화면은 로그인된 채로도 뜬다 — 문서를 다시 열어야 로그인 화면이든 앱이든 맞는 곳으로 간다.
  const onSwitch = () => isConfirm ? window.location.replace('/') : switchMode(isLogin ? 'signup' : 'login')

  if (leaving) return <div dangerouslySetInnerHTML={{ __html: SPLASH_HTML }} />

  // 새 가입은 소셜로만 받는다 — 회원가입 화면에서는 입력 칸 자리에, 로그인 화면에서는 폼 아래에 놓는다.
  const ssoButtons = isMobile ? <>
    <button className="btn" style={{width:'100%', justifyContent:'center', marginBottom: 8}} onClick={handleGoogle}>Google로 계속</button>
    <button className="btn" style={{width:'100%', justifyContent:'center'}} onClick={handleGithub}>GitHub로 계속</button>
  </> : (
    <div className="sso">
      <button className="btn" onClick={handleGoogle}>Google로 계속</button>
      <button className="btn" onClick={handleGithub}>GitHub로 계속</button>
    </div>
  )

  const sso = <>
    {unavailable && <p role="alert" style={NOTICE_STYLE}>이 로그인은 지금 안 돼요. 다른 방법을 써 주세요.</p>}
    {ssoButtons}
  </>

  const oauthNotice = oauthFailed && !isConfirm && (
    <p role="alert" style={NOTICE_STYLE}>
      로그인하지 못했어요. 다시 시도해 주세요. 계속 안 되면 이메일이 확인된 계정인지 봐 주세요.
    </p>
  )

  if (isMobile) return (
    <div className="m-login">
      <div className="brand-big">
        <img src="/favicon.svg" className="brand-mark" alt="" />
        PortfoliOn
      </div>
      <div className="login-hero login-hero--mobile sketch-draw">
        <SketchHero />
      </div>
      <h1>{isConfirm ? copy.title : <>당신의 자산을<br/>한 화면에서.</>}</h1>
      <p className="lead">{isLogin ? '보유 종목, 시장 지표, 구루 동향까지 — 흩어진 데이터를 한 곳에서.' : copy.lead}</p>
      {oauthNotice}
      {isSignup ? sso : <form onSubmit={onSubmit}>
        {isLogin && <div className="field">
          <label htmlFor="m-login-email" className="sr-only">이메일</label>
          <Input id="m-login-email" type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="이메일" required/>
        </div>}
        <div className="field">
          <label htmlFor="m-login-password" className="sr-only">비밀번호</label>
          <Input id="m-login-password" type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="비밀번호" required/>
        </div>
        {error && <p style={{color:'var(--color-error)', fontSize:13, marginBottom:8}}>{error}</p>}
        <button className="btn btn-primary submit" type="submit" disabled={loading}>
          {loading && <span className="btn__spinner" aria-hidden />}
          {loading ? copy.busy : copy.submit}
        </button>
      </form>}
      <p style={{fontSize:13, textAlign:'center', marginTop:12, color:'var(--muted)'}}>
        {isLogin ? '계정이 없으신가요?' : '이미 계정이 있으신가요?'}{' '}
        <button className="link-btn" onClick={onSwitch}>
          {isLogin ? '회원가입' : '로그인'}
        </button>
      </p>
      {isLogin && <>
        <div className="divider">또는</div>
        {sso}
      </>}
    </div>
  )

  return (
    <div className="login-wrap">
      {/* 좌측 브랜드 */}
      <div className="login-art">
        <div className="brand-big">
          <img src="/favicon.svg" className="brand-mark" alt="" />
          PortfoliOn
        </div>
        <div className="login-hero sketch-draw">
          <SketchHero />
        </div>
        <div className="login-quote">
          <h1>당신의 자산을<br/>한 화면에서.</h1>
          <p>보유 종목, 시장 지표, 구루 동향까지 — 흩어진 데이터를 한 곳에서.<br/>매일 아침, 정리된 다이제스트로 시장을 한눈에 확인하세요.</p>
        </div>
        <div className="login-ticker-strip">
          {[['S&P 500','+0.42%',true],['NASDAQ','+0.61%',true],['KOSPI','−0.18%',false],['USD/KRW','+0.55%',true],['VIX','−0.12',false]].map(([label, val, up]) => (
            <div key={label}>
              <span>{label}</span>
              <span className={'tnum ' + (up ? 'up' : 'down')}>{val}</span>
            </div>
          ))}
        </div>
      </div>

      {/* 우측 폼 */}
      <div className="login-form">
        <h2>{copy.title}</h2>
        <p className="lead">{copy.lead}</p>
        {oauthNotice}
        {isSignup ? sso : <form onSubmit={onSubmit}>
          {isLogin && <div className="field">
            <label>이메일</label>
            <Input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" required/>
          </div>}
          <div className="field">
            <label>비밀번호</label>
            <Input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="••••••••" required/>
          </div>
          {error && <p style={{color:'var(--color-error)', fontSize:13, marginBottom:8}}>{error}</p>}
          <button className="btn btn-primary submit" type="submit" disabled={loading}>
            {loading && <span className="btn__spinner" aria-hidden />}
            {loading ? copy.busy : copy.submit}
          </button>
        </form>}
        <p style={{fontSize:13, marginTop:12, color:'var(--muted)'}}>
          {isLogin ? '계정이 없으신가요?' : '이미 계정이 있으신가요?'}{' '}
          <button className="link-btn" onClick={onSwitch}>
            {isLogin ? '회원가입' : '로그인'}
          </button>
        </p>
        {isLogin && <>
          <div className="divider">또는</div>
          {sso}
        </>}
      </div>
    </div>
  )
}
