import { useState, useEffect, useRef, useCallback } from 'react'
import InvestorTrendSection from '../components/reports/InvestorTrendSection'
import api from '../api'
import Card from '../components/ui/Card'
import { ChangeBadge, MarketBadge } from '../components/ui/Badge'
import LoadingSpinner from '../components/LoadingSpinner'
import Skeleton from '../components/ui/Skeleton'
import { fmtPrice, fmtEokWon } from '../utils'
import { useToast } from '../components/Toast'
import { trackEvent } from '../utils/analytics'
import ReportDetailTabs from '../components/reports/ReportDetailTabs'
import useIsMobile from '../hooks/useIsMobile'
import useBodyScrollLock from '../hooks/useBodyScrollLock'
import useTrackedStocks from '../hooks/useTrackedStocks'
import { SketchEmpty, SketchError } from '../components/sketches'

const LIMIT = 20

const MARKETS = [['KR', '🇰🇷 국내'], ['US', '🇺🇸 해외']]
const METRICS = [['value', '거래대금'], ['volume', '거래량'], ['change', '등락률'], ['supply', '수급']]
const TYPES = [['all', '전체'], ['stock', '주식만'], ['etf', 'ETF']]

const fmtChange = (v) => {
  if (v == null) return <span style={{ color: 'var(--text-3)' }}>-</span>
  const color = v > 0 ? 'var(--up)' : v < 0 ? 'var(--down)' : 'var(--text-3)'
  const sign = v > 0 ? '+' : ''
  return <span style={{ color, fontVariantNumeric: 'tabular-nums' }}>{sign}{v.toFixed(2)}%</span>
}

const fmtVolume = (v) => (v == null ? '-' : Number(v).toLocaleString('ko-KR'))

// 순매수(수량, 부호 정수) — +/- 색상. 외국인/기관/개인 컬럼 공용.
const fmtNet = (v) => {
  if (v == null) return <span style={{ color: 'var(--text-3)' }}>-</span>
  const color = v > 0 ? 'var(--up)' : v < 0 ? 'var(--down)' : 'var(--text-3)'
  const sign = v > 0 ? '+' : ''
  return <span style={{ color, fontVariantNumeric: 'tabular-nums' }}>{sign}{Number(v).toLocaleString('ko-KR')}주</span>
}

const fmtTradingValue = (v, market) => {
  if (v == null) return '-'
  if (market === 'KR') return fmtEokWon(v / 1e8)  // KRW → 억 단위로 변환 후 억/조 표기
  return `$${Number(v).toLocaleString('en-US', { maximumFractionDigits: 0 })}`
}

const fmtTs = (ts) => {
  if (!ts) return null
  try {
    return new Date(ts).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
  } catch {
    return null
  }
}

const decodeHtml = (str) => {
  if (!str) return str
  const txt = document.createElement('textarea')
  txt.innerHTML = str
  return txt.value
}

