import { useState, useEffect } from 'react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceDot } from 'recharts'
import api from '../../api'
import { fmtPrice } from '../../utils'
import Badge, { ChangeBadge } from '../ui/Badge'
import { SectionTitle } from './reportUtils.jsx'
import { decodeHtml } from './Sections.jsx'

// 최근 한 달 주가 선 위에 크게 움직인 날을 점으로 찍고, 그 무렵 소식을 날마다 카드로 보인다(히스토리 탭).
// GET /api/report/{ticker}/moves → {threshold_pct, moves:[{date, change_pct, news[], disclosures[]}] 최신순,
//   closes:[{date, close}] 과거→현재(움직인 날이 모두 들어 있다)}.
// 소식은 움직인 원인이 아니라 직전 거래일부터 그날까지 나온 것이다 — 이유처럼 읽히는 문구를 쓰지 않는다.

const MAX_ITEMS = 5
const NOTE = { fontSize: 12, color: 'var(--text-3)', margin: 0 }

const fmtDay = (date) => date.slice(5).replace('-', '.')

const moveColor = (pct) => (pct > 0 ? 'var(--up)' : 'var(--down)')

function MonthChart({ closes, moves, market }) {
  const pctByDate = Object.fromEntries(moves.map(m => [m.date, m.change_pct]))
  const data = closes.map(c => ({ ...c, change_pct: pctByDate[c.date] }))
  return (
    <div style={{ marginBottom: 12 }}>
      <p style={{ ...NOTE, marginBottom: 6 }}>{moves.length > 0 ? '한 달 종가 · 점은 크게 움직인 날' : '한 달 종가'}</p>
      <ResponsiveContainer width="100%" height={180}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
          <XAxis dataKey="date" tickFormatter={(date) => date.slice(5)} tick={{ fontSize: 10, fill: 'var(--text-3)' }} />
          <YAxis domain={['auto', 'auto']} tick={{ fontSize: 10, fill: 'var(--text-3)' }} width="auto" tickFormatter={(v) => fmtPrice(v, market)} />
          <Tooltip
            contentStyle={{ background: 'var(--bg-elev)', border: '1px solid var(--border)', fontSize: 11 }}
            formatter={(close, name, { payload: { change_pct: pct } }) => [
              `${fmtPrice(close, market)}${pct == null ? '' : ` (${pct > 0 ? '+' : ''}${pct.toFixed(1)}%)`}`, name,
            ]}
          />
          <Line type="linear" dataKey="close" name="종가" stroke="var(--data-4)" strokeWidth={2} dot={false} isAnimationActive={false} />
          {data.filter(d => d.change_pct != null).map(d => (
            <ReferenceDot key={d.date} x={d.date} y={d.close} r={5} fill={moveColor(d.change_pct)} stroke="var(--bg-elev)" />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

// items: [{title, link, meta}]. 제목은 자르지 않고 어절 단위로 흐르게 한다.
function ItemList({ label, variant, items }) {
  if (items.length === 0) return null
  return (
    <ul style={{ listStyle: 'none', margin: '8px 0 0', padding: 0, display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13, lineHeight: 1.5, wordBreak: 'keep-all', overflowWrap: 'break-word' }}>
      {items.slice(0, MAX_ITEMS).map(({ title, link, meta }, i) => (
        <li key={i} style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
          <Badge variant={variant} style={{ flexShrink: 0 }}>{label}</Badge>
          <div style={{ minWidth: 0 }}>
            {link
              ? <a href={link} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', textDecoration: 'none' }}>{title}</a>
              : <span>{title}</span>}
            <div style={{ fontSize: 11, color: 'var(--text-3)' }}>{meta}</div>
          </div>
        </li>
      ))}
      {items.length > MAX_ITEMS && (
        <li style={{ fontSize: 12, color: 'var(--text-3)' }}>외 {items.length - MAX_ITEMS}건</li>
      )}
    </ul>
  )
}

function MoveDay({ date, change_pct, news, disclosures }) {
  const hasItems = news.length > 0 || disclosures.length > 0
  return (
    <div style={{ background: 'var(--bg-elev)', border: '1px solid var(--border)', borderLeft: `3px solid ${moveColor(change_pct)}`, borderRadius: 'var(--radius-sm)', padding: '10px 12px' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        <span className="mono tnum" style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{fmtDay(date)}</span>
        <ChangeBadge value={change_pct} size="md" />
        <span style={NOTE}>{hasItems ? '그 무렵 소식' : '모아 둔 소식이 없습니다.'}</span>
      </div>
      <ItemList label="뉴스" variant="neutral" items={news.map(n => ({
        title: decodeHtml(n.title), link: n.link, meta: [n.publisher, fmtDay(n.date)].filter(Boolean).join(' · '),
      }))} />
      <ItemList label="공시" variant="info" items={disclosures.map(d => ({
        title: d.report_nm, link: d.dart_url, meta: fmtDay(d.rcept_dt),
      }))} />
    </div>
  )
}

export default function PriceMovesSection({ ticker, market }) {
  const [data, setData] = useState(null)   // null=불러오는 중, moves:[]=0건
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let cancelled = false
    setData(null)
    setFailed(false)
    api.get(`/api/report/${ticker}/moves`)
      .then(({ data }) => {
        if (cancelled) return
        if (Array.isArray(data?.moves)) setData(data)
        else setFailed(true)
      })
      .catch(() => { if (!cancelled) setFailed(true) })
    return () => { cancelled = true }
  }, [ticker])

  return (
    <div>
      <SectionTitle>최근 한 달, 크게 움직인 날</SectionTitle>
      {/* 화면이 서버보다 먼저 배포되면 closes 가 없다 — 그림만 빠진다 */}
      {!failed && data?.closes?.length >= 2 && <MonthChart closes={data.closes} moves={data.moves} market={market} />}
      {failed ? (
        <p style={{ ...NOTE, color: 'var(--color-error)' }}>움직인 날을 불러오지 못했습니다.</p>
      ) : data === null ? (
        <p style={NOTE}>움직인 날 찾는 중…</p>
      ) : data.moves.length === 0 ? (
        <p style={NOTE}>최근 한 달 동안 하루 {data.threshold_pct}% 이상 움직인 날이 없습니다.</p>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {data.moves.map(m => <MoveDay key={m.date} {...m} />)}
        </div>
      )}
    </div>
  )
}
