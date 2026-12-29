import { useState, useEffect } from 'react'
import api from '../../api'
import { SectionTitle } from './reportUtils.jsx'
import { decodeHtml } from './Sections.jsx'

// 최근 한 달 동안 크게 움직인 날과 그 무렵 소식(히스토리 탭).
// GET /api/report/{ticker}/moves → {threshold_pct, moves:[{date, change_pct, news[], disclosures[]}]} 최신순.
// 소식은 움직인 원인이 아니라 직전 거래일부터 그날까지 나온 것이다 — 이유처럼 읽히는 문구를 쓰지 않는다.

const MAX_ITEMS = 5
const NOTE = { fontSize: 12, color: 'var(--text-3)', margin: 0 }

const fmtDay = (date) => date.slice(5).replace('-', '.')

// items: [{title, link, meta}]. 제목은 자르지 않고 어절 단위로 흐르게 한다.
function ItemList({ items }) {
  if (items.length === 0) return null
  return (
    <ul style={{ margin: '4px 0 0', padding: '0 0 0 16px', fontSize: 12, lineHeight: 1.8, wordBreak: 'keep-all', overflowWrap: 'break-word' }}>
      {items.slice(0, MAX_ITEMS).map(({ title, link, meta }, i) => (
        <li key={i}>
          {link
            ? <a href={link} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', textDecoration: 'none' }}>{title}</a>
            : <span>{title}</span>}
          <span style={{ color: 'var(--text-3)', marginLeft: 6 }}>— {meta}</span>
        </li>
      ))}
      {items.length > MAX_ITEMS && (
        <li style={{ listStyle: 'none', color: 'var(--text-3)' }}>외 {items.length - MAX_ITEMS}건</li>
      )}
    </ul>
  )
}

function MoveDay({ date, change_pct, news, disclosures }) {
  const hasItems = news.length > 0 || disclosures.length > 0
  return (
    <div>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'baseline', gap: 8 }}>
        <span className="mono tnum" style={{ fontSize: 12, color: 'var(--text)' }}>{fmtDay(date)}</span>
        <span className="mono tnum" style={{ fontSize: 13, fontWeight: 700, color: change_pct > 0 ? 'var(--up)' : 'var(--down)' }}>
          {`${change_pct > 0 ? '+' : ''}${change_pct.toFixed(1)}%`}
        </span>
        <span style={NOTE}>{hasItems ? '그 무렵 소식' : '모아 둔 소식이 없습니다.'}</span>
      </div>
      <ItemList items={news.map(n => ({
        title: decodeHtml(n.title), link: n.link, meta: [n.publisher, fmtDay(n.date)].filter(Boolean).join(' · '),
      }))} />
      <ItemList items={disclosures.map(d => ({
        title: d.report_nm, link: d.dart_url, meta: `공시 · ${fmtDay(d.rcept_dt)}`,
      }))} />
    </div>
  )
}

export default function PriceMovesSection({ ticker }) {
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