export default function Ranking() {
  const { showToast } = useToast()
  const isMobile = useIsMobile()
  const [market, setMarket] = useState('KR')
  const [metric, setMetric] = useState('value')
  const [type, setType] = useState('all')

  const [items, setItems] = useState([])
  const [baseTs, setBaseTs] = useState(null)
  const [offset, setOffset] = useState(0)
  const [hasMore, setHasMore] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(false)

  const sentinelRef = useRef(null)
  const loadingRef = useRef(false)
  // B27 — reset 호출(마켓/지표/타입 전환)이 뮤텍스로 no-op되는 사이 옛 응답이 새 화면을
  // 덮던 레이스 가드. reset은 세대를 올려 뮤텍스를 우회하고, 응답 콜백은 자기 세대가
  // 최신일 때만 상태를 만진다(자동 회복 없이 고착되던 실측 버그, task#272 CONCERNS B27).
  const genRef = useRef(0)
  // 최초 로드만 진입 애니메이션 재생 — 필터 변경 재적재는 재생 생략(carryover-2)
  const [isFirstLoad, setIsFirstLoad] = useState(true)
  const hasLoadedOnceRef = useRef(false)

  // 종목 클릭 → 리서치 분기 모달 상태
  // detail: 스냅샷 리포트 / basic: 기본정보 + 관심추가 CTA
  const [modal, setModal] = useState(null)   // { row, mode: 'detail'|'basic', summary?, date?, enriched_at? }
  useBodyScrollLock(Boolean(modal))
  const [modalLoading, setModalLoading] = useState(false)
  const [adding, setAdding] = useState(false)

  // 관심종목 토글 데이터 계층은 useTrackedStocks가 소유(task#273 S2, ADR-0032) — stockMap
  // 키는 /api/stocks가 반환한 원본 ticker(백엔드가 upper()해 저장하므로 US도 이미 대문자,
  // KR은 숫자라 대소문자 이슈 없음 — GuruStats/GuruManagers 소비처와 동일 키 형태).
  const { stockMap, unknown: watchUnknown, pending, toggle } = useTrackedStocks()

  const isSupply = metric === 'supply'

  const fetchPage = useCallback((off, reset) => {
    // reset(마켓/지표/타입 전환)은 뮤텍스를 우회하고 세대를 올린다 — 무한스크롤 재호출만
    // 뮤텍스로 막는다(B27, 위 genRef 주석 참고).
    if (!reset && loadingRef.current) return
    if (reset) genRef.current += 1
    const myGen = genRef.current
    loadingRef.current = true
    setLoading(true)
    // 수급 뷰: 스크리닝 엔드포인트(외국인 보유율 desc, 서버 정렬). 그 외: 기존 랭킹.
    const req = metric === 'supply'
      ? api.get('/api/investor/screening', { params: { limit: LIMIT, offset: off } })
      : api.get('/api/rankings', { params: { market, metric, type, limit: LIMIT, offset: off } })
    req
      .then(({ data }) => {
        if (myGen !== genRef.current) return   // 낡은 세대 — 이후 reset이 이미 화면을 소유
        const rows = data.items || []
        setBaseTs(metric === 'supply' ? (data.latest_date ?? null) : (data.base_ts ?? null))
        setItems(prev => reset ? rows : [...prev, ...rows])
        setOffset(off + rows.length)
        setHasMore(rows.length === LIMIT)
        setError(false)
      })
      .catch(() => {
        if (myGen !== genRef.current) return
        setError(true)
      })
      .finally(() => {
        // 낡은 세대의 finally가 loadingRef를 열면 다음 무한스크롤 트리거와 겹쳐 이중 append가 난다.
        if (myGen !== genRef.current) return
        loadingRef.current = false
        setLoading(false)
      })
  }, [market, metric, type])

  // 수급은 KR 전용 — US로 전환 시 거래대금으로 폴백
  useEffect(() => {
    if (market === 'US' && metric === 'supply') setMetric('value')
  }, [market, metric])

  // 토글 변경 시 리셋 후 첫 페이지 로드
  useEffect(() => {
    setItems([])
    setOffset(0)
    setHasMore(true)
    setError(false)
    if (hasLoadedOnceRef.current) setIsFirstLoad(false)
    hasLoadedOnceRef.current = true
    fetchPage(0, true)
  }, [market, metric, type, fetchPage])

  // 무한 스크롤
  useEffect(() => {
    const el = sentinelRef.current
    if (!el) return
    const obs = new IntersectionObserver((entries) => {
      if (entries[0].isIntersecting && hasMore && !loadingRef.current && items.length > 0) {
        fetchPage(offset, false)
      }
    }, { rootMargin: '200px' })
    obs.observe(el)
    return () => obs.disconnect()
  }, [hasMore, items.length, offset, fetchPage])

  // 모달 세대(B49, task#379) — 클릭·닫기가 세대를 올리고, 응답은 자기 세대가 최신일 때만
  // 모달·스피너를 만진다(닫은 모달 재오픈 · A→B 클릭 시 B 모달에 A 리포트 · A의 finally가 B 스피너를 끔).
  const modalGenRef = useRef(0)

  // 클릭 시 스냅샷 가용 여부로 분기: 있으면 리서치 리포트 모달, 없으면 기본정보 모달 + 관심추가 CTA.
  const onRowClick = (row) => {
    const myGen = ++modalGenRef.current
    trackEvent('ranking_row_click', { ticker: row.ticker, market })
    setModal({ row, mode: 'basic' })
    setModalLoading(true)
    // 최신 스냅샷 날짜 조회 (history는 날짜 오름차순)
    api.get(`/api/report/${row.ticker}/history`)
      .then(({ data }) => {
        const dated = (data || []).filter(d => d.has_snapshot)
        const latest = dated.length ? dated[dated.length - 1].date : null
        if (!latest) return null
        return api.get(`/api/report/${row.ticker}/${latest}`).then(({ data }) => ({ data, date: latest }))
      })
      .then((res) => {
        if (myGen !== modalGenRef.current) return
        if (res && res.data?.summary) {
          setModal({ row, mode: 'detail', summary: res.data.summary, date: res.date, enriched_at: res.data.enriched_at || null })
        }
        // res 없으면 basic 모드 유지
      })
      .catch(() => { /* 404 등 → basic 모드 유지 */ })
      .finally(() => { if (myGen === modalGenRef.current) setModalLoading(false) })
  }

  const closeModal = () => { modalGenRef.current += 1; setModal(null); setModalLoading(false) }

  // watchlist 추가 payload (모달 추가 · 행 토글 공유) — 행 데이터에서 파생한다(ADR-0032 §결정 3).
  // 컴포넌트 market 상태는 row.exchange가 없을 때(수급 스크리닝 행)만 폴백으로 쓴다 — 컴포넌트
  // 상태를 읽으면 B27(마켓 토글 레이스) 창에서 KR 행이 US로 영구 저장된다.
  const watchPayload = (row) => {
    const isUs = row.exchange ? row.exchange === 'US' : market === 'US'
    return {
      ticker: row.ticker,
      name: row.name || row.ticker,
      market: isUs ? 'US' : 'KR',
      // 수급 스크리닝 행은 exchange·is_etf가 없다(investor.py:_serialize_screening) →
      // KR·'KS'로 떨어지며 이는 기존 동작과 동일(보존, ADR-0032 §결정 4).
      exchange: isUs ? '' : (row.exchange || 'KS'),
      security_type: row.is_etf ? 'ETF' : 'EQUITY',
    }
  }

  // 기본정보 모달의 '관심종목 추가' — 훅 toggle(POST 전용)로 위임. 실패 토스트는 훅이
  // 자체로 띄우므로(re-throw 없음) 여기선 성공(true)일 때만 성공 토스트+모달 닫기.
  const addToWatchlist = async (row) => {
    setAdding(true)
    const ok = await toggle(watchPayload(row), false)
    setAdding(false)
    if (ok) {
      showToast(`${row.ticker} 관심종목에 추가됐습니다.\n리포트는 새벽 자동 생성 파이프라인이 만듭니다.`)
      closeModal()
    }
  }

  // 행 별표 토글 — 등록 시 DELETE, 미등록 시 POST(훅 toggle에 위임). 행 클릭(모달)과 분리.
  const toggleWatch = async (row, e) => {
    e.stopPropagation()
    if (watchUnknown) return   // 모름 — 어느 쪽으로 추측해도 절반은 틀린다(B10)
    const isWatched = stockMap[row.ticker] === 'watchlist'
    const ok = await toggle(watchPayload(row), isWatched)
    if (ok) {
      trackEvent('ranking_watch_toggle', { ticker: row.ticker, market, action: isWatched ? 'remove' : 'add' })
      showToast(isWatched ? `${row.ticker} 관심종목에서 제거됐습니다.` : `${row.ticker} 관심종목에 추가됐습니다.`)
    }
  }

  // 행 끝 별표 버튼 — ★ 등록 / ☆ 미등록. 보유 종목은 액션이 무의미하므로 표식만 렌더하고
  // 버튼을 두지 않는다(CONTEXT 「추적 상태」 일반화 규칙). 분기 순서는 구루 WatchlistBtn과
  // 동일: unknown → holding → watchlist → none.
  const renderStar = (row) => {
    if (watchUnknown) {
      const label = '관심종목 상태를 불러오지 못했습니다'
      return (
        <button
          onClick={(e) => toggleWatch(row, e)}
          disabled
          title={label}
          aria-label={label}
          style={{
            background: 'none', border: 'none', cursor: 'not-allowed', padding: 0,
            fontSize: 16, lineHeight: 1, justifySelf: 'center',
            color: 'var(--text-3)', opacity: 0.4,
          }}
        >☆</button>
      )
    }
    if (stockMap[row.ticker] === 'holding') {
      // 260px minmax 카드 헤더에서 순위·이름·ETF 배지·티커와 폭을 다투므로 1줄 고정(nowrap)
      // + 압축 방지(flexShrink:0). 라벨은 구루 .guru-wl-held 관례("보유중")를 따른다.
      return (
        <span style={{
          justifySelf: 'center', flexShrink: 0, whiteSpace: 'nowrap',
          fontSize: 10, color: 'var(--text-3)',
        }}>보유중</span>
      )
    }
    const on = stockMap[row.ticker] === 'watchlist'
    const busy = pending.has(row.ticker)
    const label = on ? '관심종목에서 제거' : '관심종목 추가'
    return (
      <button
        onClick={(e) => toggleWatch(row, e)}
        disabled={busy}
        title={label}
        aria-label={label}
        style={{
          background: 'none', border: 'none',
          cursor: 'pointer', padding: 0,
          fontSize: 16, lineHeight: 1, justifySelf: 'center',
          color: on ? 'var(--accent)' : 'var(--text-3)',
          opacity: busy ? 0.4 : 1,
        }}
      >{on ? '★' : '☆'}</button>
    )
  }

  // 수급 baseTs는 ISO 날짜(latest_date)라 날짜만, 그 외는 기존 datetime 라벨.
  const tsLabel = isSupply ? baseTs : fmtTs(baseTs)
  // 수급은 KR 전용이라 US에서는 metric 토글에서 숨김.
  const metricOptions = market === 'US' ? METRICS.filter(([v]) => v !== 'supply') : METRICS

  const Toggle = ({ options, value, onChange }) => (
    <div className="tabs" style={{ width: 'fit-content' }}>
      {options.map(([val, label]) => (
        <button key={val} className={value === val ? 'is-active' : ''} onClick={() => onChange(val)}>{label}</button>
      ))}
    </div>
  )

  // 종목 카드 셸 — 순위 뱃지 + 종목명/ticker + 별표. 본문은 모드별 children.
  // 클릭 시 onRowClick(모달). 기존 Card(ui) 재사용으로 hover·서피스 통일.
  const RankCard = ({ rank, row, children }) => (
    <Card
      hover
      padding="sm"
      className={isFirstLoad ? 'anim-fade-up' : ''}
      onClick={() => onRowClick(row)}
      style={{ display: 'flex', flexDirection: 'column', gap: 8 }}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
        <span style={{
          flexShrink: 0, minWidth: 22, height: 22, padding: '0 6px',
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          borderRadius: 6, background: 'var(--bg-elev-2)', border: '1px solid var(--border)',
          color: 'var(--text-3)', fontWeight: 700, fontSize: 12, fontVariantNumeric: 'tabular-nums',
        }}>{rank}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
            <span style={isMobile
              ? { color: 'var(--text)', fontWeight: 600, overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', wordBreak: 'break-word', minWidth: 0 }
              : { color: 'var(--text)', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{row.name || row.ticker}</span>
            {row.is_etf && (
              <span style={{ fontSize: 9, padding: '0 4px', borderRadius: 3, background: 'var(--tag-etf-bg)', color: 'var(--tag-etf-color)', border: '1px solid var(--tag-etf-border)' }}>ETF</span>
            )}
          </div>
          <span style={{ display: 'block', fontSize: 10, color: 'var(--text-3)' }}>{row.ticker}</span>
        </div>
        {renderStar(row)}
      </div>
      {children}
    </Card>
  )

  // 카드 본문 라벨/값 한 줄
  const statRow = (label, val) => (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12 }}>
      <span style={{ color: 'var(--text-3)' }}>{label}</span>
      <span style={{ color: 'var(--text-2)', fontVariantNumeric: 'tabular-nums' }}>{val}</span>
    </div>
  )

  return (
    <div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', marginBottom: 12 }}>
        <Toggle options={MARKETS} value={market} onChange={setMarket} />
        <Toggle options={metricOptions} value={metric} onChange={setMetric} />
        {!isSupply && <Toggle options={TYPES} value={type} onChange={setType} />}
        {tsLabel && (
          <span style={{ fontSize: 11, color: 'var(--text-3)', marginLeft: 'auto' }}>기준 {tsLabel}</span>
        )}
      </div>

      {/* 카드 그리드 — PC 멀티컬럼/모바일 1~2열 자동 줄바꿈, 모든 카드 동일 크기 */}
      <div className={isFirstLoad ? 'anim-stagger' : ''} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 10 }}>
        {isSupply ? items.map((row, i) => (
          <RankCard key={`${row.ticker}-${i}`} rank={i + 1} row={row}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 8, borderTop: '1px solid var(--border)' }}>
              {statRow('외국인 보유율', row.foreign_hold_ratio == null ? '-' : `${row.foreign_hold_ratio.toFixed(2)}%`)}
              {statRow('외국인', fmtNet(row.foreign_net))}
              {statRow('기관', fmtNet(row.organ_net))}
              {statRow('개인', fmtNet(row.individual_net))}
            </div>
          </RankCard>
        )) : items.map((row) => (
          <RankCard key={`${row.ticker}-${row.rank}`} rank={row.rank} row={row}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap' }}>
              <span style={{ color: 'var(--text)', fontWeight: 700, fontSize: 16, fontVariantNumeric: 'tabular-nums' }}>{fmtPrice(row.price, market)}</span>
              {/* eco: ChangeBadge 재사용 — DashboardCard 헤드라인 변동률과 동일 패턴 */}
              <ChangeBadge value={row.change_pct} />
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 8, borderTop: '1px solid var(--border)' }}>
              {statRow('거래대금', fmtTradingValue(row.trading_value, market))}
              {statRow('거래량', fmtVolume(row.trading_volume))}
            </div>
          </RankCard>
        ))}
      </div>

      {loading && items.length === 0 && <Skeleton variant="card" count={6} />}

      {loading && items.length > 0 && <LoadingSpinner label="불러오는 중입니다." size={20} style={{ padding: 24 }} />}

      {!loading && error && (
        <div style={{ textAlign: 'center', padding: 32, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
          <div className="sketch-draw" style={{ color: 'var(--text-3)' }}><SketchError size={140} /></div>
          <span style={{ color: 'var(--color-error)', fontSize: 13 }}>랭킹을 불러오지 못했습니다.</span>
        </div>
      )}

      {!loading && !error && items.length === 0 && (
        <div style={{ textAlign: 'center', padding: 32, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
          <div className="sketch-draw" style={{ color: 'var(--text-3)' }}><SketchEmpty size={140} /></div>
          <span style={{ color: 'var(--text-3)', fontSize: 13 }}>표시할 랭킹이 없습니다.</span>
        </div>
      )}

      {/* 무한 스크롤 센티넬 */}
      <div ref={sentinelRef} style={{ height: 1 }} />

      {modal && (
        <div className="modal-overlay" onMouseDown={e => { if (e.target === e.currentTarget) closeModal() }}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 720, width: '100%' }}>
            {modalLoading ? (
              <LoadingSpinner label="리서치 불러오는 중입니다." style={{ padding: 32 }} />
            ) : modal.mode === 'detail' && modal.summary ? (
              <ResearchDetail
                summary={modal.summary}
                ticker={modal.row.ticker}
                date={modal.date}
                enriched_at={modal.enriched_at}
                onClose={closeModal}
              />
            ) : (
              <BasicInfo
                row={modal.row}
                market={market}
                adding={adding}
                onAdd={() => addToWatchlist(modal.row)}
                onClose={closeModal}
              />
            )}
          </div>
        </div>
      )}
    </div>
  )
}

