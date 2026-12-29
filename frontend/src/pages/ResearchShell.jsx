import { NavLink, useLocation } from 'react-router-dom'
import { trackEvent } from '../utils/analytics'
import useIsMobile from '../hooks/useIsMobile'
import GlobalSearch from '../components/GlobalSearch'
import { sectionByKey, matchesSection, matchesItem } from '../navSections'

// 리서치 7하위 라우트 공용 얇은 래퍼(task#172 S2) — 각 라우트가 실제 탭 컴포넌트를 children으로 렌더한다.
// 모바일: 기존 seg 필 nav(동선 보존, state 전환→라우트 네비게이션). PC: 마스트헤드가 nav를 담당하므로 필 숨김(ADR-0026).
// 마스트헤드 IA 5섹션(navSections.js 단일 소스, task#251) 중 리서치·일정·인컴 두 섹션을 파생 —
// seg는 현재 섹션 하위만 노출(교차 노출 없음, task#178).
const RESEARCH = sectionByKey('research')
const SCHEDULE = sectionByKey('schedule')

export default function ResearchShell({ children }) {
  const isMobile = useIsMobile()
  const { pathname } = useLocation()
  const isSchedule = matchesSection(pathname, SCHEDULE)
  const section = isSchedule ? SCHEDULE : RESEARCH
  const groupLabel = section.label
  const segTabs = section.items

  // 틀은 하나여야 한다 — 폭에 따라 다른 뿌리를 반환하면 React가 children을 새로 만들어 보던 상세가 닫힌다.
  // PC: 마스트헤드 2행(카테고리, groupLabel과 동일)·3행 서브바(activeLabel과 동일)가 이미 보여주므로
  // page-head 중복 표시 없이 children만 렌더한다(ADR-0026, task#191).
  return (
    <>
      {isMobile && (
        <header className="appbar">
          {/* 모바일 하단 MobileNav 5섹션과 일치: 경로별 groupLabel(리서치/일정·인컴). PC 헤더와 동일 로직(task#178, task#175 F23 해소) */}
          <h1>{groupLabel}</h1>
        </header>
      )}
      {isMobile && (
        <div className="seg-pad">
          <div className="seg">
            {segTabs.map(t => (
              <NavLink key={t.to} to={t.to}
                onClick={() => t.evt && trackEvent(t.evt)}
                className={matchesItem(pathname, t) ? 'is-active' : ''}>
                {t.label}
              </NavLink>
            ))}
          </div>
        </div>
      )}
      {isMobile && !isSchedule && (
        <div className="seg-pad">
          <GlobalSearch variant="bar" />
        </div>
      )}
      <div className={isMobile ? 'm-page' : 'page'}>{children}</div>
    </>
  )
}
