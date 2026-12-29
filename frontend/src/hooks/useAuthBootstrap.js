import { useState, useEffect } from 'react'
import { returnFromOAuth, forgetOAuthStart } from '../utils/oauthHistory'
import { logDiag } from '../utils/diag'

// 유한값만 반올림해 돌려준다. 비유한(undefined·NaN)은 undefined로 남겨 JSON이 키째 떨어뜨리게
// 한다 — Math.round(undefined)=NaN을 그대로 실으면 직렬화에서 null이 되어 "키는 있는데 늘 null"인
// 죽은 필드가 된다(task#287의 죽은 가드와 같은 부류).
const round = (v) => (Number.isFinite(v) ? Math.round(v) : undefined)

// 문서 부팅 구간 계측 — 0→req(리다이렉트·연결) / req→resp(서버 처리) / resp→di(HTML 수신·파싱
// 「+ 번들 다운로드」— uat288 8회 실측에서 js가 di보다 124~209ms 먼저 온다) / di→마운트(모듈 실행
// 꼬리 + 첫 렌더, 14~31ms). 콜백 문서 SPA 부팅이 로그인 체감 지연의 89.6%(2251ms/2513ms,
// task#284 실기기)라 그 덩어리를 쪼개는 것이 목적이다. ⚠️ domContentLoadedEventEnd는 쓰지 않는다 —
// type="module"은 defer라 모듈 실행(=마운트) 이후 발화해 이 시점 값이 늘 0이다(죽은 계측).
// perf 조회 전체를 try로 감싼다: 이 훅은 앱의 진입 경로라 여기서 throw하면 화면이 통째로 빈다.
function bootTimings() {
  try {
    const nav = performance.getEntriesByType?.('navigation')?.[0]
    const bundle = performance.getEntriesByType?.('resource')
      ?.find(r => typeof r?.name === 'string' && /\/assets\/index-[^/]*\.js$/.test(r.name))
    return {
      nav: nav?.type,
      req: round(nav?.requestStart),
      resp: round(nav?.responseStart),
      di: round(nav?.domInteractive),
      js: round(bundle?.responseEnd),
    }
  } catch {
    return {} // 계측 실패가 진입 경로를 막지 않는다(diag.logDiag와 같은 규율)
  }
}