// 스냅샷 보유 종목: 기존 리포트 표시 컴포넌트 재사용 (Reports.jsx 상세화면 구성과 동일)
function ResearchDetail({ summary, ticker, date, enriched_at, onClose }) {
  const market = summary.market
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 10 }}>
        <div>
          <div>
            <span style={{ color: 'var(--text)', fontWeight: 700, fontSize: 17 }}>{summary.shared_name || summary.name || ticker}</span>
            <span style={{ color: 'var(--text-3)', fontSize: 13, marginLeft: 6 }}>({ticker})</span>
            {/* eco: MarketBadge 재사용 — 수기 KR/US 필과 동일 톤(색 무변경) */}
            <span style={{ marginLeft: 6 }}><MarketBadge market={market} /></span>
            {date && <span style={{ color: 'var(--text-3)', fontSize: 11, marginLeft: 8 }}>{date}</span>}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', marginTop: 6 }}>
            {summary.price != null && (
              <span style={{ color: 'var(--text)', fontSize: 16, fontWeight: 700 }}>{fmtPrice(summary.price, market)}</span>
            )}
            {summary.drop_from_high_20d != null && (
              <span style={{
                fontSize: 11, padding: '2px 7px', borderRadius: 3,
                background: summary.drop_from_high_20d >= 0 ? 'var(--up-soft)' : 'var(--down-soft)',
                color: summary.drop_from_high_20d >= 0 ? 'var(--up)' : 'var(--down)',
              }}>
                {summary.drop_from_high_20d < -10 && '⚠ '}
                20일고점 {summary.drop_from_high_20d >= 0 ? '+' : ''}{summary.drop_from_high_20d.toFixed(1)}%
              </span>
            )}
            {summary.sector && (
              <span style={{ color: 'var(--accent)', fontSize: 11, background: 'var(--bg-elev-2)', padding: '2px 7px', borderRadius: 3 }}>
                {summary.sector}{summary.industry ? ` / ${summary.industry}` : ''}
              </span>
            )}
            {summary.per != null && (
              <span style={{ color: 'var(--text-3)', fontSize: 11, background: 'var(--bg-elev-2)', padding: '2px 7px', borderRadius: 3 }}>
                PER {summary.per.toFixed(1)}
                {summary.forward_per != null && <span style={{ marginLeft: 4 }}>/ Fwd {summary.forward_per.toFixed(1)}</span>}
              </span>
            )}
            {summary.pbr != null && (
              <span style={{ color: 'var(--text-3)', fontSize: 11, background: 'var(--bg-elev-2)', padding: '2px 7px', borderRadius: 3 }}>PBR {summary.pbr.toFixed(2)}</span>
            )}
          </div>
        </div>
        <button onClick={onClose} className="btn" style={{ flexShrink: 0 }}>닫기</button>
      </div>

      <ReportDetailTabs
        key={ticker}
        summary={summary}
        ticker={ticker}
        enrichedAt={enriched_at}
        historyDates={[]}
      />
    </div>
  )
}

