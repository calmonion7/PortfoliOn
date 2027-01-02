import { useState, useEffect, useRef } from 'react'
import api from '../api'
import { useAuth } from '../contexts/AuthContext'
import useReportList from '../hooks/useReportList'
import useReportFilters from '../hooks/useReportFilters'
import useStockManagement from '../hooks/useStockManagement'
import useReportGeneration from '../hooks/useReportGeneration'
import useEnrichOnDemand from '../hooks/useEnrichOnDemand'
import usePortfolioData from '../hooks/usePortfolioData'
import useIsMobile from '../hooks/useIsMobile'
import { Plus } from '../components/ui/icons'
import Skeleton from '../components/ui/Skeleton'
import StockModal from '../components/StockModal'
import PromoteModal from '../components/PromoteModal'
import { useToast } from '../components/Toast'
import ReportDetailTabs from '../components/reports/ReportDetailTabs'
import StockCard from '../components/reports/StockCard'
import TickerListItem from '../components/reports/TickerListItem'
import ReportFilters from '../components/reports/ReportFilters'
import ReportDetailHeader from '../components/reports/ReportDetailHeader'
import { trackEvent } from '../utils/analytics'
import { SketchEmpty } from '../components/sketches'






export default function Reports({ initialTicker = null, navKey = null }) {
  const { role } = useAuth() || { role: 'user' }
  const isAdmin = role === 'admin'
  const { showToast } = useToast()
  const isMobile = useIsMobile()
  // S3(#80): 모바일 카드 액션 버튼 터치타깃 ≥44×44px — 패딩으로 클릭영역만 확보(아이콘 크기 유지)
  const touchStyle = isMobile ? { minWidth: 44, minHeight: 44, padding: '0 8px' } : undefined

  const {
    reportList, listLoading, listFailed,
    guruMap, fetchList, applyList, refreshList,
    holdingsCount, watchlistCount,
    watchlistWarnCount, watchlistLowCount, watchlistHighCount,
    _targetPct, _hasWarning, _isUngenerated,
    ungeneratedTickers, ungeneratedCount,
  } = useReportList()

  const { generating, genProgress, generateOne, generateBatch } = useReportGeneration({ onRefreshList: refreshList })

  const { stocks, watchlist, fetchAll } = usePortfolioData()

  // ticker(대문자)→보유/관심 항목 맵 — reportList 키가 대문자라 정규화해 맞춘다
  const holdingMap = {}
  for (const h of stocks) holdingMap[h.ticker?.toUpperCase()] = h
  const watchMap = {}
  for (const w of watchlist) watchMap[w.ticker?.toUpperCase()] = w

  // 보유 카드 라이브 손익 — current_price(라이브)·avg_cost·quantity 모두 있을 때만
  const pnlOf = (ticker, market) => {
    const h = holdingMap[ticker?.toUpperCase()]
    if (!h || h.current_price == null || h.avg_cost == null || h.quantity == null) return null
    const ccy = (market || h.market || 'US') === 'KR' ? '₩' : '$'
    const dec = (market || h.market || 'US') === 'KR' ? 0 : 2
    const pnl = (h.current_price - h.avg_cost) * h.quantity
    const pnlPct = h.avg_cost ? (h.current_price - h.avg_cost) / h.avg_cost * 100 : null
    return { ccy, dec, pnl, pnlPct, quantity: h.quantity, avg_cost: h.avg_cost }
  }

  const [selected, setSelected] = useState({ ticker: null, date: null })
  const [detail, setDetail] = useState({ summary: null, enriched_at: null })
  // 애널리스트 리포트 발행물(task#212) — 상세 헤더 문서 링크용 ticker→판 목록 맵(목록 화면은 심층 리포트 탭, task#215)
  const [pubs, setPubs] = useState([])
  const [loading, setLoading] = useState(false)
  // 상세 조회 실패 — 「요약 데이터가 없습니다」(0건)와 구별한다. 실패를 빈 상태로 붕괴시키면
  // 화면이 「없음」이라는 거짓 진술을 하고, 낡은 티커 값을 남기면 오값이 사실처럼 굳는다(B49).
  const [detailError, setDetailError] = useState(null)
  const [activeTab, setActiveTab] = useState('holdings')
  const [othersData, setOthersData] = useState(null)
  const [othersLoading, setOthersLoading] = useState(false)
  /** others 탭의 3상태 — `listFailed`(useReportList)와 동형. `othersData === null`은 「미조회」와
   *  「실패」를 **둘 다** 뜻하므로 실패를 별도 플래그로 들어야 화면이 둘을 구별해 말할 수 있다. */
  const [othersFailed, setOthersFailed] = useState(false)
  /** 재시도 트리거. `othersData`는 실패 시에도 `null`로 남으므로 `setOthersData(null)`은
   *  상태가 안 바뀌어 이펙트를 다시 태우지 못한다 — 그래서 별도 카운터가 필요하다. */
  const [othersReloadKey, setOthersReloadKey] = useState(0)
  const [view, setView] = useState('list')
  const [detailRefreshKey, setDetailRefreshKey] = useState(0)

  // 필터/정렬 파생 — useReportFilters 훅으로 추출(R4 part 1/2, ADR-0019)
  const {
    activeEntries, tabEntries,
    mCountAll, mCountKR, mCountUS,
    sortCol, handleSort, sortArrow,
    marketFilter, setMarketFilter,
    watchlistSub, setWatchlistSub,
  } = useReportFilters({ reportList, othersData, activeTab, _targetPct, _hasWarning, _isUngenerated })

  // 종목 관리(추가/편집/삭제/승격) — useStockManagement 훅으로 추출(R4 part 2/2, ADR-0019)
  const {
    modalOpen, setModalOpen,
    editing, setEditing,
    addMode, prefill, openAddWatch,
    promoteTarget, setPromoteTarget,
    mutError,
    handleSave, handleDelete, handleGlobalDelete, handlePromote, handlePinToggle, openEdit, openAdd,
  } = useStockManagement({ holdingMap, watchMap, fetchList, fetchAll, showToast, activeTab, setActiveTab, refreshOthers: () => setOthersData(null) })

  // 세대 가드 — 불러오는 중에 다른 탭을 다녀오면 요청이 둘이 된다. 마지막으로 보낸 요청만 상태를
  // 만진다(useReportList의 listGenRef와 동형). cleanup의 cancelled로 바꾸지 말 것 — 탭을 떠난 사이
  // 온 답을 버리게 된다.
  const othersGenRef = useRef(0)
  useEffect(() => {
    if (activeTab !== 'others' || !isAdmin || othersData !== null) return
    const myGen = ++othersGenRef.current
    setOthersLoading(true)
    api.get('/api/report/list?scope=all')
      .then(({ data }) => {
        if (myGen !== othersGenRef.current) return
        const all = data.stocks ?? data
        setOthersData(Object.fromEntries(Object.entries(all).filter(([, v]) => !v.is_mine)))
        setOthersFailed(false)
      })
      .catch((e) => {
        if (myGen !== othersGenRef.current) return
        console.warn('[Reports] 그외 종목 목록(/api/report/list?scope=all) 조회 실패:', e)
        setOthersFailed(true)   // 실패를 「0건」으로 붕괴시키지 않는다 (task#307)
      })
      .finally(() => { if (myGen === othersGenRef.current) setOthersLoading(false) })
  }, [activeTab, isAdmin, othersData, othersReloadKey])

  /** 지금 보고 있는 탭의 조회가 **실패**했는가. 「0건」과 반드시 구별해 렌더해야 한다 —
   *  실패에 「리포트가 없습니다 / 설정에서 지금 생성」을 띄우면 사실이 아닌 단정 위에
   *  잘못된 행동까지 지시하게 된다(참조 구현: `pages/GuruStats.jsx` — 에러 분기가 빈 상태보다 **먼저**). */
  const activeFailed = activeTab === 'others' ? othersFailed : listFailed
  // 받은 목록 없이 불러오는 중이거나 실패 — 종목 수를 0이라고 세지 않는다(받아 둔 목록이 있으면 그 수를 쓴다)
  const listUnknown = (listLoading || listFailed) && Object.keys(reportList).length === 0
  const retryActive = () => {
    if (activeTab === 'others') setOthersReloadKey(k => k + 1)
    else fetchList()
  }

  useEffect(() => {
    api.get('/api/analyst-reports')
      .then(({ data }) => setPubs(data.reports || []))
      .catch((e) => console.warn('[Reports] 애널리스트 리포트 목록 조회 실패:', e)) // 목록 부가 섹션 — 실패 시 섹션만 숨김
  }, [])

  const pubsByTicker = {}
  for (const p of pubs) (pubsByTicker[p.ticker] ||= []).push(p)

  // ⚠️ 레이스 성립 조건 (B49 주 인스턴스) — 목록에서 A→B를 빠르게 누르면 같은 마운트에서 이 이펙트가
  // 재실행되고 같은 상태(`detail`)를 쓰는 호출 2개가 겹친다. `selected`는 **이 컴포넌트 자신의 상태**라
  // 자식의 `key={selected.ticker}` 재마운트는 이 fetch를 덮지 못한다 — 늦게 착지한 A가 B 화면의
  // 목표가·RSI·컨센서스를 A 값으로 덮고, 무게이트 `.finally`가 스피너까지 꺼서 그 오값이 **다음 선택까지
  // 확정된 사실처럼 남는다**. `.then`·`.catch`·`.finally`를 전부 게이트한다(§9.4).
  // ⚠️ `.catch`가 없으면 B 요청이 실패해도 `detail`이 A 값을 그대로 유지한다 — 실패는 실패로 표시하고
  // 「옛 종목 수치」로 위장하지 않는다(`wrong < missing`).
  useEffect(() => {
    if (!selected.ticker || !selected.date) return undefined
    let cancelled = false
    setLoading(true)
    setDetailError(null)
    api.get(`/api/report/${selected.ticker}/${selected.date}`)
      .then(({ data }) => { if (!cancelled) setDetail({ summary: data.summary, enriched_at: data.enriched_at || null }) })
      .catch((e) => {
        if (cancelled) return
        console.warn('[Reports] 리포트 상세 조회 실패:', e)
        setDetail({ summary: null, enriched_at: null })
        setDetailError('리포트 상세를 불러오지 못했습니다.')
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [selected, detailRefreshKey])

  // 온디맨드 갱신 (ADR 260916-132605) — 상세 진입 종목이 묵어 있으면 루틴에 갱신을 요청하고, 완료되면
  // 토스트 + 상세 재조회(`detailRefreshKey`가 위 이펙트를 다시 태운다). 판정·게이트는 서버 몫.
  useEnrichOnDemand({
    ticker: selected.ticker, date: selected.date,
    onRefreshed: () => setDetailRefreshKey(k => k + 1),
  })

  // 딥링크로 들어왔는데 상세를 열 수 없을 때의 안내 — { ticker, kind: 'pending' | 'untracked' } (task#378, B83)
  const [deepNotice, setDeepNotice] = useState(null)
  // 이 내비게이션에서 딥링크 상세를 이미 열었는가 — 목록 재조회가 사용자를 그 종목으로 다시 끌고 가지 않게
  const deepOpenedRef = useRef(null)
  // 업체표 하단 등에서 넘어오면 이전 스크롤 위치가 남아 배너가 화면 밖에 뜬다(uat215 실측: m390 top −421).
  // 화면 밖 안내는 사용자에게 「조용히 멈춤」과 같으므로 나타날 때 한 번 화면 안으로 가져온다.
  // center — 상단 고정 헤더 밑에 가리지 않게. jsdom엔 scrollIntoView가 없어 옵셔널 호출.
  const deepNoticeRef = useRef(null)
  useEffect(() => {
    if (deepNotice) deepNoticeRef.current?.scrollIntoView?.({ block: 'center' })
  }, [deepNotice])

  const openDetail = (ticker, date) => {
    setSelected({ ticker, date })
    setView('detail')
    setDeepNotice(null)
    trackEvent('report_view_open', { ticker })
  }

  // 딥링크(추천 「분석 보기」·전역 검색·기술 리포트 업체표 등) — 목록 로드 후 그 종목 최신 리포트 상세로 진입
  // (task#131). 열 수 없으면 조용히 목록에 멈추지 않고 이유를 [[추적 상태]]대로 말한다(task#378):
  //  · 목록에 있고 날짜 0 → 미생성 안내 · 목록에 없음 + 조회 성공 → 미추적 안내 + 관심종목 추가
  //  · 조회 실패(모름) → 「미추적」이라 말하지 않는다 — 기존 실패 UI가 이미 있다.
  // 한 내비게이션(navKey+ticker)당 한 번만 연다. 아직 못 열었으면 재조회로 날짜가 생길 때 연다.
  useEffect(() => {
    if (!initialTicker) { setDeepNotice(null); return }
    if (listLoading) return
    const t = initialTicker.toUpperCase()
    const navId = `${navKey}|${t}`
    if (deepOpenedRef.current === navId) return
    const dates = reportList[t]?.dates
    if (dates?.length) {
      deepOpenedRef.current = navId
      openDetail(t, dates[0])
    } else if (listFailed) {
      setDeepNotice(null)
    } else {
      const kind = reportList[t] ? 'pending' : 'untracked'
      setDeepNotice(prev => (prev?.ticker === t && prev.kind === kind ? prev : { ticker: t, kind }))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTicker, listLoading, listFailed, reportList, navKey])

  // ⚠️ 종전의 `useEffect(() => cleanup, [cleanup])`를 제거했다 — `cleanup`이 매 렌더 새로
  //    만들어져 deps가 매 렌더 바뀌고, React가 직전 destructor(`clearInterval`)를 매 렌더
  //    실행해 **첫 폴링 틱 뒤 폴러가 죽었다**(task#343 S1 실측: progress 호출 1회).
  //    언마운트 정리는 이제 `useReportGeneration`이 자체 `useEffect`로 소유한다.
  //    다시 배선하지 말 것 — 회귀 축: `src/test/report-generation-poll-lifetime.test.jsx`.

  useEffect(() => {
    if (activeTab === 'ungenerated' && ungeneratedCount === 0) setActiveTab('holdings')
  }, [ungeneratedCount, activeTab])

  return (
    <>
    {mutError && <p style={{ color: 'var(--color-error)', fontSize: 12, marginTop: 0 }}>{mutError}</p>}
    <div className="reports-filters" data-view={view}>
      <ReportFilters
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        holdingsCount={holdingsCount}
        watchlistCount={watchlistCount}
        ungeneratedCount={ungeneratedCount}
        isAdmin={isAdmin}
        othersData={othersData}
        watchlistSub={watchlistSub}
        setWatchlistSub={setWatchlistSub}
        watchlistLowCount={watchlistLowCount}
        watchlistHighCount={watchlistHighCount}
        watchlistWarnCount={watchlistWarnCount}
        mCountAll={mCountAll}
        mCountKR={mCountKR}
        mCountUS={mCountUS}
        marketFilter={marketFilter}
        setMarketFilter={setMarketFilter}
        listLoading={listLoading}
        listUnknown={listUnknown}
        ungeneratedTickers={ungeneratedTickers}
        reportList={reportList}
        generating={generating}
        genProgress={genProgress}
        generateBatch={generateBatch}
        tabEntries={tabEntries}
      />
    </div>
    {/* 딥링크 안내(task#378) — 사이드바·우측 패널 **밖**에 둔다. ≤768px 목록 뷰는 `.reports-main`을
        `display:none`으로 숨기므로(pc.css) 우측 패널 안에 두면 모바일에서 통째로 안 보인다(uat215 실측). */}
    {view === 'list' && deepNotice && (
      <div ref={deepNoticeRef} role="status" data-testid="deeplink-notice" data-kind={deepNotice.kind}
           style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', margin: '0 0 12px', padding: '8px 12px', border: '1px solid var(--border)', borderRadius: 6, fontSize: 13, color: 'var(--text-2)', wordBreak: 'keep-all', overflowWrap: 'break-word' }}>
        <span style={{ flex: '1 1 200px', minWidth: 0 }}>
          <strong style={{ color: 'var(--text)' }}>{deepNotice.ticker}</strong>{' '}
          {deepNotice.kind === 'pending'
            ? '— 아직 리포트가 생성되지 않았습니다. 생성되면 목록에 나타납니다.'
            : '— 추적하지 않는 종목이라 리포트가 없습니다. 관심종목에 추가하면 리포트가 생성됩니다.'}
        </span>
        {deepNotice.kind === 'untracked' && (
          <button className="btn" data-testid="deeplink-add-watch" style={{ flexShrink: 0, minHeight: 44 }}
                  onClick={() => openAddWatch({
                    ticker: deepNotice.ticker,
                    // 시장은 티커 모양으로 판별 — 6자리 숫자면 KR. 이름은 비워 둔다(서버가 채운다).
                    market: /^\d{6}$/.test(deepNotice.ticker) ? 'KR' : 'US',
                  })}>
            관심종목에 추가
          </button>
        )}
      </div>
    )}
    <div className="reports-layout" data-view={view}>
      {/* 좌측 사이드바 */}
      <div className="reports-sidebar">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <h3 style={{ color: 'var(--text)', margin: 0 }}>리포트 목록</h3>
        </div>
        {(activeTab === 'others' ? othersLoading : listLoading)
          ? <Skeleton variant="row" count={8} />
          : activeFailed
            ? (
              <div role="alert" data-testid="report-list-error-side"
                   style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', margin: '12px 0', color: 'var(--color-error)', fontSize: 12, wordBreak: 'keep-all' }}>
                <span>목록을 불러오지 못했습니다</span>
                <button className="btn" style={{ flexShrink: 0, minHeight: 44 }} onClick={retryActive}>다시 시도</button>
              </div>
            )
            : (activeEntries.length === 0)
              ? <p style={{ color: 'var(--text-3)', fontSize: 12 }}>리포트 없음</p>
              : null
        }
        <div className="anim-stagger" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {!(activeTab === 'others' ? othersLoading : listLoading) && activeEntries.map(([t, info]) => (
            <TickerListItem
              key={t}
              ticker={t}
              info={info}
              hasPub={!!pubsByTicker[t?.toUpperCase()]}
              selected={selected}
              view={view}
              pnl={pnlOf(t, info.summary?.market || info.market)}
              guruMap={guruMap}
              isAdmin={isAdmin}
              generating={generating}
              genProgress={genProgress}
              touchStyle={touchStyle}
              openDetail={openDetail}
              generateOne={generateOne}
              openEdit={openEdit}
              handleDelete={handleDelete}
              handleGlobalDelete={handleGlobalDelete}
              setPromoteTarget={setPromoteTarget}
              handlePinToggle={handlePinToggle}
            />
          ))}
        </div>
      </div>

      {/* 우측 패널 */}
      <div className="reports-main">
        {view === 'list' ? (
          /* 목록화면 */
          (activeTab === 'others' ? othersLoading : listLoading) ? (
            <div className="stock-card-grid">
              <Skeleton variant="row" count={8} />
            </div>
          ) : (
            <>
              {/* ⚠️ 에러 분기가 빈 상태보다 **먼저**여야 한다 — 순서가 뒤집히면 조회 실패가
                  「리포트가 없습니다」로 표시되고 그 아래 「지금 생성」이라는 잘못된 행동까지
                  지시한다(실제 결함이었다). 두 상태를 병존시키지도 않는다: 오지시 제거가 핵심이므로
                  실패일 때는 빈 상태 블록을 통째로 렌더하지 않는다. */}
              {activeFailed ? (
                <div role="alert" data-testid="report-list-error"
                     style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, flexWrap: 'wrap', marginTop: 60, padding: '8px 12px', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--color-error)', fontSize: 13 }}>
                  <span>리포트 목록을 불러오지 못했습니다.</span>
                  <button className="btn" style={{ flexShrink: 0 }} onClick={retryActive}>다시 시도</button>
                </div>
              ) : activeEntries.length === 0 ? (
                <div style={{ textAlign: 'center', marginTop: 60, color: 'var(--text-3)', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
                  <div className="sketch-draw"><SketchEmpty size={140} /></div>
                  <p style={{ margin: 0 }}>리포트가 없습니다.</p>
                  {activeTab !== 'others' && <p style={{ margin: 0, fontSize: 13 }}>설정 페이지에서 "지금 생성" 버튼을 눌러 첫 리포트를 만드세요.</p>}
                </div>
              ) : (
                <>
                  <div className="card-list-header">
                    <span>종목</span>
                    <span className={`sort-col${sortCol === 'chg' ? ' active' : ''}`} onClick={() => handleSort('chg')}>현재가 / 고점{sortArrow('chg')}</span>
                    <span className={`sort-col${sortCol === 'gap' ? ' active' : ''}`} onClick={() => handleSort('gap')}>목표가 / 컨센서스{sortArrow('gap')}</span>
                    <span>밸류</span>
                    <span className={`sort-col${sortCol === 'rsi' ? ' active' : ''}`} onClick={() => handleSort('rsi')}>RSI{sortArrow('rsi')}<br/><small>일/주/월</small></span>
                    <span style={{ color: 'var(--semantic-buy)' }} title="일봉 RSI가 20·25·30(과매도 기준선)에 도달할 때의 예상 가격">RSI 매수<br/><small>일봉 20 / 25 / 30</small></span>
                    <span style={{ color: 'var(--semantic-sell)' }} title="일봉 RSI가 70·75·80(과매수 기준선)에 도달할 때의 예상 가격">RSI 매도<br/><small>일봉 70 / 75 / 80</small></span>
                    <span></span>
                  </div>
                  <div className="stock-card-grid anim-stagger">
                    {activeEntries.map(([t, info]) => (
                      <StockCard
                        key={t}
                        ticker={t}
                        info={info}
                        hasPub={!!pubsByTicker[t?.toUpperCase()]}
                        pnl={pnlOf(t, info.summary?.market || info.market)}
                        guruMap={guruMap}
                        isAdmin={isAdmin}
                        generating={generating}
                        genProgress={genProgress}
                        touchStyle={touchStyle}
                        openDetail={openDetail}
                        generateOne={generateOne}
                        openEdit={openEdit}
                        handleDelete={handleDelete}
                        handleGlobalDelete={handleGlobalDelete}
                        setPromoteTarget={setPromoteTarget}
                        handlePinToggle={handlePinToggle}
                      />
                    ))}
                  </div>
                </>
              )}
            </>
          )
        ) : (
          /* 상세화면 */
          <div>
            <button
              onClick={() => setView('list')}
              style={{
                position: 'fixed', bottom: 80, right: 16, zIndex: 100,
                background: 'var(--text)', color: 'var(--bg)',
                border: 'none', borderRadius: 24, padding: '10px 18px',
                fontSize: 13, fontWeight: 600, cursor: 'pointer',
                boxShadow: '0 2px 12px rgba(0,0,0,0.25)',
              }}
            >
              ← 목록으로
            </button>
            <ReportDetailHeader
              detail={detail}
              selected={selected}
              setSelected={setSelected}
              setView={setView}
              isAdmin={isAdmin}
              generating={generating}
              genProgress={genProgress}
              generateOne={generateOne}
              guruMap={guruMap}
              reportList={reportList}
            />
            {detailError && (
              <div role="alert" data-testid="report-detail-error"
                   style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', margin: '10px 0', padding: '8px 12px', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--color-error)', fontSize: 13 }}>
                <span>{detailError}</span>
                <button className="btn" style={{ flexShrink: 0 }}
                        onClick={() => setSelected(prev => ({ ...prev }))}>다시 시도</button>
              </div>
            )}
            <ReportDetailTabs
              key={selected.ticker}
              summary={detail.summary}
              ticker={selected.ticker}
              enrichedAt={detail.enriched_at}
              loading={loading}
              historyDates={reportList[selected.ticker]?.dates ?? []}
              historyMarket={reportList[selected.ticker]?.market ?? 'US'}
              onConsensusRefresh={(patched) => {
                setDetail(prev => ({ ...prev, summary: { ...prev.summary, ...patched } }))
                fetchList()
              }}
              onTabChange={(t) => trackEvent('report_tab_switch', { tab: t })}
              publications={pubsByTicker[selected.ticker?.toUpperCase()] || []}
            />
          </div>
        )}
      </div>

      {/* 종목 추가 FAB — 목록 화면에서만 */}
      {view === 'list' && activeTab !== 'others' && (
        <button className="fab" onClick={openAdd} title={activeTab === 'watchlist' ? '관심종목 추가' : '보유종목 추가'}>
          <Plus />
        </button>
      )}

      {modalOpen && (
        <StockModal
          stock={editing}
          mode={editing ? (editing.isWatch ? 'watchlist' : 'holding') : addMode}
          prefill={editing ? null : prefill}
          onSave={handleSave}
          onClose={() => { setModalOpen(false); setEditing(null) }}
        />
      )}
      {promoteTarget && (
        <PromoteModal
          ticker={promoteTarget.ticker}
          market={promoteTarget.market}
          onConfirm={handlePromote}
          onClose={() => setPromoteTarget(null)}
        />
      )}
    </div>
    </>
  )
}
