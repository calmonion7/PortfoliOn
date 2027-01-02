import { CartesianGrid, Line as RechartsLine, useChartWidth, useXAxisTicks } from 'recharts'
import Skeleton from '../ui/Skeleton'
import usePrefersReducedMotion from '../../hooks/usePrefersReducedMotion'
import useReveal from '../../hooks/useReveal'
import { SketchEmpty, SketchError, SketchUnderline } from '../sketches'
import './Market.css'

export const isEstimated = q => {
  if (!q) return false
  const [y, qn] = q.split('Q')
  const endMonth = parseInt(qn) * 3
  return new Date(parseInt(y), endMonth, 0) > new Date()
}

export const SECTION_STYLE = { marginBottom: 40 }

export const SECTION_HEADER_STYLE = {
  color: 'var(--text)',
  fontSize: 16,
  fontWeight: 600,
  marginBottom: 6,
  borderBottom: '1px solid var(--border)',
  paddingBottom: 8,
}

export const DESC_STYLE = {
  fontSize: 12,
  color: 'var(--text-3)',
  marginBottom: 16,
  lineHeight: 1.6,
}

export const SECTION_CONTENT_STYLE = {
  padding: 16,
  background: 'var(--bg)',
}

const SECTION_CARD_OUTER = {
  border: '1px solid var(--border)',
  borderRadius: 12,
  overflow: 'hidden',
  marginBottom: 12,
  background: 'var(--bg-elev)',
}

export function SectionCard({ title, summary, change, changeSuffix = '', changeInverted = false, open, onToggle, children }) {
  const revealRef = useReveal()
  const changeColor = change == null ? null
    : change === 0 ? 'var(--text-3)'
    : (change > 0) !== changeInverted ? 'var(--up)' : 'var(--down)'
  const changeArrow = change > 0 ? '▲' : change < 0 ? '▼' : '─'
  const decimals = changeSuffix === 'bp' ? 1 : 2

  return (
    <div ref={revealRef} className="reveal" style={SECTION_CARD_OUTER}>
      <button
        onClick={onToggle}
        style={{
          width: '100%',
          display: 'flex',
          flexWrap: 'wrap',
          gap: '4px 12px',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '14px 16px',
          background: 'none',
          border: 'none',
          borderBottom: open ? '1px solid var(--border)' : 'none',
          cursor: 'pointer',
          textAlign: 'left',
        }}
      >
        <span className="mkt-title" style={{ fontSize: 15, color: 'var(--text)' }}>{title}</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginLeft: 'auto' }}>
          {summary && <span style={{ fontSize: 12, color: 'var(--text-3)', fontVariantNumeric: 'tabular-nums', wordBreak: 'keep-all' }}>{summary}</span>}
          {change != null && (
            <span style={{ fontSize: 11, color: changeColor, fontVariantNumeric: 'tabular-nums' }}>
              {changeArrow} {Math.abs(change).toFixed(decimals)}{changeSuffix}
            </span>
          )}
          <span style={{ fontSize: 10, color: 'var(--text-3)' }}>{open ? '∧' : '∨'}</span>
        </div>
      </button>
      {open && (
        <div style={SECTION_CONTENT_STYLE}>
          <SketchUnderline size={56} className="mkt-underline" />
          {children}
        </div>
      )}
    </div>
  )
}

export function SectionCardLoading({ title }) {
  return (
    <div style={SECTION_CARD_OUTER}>
      <div style={{ padding: '14px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span className="mkt-title" style={{ fontSize: 15, color: 'var(--text)' }}>{title}</span>
        <span style={{ fontSize: 12, color: 'var(--text-3)' }}>…</span>
      </div>
      <div style={SECTION_CONTENT_STYLE}><LoadingBox /></div>
    </div>
  )
}

export function SectionCardError({ title }) {
  return (
    <div style={SECTION_CARD_OUTER}>
      <div style={{ padding: '14px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span className="mkt-title" style={{ fontSize: 15, color: 'var(--text)' }}>{title}</span>
        <span style={{ fontSize: 12, color: 'var(--color-error)', flexShrink: 0 }}>오류</span>
      </div>
      <div style={SECTION_CONTENT_STYLE}><ErrorBox /></div>
    </div>
  )
}

export function LoadingBox() {
  return <Skeleton variant="chart" height={200} />
}

export function ErrorBox({ msg }) {
  return (
    <div style={{ textAlign: 'center', padding: 24, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
      <div className="sketch-draw" style={{ color: 'var(--text-3)' }}><SketchError size={96} /></div>
      <span style={{ color: 'var(--color-error)', fontSize: 13, wordBreak: 'keep-all' }}>{msg || '데이터를 불러오지 못했습니다.'}</span>
    </div>
  )
}

// 섹션 내 "아직 데이터 없음" 상태 공통 표시 (task#193 S1)
export function EmptyNote({ msg }) {
  return (
    <div style={{ textAlign: 'center', padding: 24, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
      <div className="sketch-draw" style={{ color: 'var(--text-3)' }}><SketchEmpty size={96} /></div>
      <span style={{ color: 'var(--text-3)', fontSize: 13 }}>{msg}</span>
    </div>
  )
}

// 날짜축 차트의 점선. CartesianGrid 는 글자 크기를 모른 채 세로선 자리를 따로 골라, 글자 폭으로 날짜를 고르는 축과 어긋난다.
// 그래서 축이 실제로 그린 눈금을 그대로 쓴다. verticalPoints 로 주면 눈금이 아직 없을 때 그 계산으로 돌아간다.
export function DateGrid() {
  const ticks = useXAxisTicks()
  return <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" verticalCoordinatesGenerator={() => (ticks ?? []).map(t => t.coordinate)} />
}

// 시장 차트의 선. recharts 의 Line 은 폭이 바뀌면 옛 폭에서 잰 길이로 선을 잘라 가운데가 빈다.
// 그래서 폭이 바뀌면 선만 새로 만들고, 움직임을 줄인 기기에서는 길이로 자르지 않게 끈다('auto' 는 움직임만 끄고 계속 자른다).
export function Line(props) {
  const reduced = usePrefersReducedMotion()
  return <RechartsLine key={useChartWidth()} {...props} isAnimationActive={reduced ? false : 'auto'} />
}