// 스냅샷 미보유 종목: 랭킹 행 데이터로 구성한 기본정보 + 관심추가 CTA
// named export = 테스트 접근용(페이지 파일 관례) — 뉴스 3상태(미조회·0건·실패)를 직접 재기 위함.
export function BasicInfo({ row, market, adding, onAdd, onClose }) {
  // ⚠️ 상태는 셋이다 — `null`=미조회(로딩 중) · `[]`=조회 성공 0건 · `newsFailed`=조회 실패.
  // 실패를 `[]`로 붕괴시키면 화면이 「관련 뉴스가 없습니다」라고 **단정**하는데 그것은 사실이 아니라
  // *물어보지 못한 것*이고, 사용자는 그 종목에 뉴스가 없다고 읽어 다른 소스를 찾지 않는다(B76 동종·
  // task#307). 실패는 캐시하지 않는다 — 다음 마운트가 재시도한다.
  const [news, setNews] = useState(null)
  const [newsFailed, setNewsFailed] = useState(false)
  useEffect(() => {
    let cancelled = false
    setNews(null)
    setNewsFailed(false)
    api.get(`/api/stocks/${row.ticker}/news`, { params: { market: row.market || market || 'US' } })
      .then(({ data }) => { if (!cancelled) setNews(data.news || []) })
      .catch((e) => {
        if (cancelled) return
        console.warn('[Ranking] 뉴스 조회 실패 — 「없음」과 구별해 표시:', e)
        setNewsFailed(true)
      })
    return () => { cancelled = true }
  }, [row.ticker, row.market, market])

  const rows = [
    ['현재가', fmtPrice(row.price, market)],
    ['등락률', fmtChange(row.change_pct)],
    ['거래대금', fmtTradingValue(row.trading_value, market)],
    ['거래량', fmtVolume(row.trading_volume)],
    ['시가총액', fmtTradingValue(row.market_cap, market)],
  ]
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 4 }}>
        <div>
          <span style={{ color: 'var(--text)', fontWeight: 700, fontSize: 17 }}>{row.name || row.ticker}</span>
          {row.is_etf && (
            <span style={{ fontSize: 9, marginLeft: 6, padding: '0 4px', borderRadius: 3, background: 'var(--tag-etf-bg)', color: 'var(--tag-etf-color)', border: '1px solid var(--tag-etf-border)' }}>ETF</span>
          )}
          <div style={{ color: 'var(--text-3)', fontSize: 12, marginTop: 2 }}>{row.ticker}</div>
        </div>
        <button onClick={onClose} className="btn" style={{ flexShrink: 0 }}>닫기</button>
      </div>

      <p style={{ fontSize: 12, color: 'var(--text-3)', margin: '4px 0 14px' }}>아직 생성된 리서치 리포트가 없습니다.</p>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 18 }}>
        {rows.map(([label, val]) => (
          <div key={label} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 13, borderBottom: '1px solid var(--border)', paddingBottom: 6 }}>
            <span style={{ color: 'var(--text-3)' }}>{label}</span>
            <span style={{ color: 'var(--text-2)', fontVariantNumeric: 'tabular-nums' }}>{val}</span>
          </div>
        ))}
      </div>

      <div style={{ marginBottom: 18 }}>
        <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--accent)', marginBottom: 8 }}>뉴스</div>
        {newsFailed ? (
          <p data-testid="ranking-news-error" style={{ fontSize: 12, color: 'var(--color-error)', margin: 0 }}>뉴스를 불러오지 못했습니다.</p>
        ) : news === null ? (
          <p style={{ fontSize: 12, color: 'var(--text-3)', margin: 0 }}>뉴스 불러오는 중…</p>
        ) : news.length === 0 ? (
          <p style={{ fontSize: 12, color: 'var(--text-3)', margin: 0 }}>관련 뉴스가 없습니다.</p>
        ) : (
          <ul style={{ margin: 0, padding: '0 0 0 16px', fontSize: 12, lineHeight: 1.8 }}>
            {news.map((item, i) => (
              <li key={i}>
                <a href={item.link} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', textDecoration: 'none' }}>{decodeHtml(item.title)}</a>
                <span style={{ color: 'var(--text-3)', marginLeft: 6 }}>— {item.publisher} ({item.published_at})</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <button className="btn btn-primary" onClick={onAdd} disabled={adding} style={{ width: '100%' }}>
        {adding ? '추가 중…' : '관심종목 추가'}
      </button>

      {(row.market || market) === 'KR' && <InvestorTrendSection ticker={row.ticker} />}
    </div>
  )
}

// 수급 추이 차트 (KR 전용): 외국인/기관/개인 누적 순매수(좌축) + 외국인 보유율(우축) dual-axis.
// 종목 클릭 모달(ResearchDetail·BasicInfo) 하단에 렌더. US 종목은 호출부에서 미렌더.
// InvestorTrendSection은 components/reports/InvestorTrendSection.jsx로 분리(랭킹·리포트 상세 공유)
