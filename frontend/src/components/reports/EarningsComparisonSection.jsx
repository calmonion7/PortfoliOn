import { useState, useEffect } from 'react'
import api from '../../api'
import { fmtEokWon } from '../../utils'
import { SectionTitle } from './reportUtils.jsx'

const LABELS = { revenue: '매출', operating_income: '영업이익', eps: 'EPS' }
const CELL = { padding: '6px 4px', borderTop: '1px solid var(--border)', textAlign: 'right' }
const FIRST = { ...CELL, textAlign: 'left', paddingLeft: 0, wordBreak: 'keep-all' }
const NOWRAP = { whiteSpace: 'nowrap' }

// KR은 원 단위 금액, US EPS는 통화를 단정하지 않는다(ADR의 보고 통화는 USD가 아닐 수 있다)
const fmtValue = (v, key) => {
  if (v == null) return '—'
  return key === 'eps' ? v.toFixed(2) : fmtEokWon(v / 1e8)
}

function DiffCell({ metric: { key, diff, diff_pct } }) {
  if (diff == null) return <td style={CELL}>—</td>
  const sign = diff > 0 ? '+' : ''
  const color = diff > 0 ? 'var(--up)' : diff < 0 ? 'var(--down)' : undefined
  return (
    <td style={{ ...CELL, color }}>
      <span style={NOWRAP}>{sign}{fmtValue(diff, key)}</span>
      {diff_pct != null && <> <span style={NOWRAP}>({sign}{Number(diff_pct.toFixed(1))}%)</span></>}
    </td>
  )
}

// 발표를 마친 최근 분기의 시장 예상·실제·차이. 리포트 상세와 랭킹 모달의 「재무·수주」가 함께 쓴다.
export default function EarningsComparisonSection({ ticker }) {
  // null=미조회, false=조회 실패, []=비교할 분기 0건
  const [quarters, setQuarters] = useState(null)

  useEffect(() => {
    setQuarters(null)
    if (!ticker) return undefined
    let cancelled = false
    api.get(`/api/report/${ticker}/earnings-comparison`)
      .then(({ data }) => { if (!cancelled) setQuarters(Array.isArray(data?.quarters) ? data.quarters : false) })
      .catch(() => { if (!cancelled) setQuarters(false) })
    return () => { cancelled = true }
  }, [ticker])

  if (quarters === null) return null

  return (
    <div style={{ background: 'var(--bg-elev)', borderRadius: 6, padding: 14, marginTop: 12 }}>
      <SectionTitle>실적 예상 비교</SectionTitle>
      {!quarters || !quarters.length
        ? (
          <p style={{ color: 'var(--text-3)', fontSize: 12, margin: 0 }}>
            {quarters ? '아직 비교할 실적이 없습니다' : '비교 자료를 불러오지 못했습니다'}
          </p>
        )
        : (
          <table className="tnum" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ color: 'var(--text-3)' }}>
                {['분기·항목', '예상', '실제', '차이'].map((label, i) => (
                  <th key={label} style={{ ...(i ? CELL : FIRST), borderTop: 'none', fontWeight: 600 }}>{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {quarters.flatMap(({ period, metrics }) => metrics.map((m) => (
                <tr key={`${period}-${m.key}`}>
                  <td style={FIRST}>{period.slice(2).replace('-', '.')} {LABELS[m.key]}</td>
                  <td style={{ ...CELL, ...NOWRAP }}>{fmtValue(m.estimate, m.key)}</td>
                  <td style={{ ...CELL, ...NOWRAP }}>{fmtValue(m.actual, m.key)}</td>
                  <DiffCell metric={m} />
                </tr>
              )))}
            </tbody>
          </table>
        )}
    </div>
  )
}
