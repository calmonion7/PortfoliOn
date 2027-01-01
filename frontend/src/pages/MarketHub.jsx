import { NavLink } from 'react-router-dom'
import Market from './Market'
import useIsMobile from '../hooks/useIsMobile'

// 모바일 필 2개(시장지표/수급지표)는 라우트 네비게이션(/market/indicators, /market/flow) — PC는 사이드바가 nav 담당.
const TABS = [
  { to: '/market/indicators', label: '시장지표' },
  { to: '/market/flow', label: '수급지표' },
]

export default function MarketHub({ tab }) {
  const isMobile = useIsMobile()
  const activeLabel = tab === 'flow' ? '수급지표' : '시장지표'

  // 틀은 하나여야 한다 — 폭에 따라 다른 뿌리를 반환하면 React가 Market을 새로 만들어 펼친 카드가 접히고 자료를 다시 받는다.
  return (
    <>
      {isMobile && (
        <header className="appbar">
          <h1>시장</h1>
        </header>
      )}
      {isMobile && (
        <div className="seg-pad">
          <div className="seg">
            {TABS.map(t => (
              <NavLink key={t.to} to={t.to} className={({ isActive }) => isActive ? 'is-active' : ''}>
                {t.label}
              </NavLink>
            ))}
          </div>
        </div>
      )}
      <div className={isMobile ? 'm-page' : 'page'}>
        {!isMobile && (
          <div className="page-head">
            <div>
              <h1 className="page-title">시장</h1>
              <p className="page-sub">{activeLabel}</p>
            </div>
          </div>
        )}
        <Market tab={tab} />
      </div>
    </>
  )
}