// 인증 부트스트랩 — 첫 로드에서 세션을 해석한다(URL의 OAuth 결과 → localStorage 토큰).
// App에서 훅으로 뺀 이유: 이 코드베이스는 테스트에서 App을 import하지 않는 관례라(로그인 시
// 전체 셸을 렌더하므로 모킹 비용이 크다) App 안에 있는 동안 이 분기들은 단위테스트가 원리적으로
// 닿지 못하는 자리였다. #245(bfcache 가드)·#252(되감기)와 같은 판단 — 테스트 가능성이 배치를 결정한다.
export default function useAuthBootstrap() {
  const [session, setSession] = useState(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [oauthUnavailable, setOAuthUnavailable] = useState(false)

  useEffect(() => {
    // task#284 진단 — 이 문서가 어떻게 열렸는지(일반 로드/bfcache 복원 후 재요청 등)를
    // 분기 판정 *이전에* 무조건 남긴다(가토 ⑧ⓑ — 조건부 기록은 무음 스킵 장치다).
    // task#285 S5 — resp(=responseStart)로 서버·리다이렉트 구간과 번들·마운트 구간을 가른다.
    // task#288 S1 — req·di·js를 더해 그 덩어리를 다시 쪼갠다(bootTimings 참조).
    // 엔트리가 없으면(jsdom·구형 브라우저) 키 자체를 넣지 않는다.
    // B51 — url엔 쿼리 *값*을 싣지 않는다. ?oauth=<code>·?error=<사유>가 원문으로 남으면
    // 인가코드가 diag_log에 평문 저장된다. 분기 자체는 이 훅이 남기는 `boot` 엔트리의
    // `branch` 필드가 이미 말하므로 값 없이도 진단력 손실이 없다(error=oauth_denied 등도 동일).
    logDiag('doc', {
      url: window.location.pathname,
      q: Array.from(new URLSearchParams(window.location.search).keys()).join(','),
      hasToken: !!localStorage.getItem('access_token'),
      ...bootTimings(),
    })

    // 저장 토큰으로 세션을 해석한다. 에러·소진 코드 착지도 정상 경로와 **같은 규칙**을 쓴다 —
    // "OAuth가 실패했다"는 "세션이 없다"를 뜻하지 않는다(task#253).
    // 지배적 트리거는 사용자가 거절한 경우가 아니라 뒤로가기로 콜백 엔트리가 재실행된 경우다:
    // OAuth 코드는 1회용(TTL 120초)이라 재실행은 반드시 400이 되고, 그때 세션을 죽이면
    // 로그인돼 있는 사용자에게 로그인 화면이 뜬다(새로고침하면 돌아오므로 유령 버그로 보인다).
    const resolveStored = () => {
      const stored = localStorage.getItem('access_token')
      setSession(stored ? { access_token: stored } : null)
      setAuthLoading(false)
    }

    // 로그인되지 않은 채 소셜 로그인 실패로 돌아왔음을 로그인 화면에 알린다. 토큰이 있으면 알리지
    // 않는다 — 위의 지배적 상황(뒤로가기 재실행)에서 사용자는 로그인을 시도한 게 아니다.
    // 이 문서는 곧 되감기거나 교체돼 React 상태로는 전할 수 없으므로 sessionStorage로 넘긴다 —
    // 그래서 resolveStored()·returnFromOAuth()보다 먼저 불러야 한다.
    const markFailed = () => {
      if (!localStorage.getItem('access_token')) sessionStorage.setItem('oauth_failed', '1')
    }

    // 되감지 않아 이 문서가 그대로 남으므로 상태로 알린다. 앞선 실패 표시는 지워 안내를 하나만 둔다.
    const markUnavailable = () => {
      sessionStorage.removeItem('oauth_failed')
      setOAuthUnavailable(true)
    }

    const params = new URLSearchParams(window.location.search)
    const oauthCode = params.get('oauth')
    const oauthError = params.get('error')

    // 설정이 없어 서버가 제공자로 보내지 않고 돌려보낸 경우(oauth_unavailable)다. 다녀온 적이 없어 되감을
    // 것이 없고, 되감으면 안내가 있는 이 문서를 떠난다. 다시 눌러도 되지 않는 일이라 까닭을 알린다.
    if (oauthError === 'oauth_unavailable') {
      window.history.replaceState({}, '', '/')
      markUnavailable()
      forgetOAuthStart()
      resolveStored()
      logDiag('boot', { branch: 'unavailable', session: !!localStorage.getItem('access_token') })
      return
    }

    // 여기서는 실패(oauth_failed)만 알린다 — 스스로 취소한 것(oauth_denied)과 그 밖의 값은 알리지 않는다.
    // 실패 분기도 성공 분기와 **대칭으로** 되감는다(task#264). IdP 엔트리는 실패했다고
    // 사라지지 않으므로, 되감지 않으면 실패 후 뒤로가기 1회가 구글 화면으로 나간다.
    // resolveStored()를 먼저 두는 이유: returnFromOAuth()의 두 경로(history.go / replace)는
    // 비동기 내비게이션이라 그 사이 authLoading이 true로 남으면 스피너가 노출된다.
    if (oauthError) {
      window.history.replaceState({}, '', '/')
      if (oauthError === 'oauth_failed') markFailed()
      resolveStored()
      logDiag('boot', { branch: 'error', session: !!localStorage.getItem('access_token') })
      returnFromOAuth()
      return
    }

    if (oauthCode) {
      window.history.replaceState({}, '', '/')
      const API = import.meta.env.VITE_API_BASE_URL || ''
      fetch(`${API}/api/auth/oauth/token?code=${oauthCode}`)
        .then(r => r.ok ? r.json() : null)
        .then(data => {
          if (data?.access_token) {
            localStorage.setItem('access_token', data.access_token)
            localStorage.setItem('refresh_token', data.refresh_token)
            // 되감기 전에 이 문서의 세션도 해석한다 — 나머지 세 분기와 대칭(task#283).
            // 빠뜨리면 이 문서는 authLoading=true에 영원히 머물러 App이 null을 반환한다.
            // 되감기가 곧 떠나므로 평소엔 안 보이지만, 이 문서가 나중에 forward로 되짚어져
            // bfcache 복원되면 **새로고침 전까지 빠져나올 수 없는 백지**가 된다. 예전엔
            // 가드의 전체 리로드가 그걸 우연히 치료했는데, 리로드를 없애며 노출됐다.
            resolveStored()
            logDiag('boot', { branch: 'oauth-ok', session: !!localStorage.getItem('access_token') })
            // IdP 엔트리를 뒤가 아니라 앞으로 밀어낸다 — 되감기 불가 시 replace('/')로 폴백(task#252)
            returnFromOAuth()
          } else {
            // 코드 교환 실패(소진·만료 코드는 400) — 저장 토큰이 있으면 그대로 유지한다.
            markFailed()
            resolveStored()
            logDiag('boot', { branch: 'oauth-fail', session: !!localStorage.getItem('access_token') })
            returnFromOAuth()
          }
        })
        .catch(() => {
          // 네트워크 실패도 세션 부재의 근거가 아니다.
          markFailed()
          resolveStored()
          logDiag('boot', { branch: 'oauth-net', session: !!localStorage.getItem('access_token') })
          returnFromOAuth()
        })
      return
    }

    resolveStored()
    logDiag('boot', {
      branch: 'stored',
      session: !!localStorage.getItem('access_token'),
    })
  }, [])

  // 로그인되면 지난 실패 표시는 뜻이 없다. 세션이 생기는 모든 길이 이 state를 지나므로 여기서 지운다 —
  // 남기면 로그아웃하거나 만료돼 돌아간 로그인 화면에 지난 안내가 다시 뜬다.
  useEffect(() => {
    if (session) sessionStorage.removeItem('oauth_failed')
  }, [session])

  // 설정이 없다는 안내도 같다. 이쪽은 이 문서의 상태라 여기서 내린다.
  if (session && oauthUnavailable) setOAuthUnavailable(false)

  return { session, setSession, authLoading, oauthUnavailable }
}
