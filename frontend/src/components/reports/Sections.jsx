import { fmtPrice as fmt } from '../../utils'
import { computePeerPremiums, SectionTitle } from './reportUtils.jsx'
import KeyResourceChart, { splitMetricsForRender } from './KeyResourceChart.jsx'
import { GlossaryText } from '../Glossary.jsx'

export function decodeHtml(str) {
  if (!str) return str
  const txt = document.createElement('textarea')
  txt.innerHTML = str
  return txt.value
}

export function ReportSectionText({ title, text }) {
  if (!text) return null
  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle>{title}</SectionTitle>
      <p style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.8, margin: 0, whiteSpace: 'pre-wrap' }}><GlossaryText text={text} /></p>
    </div>
  )
}

const EDGE_POSITION_COLOR = { 우위: 'var(--color-success)', 열위: 'var(--color-error)', 동등: 'var(--text-3)' }

export function ReportSectionCompetitors({ competitors, market, ticker, competitor_edge }) {
  if (!competitors?.length) return null
  const fmtMC = (mc) => {
    if (mc == null) return '—'
    if (market === 'KR') {
      if (mc >= 1e12) return `${(mc / 1e12).toFixed(1)}조`
      if (mc >= 1e8) return `${(mc / 1e8).toFixed(0)}억`
      return `${(mc / 1e4).toFixed(0)}만`
    }
    if (mc >= 1e12) return `${(mc / 1e12).toFixed(1)}T`
    if (mc >= 1e9) return `${(mc / 1e9).toFixed(1)}B`
    return `${(mc / 1e6).toFixed(0)}M`
  }
  const premiums = computePeerPremiums(competitors)
  const hasRd = competitors.some(c => c.rd_intensity != null)
  const competitorByTicker = Object.fromEntries(competitors.map(c => [c.ticker, c]))

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle>🏢 사업영역 & 시장순위</SectionTitle>
      {premiums.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
          {premiums.map(({ metric, pct, discount }) => (
            <span key={metric} className="mono tnum" style={{
              fontSize: 11,
              fontWeight: 700,
              padding: '3px 8px',
              borderRadius: 4,
              color: discount ? 'var(--color-success)' : 'var(--warn)',
              background: discount ? 'var(--color-success-soft)' : 'var(--warn-soft)',
            }}>
              {metric} {pct >= 0 ? '+' : ''}{pct}% {discount ? '할인' : '할증'}
            </span>
          ))}
        </div>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 8 }}>
        {competitors.map((c, i) => {
          const isSelf = c.is_self || c.ticker === ticker
          const ytdPos = c.ytd_return != null && c.ytd_return >= 0
          const ytdColor = c.ytd_return != null ? (ytdPos ? 'var(--up)' : 'var(--down)') : 'var(--text-3)'
          const mcStr = c.market_cap ? (market === 'KR' ? `₩${fmtMC(c.market_cap)}` : `$${fmtMC(c.market_cap)}`) : '—'
          const rankColor = i === 0 ? '#F59E0B' : i === 1 ? '#94A3B8' : i === 2 ? '#C07842' : 'var(--border)'
          return (
            <div key={i} style={{
              background: isSelf ? 'var(--bg-elev-2)' : 'var(--bg-elev)',
              borderRadius: 10,
              padding: '10px 14px',
              borderLeft: `3px solid ${rankColor}`,
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
            }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                  <span style={{ fontSize: 11, fontWeight: 800, color: rankColor, flexShrink: 0, minWidth: 12 }}>{i + 1}</span>
                  <span style={{ fontWeight: isSelf ? 700 : 600, fontSize: 13, color: 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {c.name || c.ticker}
                  </span>
                  {isSelf && <span style={{ fontSize: 9, color: 'var(--accent)', background: 'color-mix(in srgb, var(--accent) 15%, transparent)', padding: '2px 6px', borderRadius: 4, flexShrink: 0, fontWeight: 700, letterSpacing: '0.02em' }}>기준</span>}
                </div>
                <span style={{ fontSize: 11, color: 'var(--text-3)', flexShrink: 0, fontWeight: 500 }}>{c.ticker}</span>
              </div>
              <div className="mono tnum" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingLeft: 19 }}>
                <span style={{ fontSize: 12, color: 'var(--text-2)' }}>{fmt(c.price, market)}</span>
                <span style={{ fontSize: 11, color: 'var(--text-3)' }}>{mcStr}</span>
                <span style={{ fontSize: 12, color: ytdColor, fontWeight: 700 }}>
                  {c.ytd_return != null ? `${ytdPos ? '+' : ''}${c.ytd_return.toFixed(1)}%` : '—'}
                </span>
              </div>
              {(c.per != null || c.pbr != null || c.psr != null || c.ev_ebitda != null || hasRd) && (
                <div className="mono tnum" style={{ display: 'flex', gap: 8, paddingLeft: 19, flexWrap: 'wrap' }}>
                  {c.per != null && (
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>PER {c.per.toFixed(1)}</span>
                  )}
                  {c.pbr != null && (
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>PBR {c.pbr.toFixed(2)}</span>
                  )}
                  {c.psr != null && (
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>PSR {c.psr.toFixed(2)}</span>
                  )}
                  {c.ev_ebitda != null && (
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>EV/EBITDA {c.ev_ebitda.toFixed(1)}</span>
                  )}
                  {hasRd && (
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>R&D {c.rd_intensity != null ? `${c.rd_intensity.toFixed(1)}%` : '—'}</span>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>
      {competitor_edge && (competitor_edge.axis || competitor_edge.one_liner || competitor_edge.entries?.length > 0) && (
        <div style={{ marginTop: 14 }}>
          {competitor_edge.axis && (
            <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', marginBottom: 8 }}>
              비교축 · {competitor_edge.axis}
            </div>
          )}
          {competitor_edge.entries?.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: competitor_edge.one_liner ? 10 : 0 }}>
              {competitor_edge.entries.map((e, i) => {
                const match = competitorByTicker[e.ticker]
                const posColor = EDGE_POSITION_COLOR[e.position] || 'var(--text-3)'
                return (
                  <div key={i} style={_FACTOR_LINE}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 2 }}>
                      <span style={_FACTOR_TITLE}>{e.name || match?.name || e.ticker}</span>
                      {e.ticker && <span style={{ fontSize: 10, color: 'var(--text-3)' }}>{e.ticker}</span>}
                      {e.position && <span style={_CHIP(posColor)}>{e.position}</span>}
                    </div>
                    {e.edge && <div style={_FACTOR_DESC}><GlossaryText text={e.edge} /></div>}
                  </div>
                )
              })}
            </div>
          )}
          {competitor_edge.one_liner && (
            <div style={{ fontSize: 12, color: 'var(--text)', lineHeight: 1.7, padding: '8px 12px', background: 'var(--bg-elev-2)', borderRadius: 6, borderLeft: '3px solid var(--accent)' }}>
              💡 <GlossaryText text={competitor_edge.one_liner} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function ReportSectionNews({ disclosures, news }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle>📰 최근 공시 & 뉴스</SectionTitle>
      {disclosures && (
        <p style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.8, margin: '0 0 10px' }}>{disclosures}</p>
      )}
      {news?.length > 0 ? (
        <ul style={{ margin: 0, padding: '0 0 0 16px', fontSize: 12, lineHeight: 1.8 }}>
          {news.map((item, i) => (
            <li key={i}>
              <a href={item.link} target="_blank" rel="noreferrer"
                 style={{ color: 'var(--accent)', textDecoration: 'none' }}>{decodeHtml(item.title)}</a>
              <span style={{ color: 'var(--text-3)', marginLeft: 6 }}>
                — {item.publisher} ({item.published_at})
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p style={{ color: 'var(--text-3)', fontSize: 12 }}>_(뉴스 없음)_</p>
      )}
    </div>
  )
}

// ── 구조화 데이터 섹션 (신규 스키마, 레거시 string 폴백 포함) ──────────────────

const _FACTOR_LINE = { paddingLeft: 12, borderLeft: '2px solid var(--border)', marginBottom: 0 }
const _FACTOR_TITLE = { fontSize: 12, fontWeight: 600, color: 'var(--text)', marginBottom: 2 }
const _FACTOR_DESC = { fontSize: 12, color: 'var(--text-2)', lineHeight: 1.6 }
export const _CHIP = (color) => ({ fontSize: 10, fontWeight: 700, padding: '1px 6px', borderRadius: 3, background: 'var(--bg-elev-2)', color })

// 빈 오브젝트({}) 가드 — 각 섹션이 실제로 렌더하는 필드 기준. ReportDetailTabs 그룹 헤더 조건도 이 헬퍼를 재사용.
export function hasMoatContent(moat) {
  if (!moat) return false
  if (typeof moat === 'string') return true
  return !!(moat.rating || moat.rating_source || moat.summary || moat.factors?.length)
}

export function hasKeyResourceContent(key_resource) {
  if (!key_resource) return false
  if (typeof key_resource === 'string') return true
  return !!(key_resource.resource || key_resource.thesis || key_resource.metrics?.length || key_resource.drivers?.length || key_resource.one_liner)
}

export function hasGrowthPlanContent(growth_plan) {
  if (!growth_plan) return false
  if (typeof growth_plan === 'string') return true
  return !!(growth_plan.strategy || growth_plan.initiatives?.length)
}

export function hasRisksContent(risks) {
  if (!risks) return false
  if (typeof risks === 'string') return true
  return !!(risks.factors?.length)
}

export function MoatSection({ moat }) {
  if (!hasMoatContent(moat)) return null
  if (typeof moat === 'string') return <ReportSectionText title="🏰 경제적 해자" text={moat} />

  const RATING = {
    wide:   { label: 'Wide Moat',   color: 'var(--color-success)' },
    narrow: { label: 'Narrow Moat', color: 'var(--warn)' },
    none:   { label: 'No Moat',     color: 'var(--color-error)' },
  }
  const rc = RATING[moat.rating] || { label: moat.rating || '', color: 'var(--text-3)' }

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle right={<>
        {moat.rating && <span style={_CHIP(rc.color)}>{rc.label}</span>}
        {moat.rating_source && <span style={{ fontSize: 10, color: 'var(--text-3)' }}>by {moat.rating_source}</span>}
      </>}>🏰 경제적 해자</SectionTitle>
      {moat.summary && <p style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.7, margin: '0 0 10px' }}><GlossaryText text={moat.summary} /></p>}
      {moat.factors?.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {moat.factors.map((f, i) => (
            <div key={i} style={_FACTOR_LINE}>
              <div style={_FACTOR_TITLE}>{f.title}</div>
              <div style={_FACTOR_DESC}><GlossaryText text={f.description} /></div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function _keyResourcePeriods(metrics) {
  const set = new Set()
  metrics.forEach(m => (m.series || []).forEach(p => p?.period && set.add(p.period)))
  return Array.from(set).sort()
}

export function KeyResourceSection({ key_resource }) {
  if (!key_resource) return null
  if (typeof key_resource === 'string') return <ReportSectionText title="🔑 핵심 자원" text={key_resource} />

  const hasMetrics = key_resource.metrics?.length > 0
  const hasDrivers = key_resource.drivers?.length > 0
  if (!key_resource.resource && !key_resource.thesis && !hasMetrics && !hasDrivers && !key_resource.one_liner) return null

  const { chartMetrics, tableMetrics } = hasMetrics
    ? splitMetricsForRender(key_resource.metrics)
    : { chartMetrics: [], tableMetrics: [] }
  const tablePeriods = _keyResourcePeriods(tableMetrics)

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle>🔑 핵심 자원</SectionTitle>
      {key_resource.resource && (
        <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)', marginBottom: 4 }}>{key_resource.resource}</div>
      )}
      {key_resource.thesis && (
        <p style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.7, margin: '0 0 10px' }}><GlossaryText text={key_resource.thesis} /></p>
      )}
      {chartMetrics.length > 0 && <KeyResourceChart metrics={chartMetrics} />}
      {tableMetrics.length > 0 && tablePeriods.length > 0 && (
        <div className="table-mobile-wrap" style={{ marginBottom: 12 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                <th style={{ padding: '5px 8px', color: 'var(--text-3)', fontWeight: 600, textAlign: 'left', whiteSpace: 'nowrap' }}>지표</th>
                {tablePeriods.map(p => (
                  <th key={p} style={{ padding: '5px 8px', color: 'var(--text-3)', fontWeight: 600, textAlign: 'right', whiteSpace: 'nowrap' }}>{p}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tableMetrics.map((m, i) => {
                const byPeriod = {}
                ;(m.series || []).forEach(p => { if (p?.period) byPeriod[p.period] = p.value })
                return (
                  <tr key={i} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '6px 8px', color: 'var(--text)' }}>{m.label}{m.unit ? ` (${m.unit})` : ''}</td>
                    {tablePeriods.map(p => (
                      <td key={p} className="mono tnum" style={{ padding: '6px 8px', textAlign: 'right', color: 'var(--text)', whiteSpace: 'nowrap' }}>
                        {byPeriod[p] != null ? byPeriod[p] : '—'}
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {hasDrivers && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 10 }}>
          {key_resource.drivers.map((d, i) => (
            <div key={i} style={_FACTOR_LINE}>
              <div style={_FACTOR_TITLE}>{d.title}</div>
              <div style={_FACTOR_DESC}><GlossaryText text={d.description} /></div>
            </div>
          ))}
        </div>
      )}
      {key_resource.one_liner && (
        <div style={{ fontSize: 12, color: 'var(--text)', lineHeight: 1.7, padding: '8px 12px', background: 'var(--bg-elev-2)', borderRadius: 6, borderLeft: '3px solid var(--accent)' }}>
          💡 <GlossaryText text={key_resource.one_liner} />
        </div>
      )}
    </div>
  )
}

const STATUS_CFG = {
  launched:  { label: '출시',    color: 'var(--color-success)' },
  phase3:    { label: '3단계', color: 'var(--color-info)' },
  phase2:    { label: '2단계', color: 'var(--data-2)' },
  announced: { label: '발표',    color: 'var(--warn)' },
  completed: { label: '완료',    color: 'var(--text-3)' },
}

export function GrowthPlanSection({ growth_plan }) {
  if (!hasGrowthPlanContent(growth_plan)) return null
  if (typeof growth_plan === 'string') return <ReportSectionText title="🌱 장기 성장 계획" text={growth_plan} />

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle>🌱 장기 성장 계획</SectionTitle>
      {growth_plan.strategy && (
        <p style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.7, margin: '0 0 10px' }}><GlossaryText text={growth_plan.strategy} /></p>
      )}
      {growth_plan.initiatives?.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {growth_plan.initiatives.map((item, i) => {
            const sc = STATUS_CFG[item.status] || {}
            return (
              <div key={i} style={_FACTOR_LINE}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 2 }}>
                  <span style={_FACTOR_TITLE}>{item.title}</span>
                  {(item.label || item.status) && <span style={_CHIP(sc.color || 'var(--text-3)')}>{item.label || sc.label || item.status}</span>}
                  {item.timeline && <span style={{ fontSize: 10, color: 'var(--text-3)' }}>{item.timeline}</span>}
                </div>
                <div style={_FACTOR_DESC}><GlossaryText text={item.description} /></div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

const SEVERITY_CFG = {
  high:   'var(--color-error)',
  medium: 'var(--warn)',
  low:    'var(--color-info)',
}

export function RisksSection({ risks }) {
  if (!hasRisksContent(risks)) return null
  if (typeof risks === 'string') return <ReportSectionText title="⚠️ 리스크" text={risks} />

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle>⚠️ 리스크</SectionTitle>
      {risks.factors?.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {risks.factors.map((f, i) => {
            const borderColor = SEVERITY_CFG[f.severity] || 'var(--border)'
            return (
              <div key={i} style={{ ...(_FACTOR_LINE), borderLeft: `2px solid ${borderColor}` }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 2 }}>
                  {f.category && <span style={_CHIP(borderColor)}>{f.category}</span>}
                  <span style={_FACTOR_TITLE}>{f.title}</span>
                </div>
                <div style={_FACTOR_DESC}><GlossaryText text={f.description} /></div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

const IMPACT_COLOR = { positive: 'var(--color-success)', negative: 'var(--color-error)', neutral: 'var(--text-3)' }

export function RecentDisclosuresSection({ disclosures, news }) {
  if (!disclosures || typeof disclosures === 'string') {
    return <ReportSectionNews disclosures={disclosures} news={news} />
  }

  const vsColor = (s) => !s ? 'var(--text-3)' : s.startsWith('+') ? 'var(--up)' : s.startsWith('-') ? 'var(--down)' : 'var(--text-3)'

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle right={disclosures.period && <span style={{ fontSize: 10, fontWeight: 700, padding: '2px 7px', borderRadius: 4, background: 'var(--bg-elev-2)', color: 'var(--text-2)' }}>{disclosures.period}</span>}>
        📰 최근 공시 & 뉴스
      </SectionTitle>
      {disclosures.headline && (
        <p style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)', lineHeight: 1.6, margin: '0 0 10px' }}><GlossaryText text={disclosures.headline} /></p>
      )}
      {disclosures.metrics?.length > 0 && (
        <div className="table-mobile-wrap" style={{ marginBottom: 12 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['항목', '발표치', '예상치', 'vs 예상', '비고'].map(h => (
                  <th key={h} style={{ padding: '5px 8px', color: 'var(--text-3)', fontWeight: 600, textAlign: h === '항목' || h === '비고' ? 'left' : 'right', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {disclosures.metrics.map((m, i) => (
                <tr key={i} style={{ borderBottom: '1px solid var(--border)' }}>
                  <td style={{ padding: '6px 8px', color: 'var(--text)' }}>{m.label}</td>
                  <td className="mono tnum" style={{ padding: '6px 8px', textAlign: 'right', color: 'var(--text)', fontWeight: 700, whiteSpace: 'nowrap' }}>{m.actual}</td>
                  <td className="mono tnum" style={{ padding: '6px 8px', textAlign: 'right', color: 'var(--text-2)', whiteSpace: 'nowrap' }}>{m.consensus}</td>
                  <td className="mono tnum" style={{ padding: '6px 8px', textAlign: 'right', color: vsColor(m.vs_consensus), fontWeight: 700, whiteSpace: 'nowrap' }}>{m.vs_consensus}</td>
                  <td style={{ padding: '6px 8px', color: 'var(--text-3)' }}>{m.note || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {disclosures.events?.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}>
          {disclosures.events.map((e, i) => (
            <div key={i} style={{ ...(_FACTOR_LINE), borderLeft: `2px solid ${IMPACT_COLOR[e.impact] || 'var(--border)'}` }}>
              <div style={_FACTOR_TITLE}>{e.title}</div>
              <div style={_FACTOR_DESC}><GlossaryText text={e.description} /></div>
            </div>
          ))}
        </div>
      )}
      {disclosures.price_impact && (
        <div style={{ fontSize: 12, color: 'var(--text-2)', padding: '6px 10px', background: 'var(--bg-elev)', borderRadius: 6, marginBottom: 8 }}>
          📈 <GlossaryText text={disclosures.price_impact} />
        </div>
      )}
      {disclosures.one_liner && (
        <div style={{ fontSize: 12, color: 'var(--text)', lineHeight: 1.7, padding: '8px 12px', background: 'var(--bg-elev-2)', borderRadius: 6, borderLeft: '3px solid var(--accent)', marginBottom: 10 }}>
          💡 <GlossaryText text={disclosures.one_liner} />
        </div>
      )}
      {news?.length > 0 && (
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
  )
}

// 결론 단(ReportDetailTabs)이 같은 stance 색·라벨을 재사용한다 — 한 화면에서 같은 stance가
// 두 색으로 보이면 안 되므로 정의는 여기 한 곳(ADR `260921-091825` 결정 1).
export const STANCE_CFG = {
  진입: { label: '진입', color: 'var(--semantic-buy)' },
  관망: { label: '관망', color: 'var(--text-3)' },
  회피: { label: '회피', color: 'var(--semantic-sell)' },
}

function _insightLines(value) {
  const items = Array.isArray(value) ? value : [value]
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      {items.filter(Boolean).map((t, i) => (
        <div key={i} style={_FACTOR_DESC}><GlossaryText text={t} /></div>
      ))}
    </div>
  )
}

export function InsightsSection({ insights }) {
  if (!insights) return null
  if (typeof insights === 'string') return <ReportSectionText title="🎯 권고 인사이트" text={insights} />

  const hasEntry = insights.entry && (!Array.isArray(insights.entry) || insights.entry.length > 0)
  const hasAvoid = insights.avoid && (!Array.isArray(insights.avoid) || insights.avoid.length > 0)
  if (!insights.stance && !hasEntry && !hasAvoid && !insights.one_liner) return null

  const sc = STANCE_CFG[insights.stance] || { label: insights.stance || '', color: 'var(--text-3)' }

  return (
    <div style={{ marginBottom: 20 }}>
      <SectionTitle right={insights.stance && <span style={_CHIP(sc.color)}>{sc.label}</span>}>🎯 권고 인사이트</SectionTitle>
      {insights.one_liner && (
        <p style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)', lineHeight: 1.7, margin: '0 0 10px' }}><GlossaryText text={insights.one_liner} /></p>
      )}
      {hasEntry && (
        <div style={{ ...(_FACTOR_LINE), borderLeft: '2px solid var(--semantic-buy)', marginBottom: 8 }}>
          <div style={{ ..._FACTOR_TITLE, color: 'var(--semantic-buy)' }}>📈 진입 조건</div>
          {_insightLines(insights.entry)}
        </div>
      )}
      {hasAvoid && (
        <div style={{ ...(_FACTOR_LINE), borderLeft: '2px solid var(--semantic-sell)' }}>
          <div style={{ ..._FACTOR_TITLE, color: 'var(--semantic-sell)' }}>🚫 회피 조건</div>
          {_insightLines(insights.avoid)}
        </div>
      )}
    </div>
  )
}
