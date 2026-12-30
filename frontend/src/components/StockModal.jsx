import { useState, useEffect, useRef } from 'react'
import api from '../api'
import { useAuth } from '../contexts/AuthContext'
import StockSearchBox from './StockSearchBox'
import useBodyScrollLock from '../hooks/useBodyScrollLock'

const HOLDING_EMPTY = { ticker: '', name: '', quantity: '', avg_cost: '', target_price: '', stop_price: '', competitors: '', market: 'US', exchange: '', security_type: 'EQUITY' }
const WATCHLIST_EMPTY = { ticker: '', name: '', competitors: '', market: 'US', exchange: '', security_type: 'EQUITY' }

const INPUT_STYLE = {
  width: '100%', padding: '6px 10px', background: 'var(--bg-elev)',
  border: '1px solid var(--border)', borderRadius: 4, color: 'var(--text)', fontSize: 13, boxSizing: 'border-box',
}

export default function StockModal({ stock, onSave, onClose, mode = 'holding', prefill = null }) {
  useBodyScrollLock()
  const { role } = useAuth()
  const isAdmin = role === 'admin'
  const empty = mode === 'watchlist' ? WATCHLIST_EMPTY : HOLDING_EMPTY
  const [form, setForm] = useState(empty)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const isEdit = !!stock
  const mouseDownOnOverlay = useRef(false)
  const filledName = useRef('') // 수정 창을 열 때 채운 이름. 저장할 때 같으면 고치지 않은 것이다

  useEffect(() => {
    if (stock) {
      // 관리자가 고치는 것은 공용 이름, 보통 사용자가 고치는 것은 내 이름이다
      filledName.current = (isAdmin && stock.shared_name) || stock.name || ''
      setForm({ ...empty, ...stock, name: filledName.current, competitors: stock.competitors?.join(', ') || '', market: stock.market || 'US', exchange: stock.exchange || '', target_price: stock.target_price ?? '', stop_price: stock.stop_price ?? '' })
    } else if (prefill) {
      // 전역 검색에서 미추적 종목을 add 모드로 프리필 (edit 모드 유발 없이 식별 필드만 시드)
      setForm({ ...empty, ticker: prefill.ticker || '', name: prefill.name || '', market: prefill.market || 'US', exchange: prefill.exchange || '', security_type: prefill.security_type || 'EQUITY' })
    } else {
      setForm(empty)
    }
  }, [stock, mode, prefill])

  const set = (field) => (e) => setForm(f => ({ ...f, [field]: e.target.value }))

  const handleMarketChange = (e) => {
    const m = e.target.value
    setForm(f => ({ ...f, name: '', market: m, exchange: m === 'KR' ? (f.exchange || 'KS') : '' }))
  }

  const handleSearchSelect = (item) => {
    setForm(f => ({
      ...f,
      ticker: item.ticker,
      name: item.name,
      market: item.market,
      exchange: item.exchange || '',
      security_type: item.security_type || 'EQUITY',
    }))
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    let ticker = form.ticker.trim().toUpperCase()
    if (form.market === 'KR') {
      if (/^\d+$/.test(ticker)) ticker = ticker.padStart(6, '0')
      // 수정 창은 코드를 바꿀 수 없으므로 모양으로 막지 않는다
      if (!isEdit && !/^\d[0-9A-Z]{5}$/.test(ticker)) {
        setSaveError('국내 종목코드는 숫자로 시작하는 6자리로 적어 주세요 (예: 005930, 0126Z0)')
        return
      }
    } else if (!isEdit && !/^[A-Z0-9.-]{1,15}$/.test(ticker)) {
      // 서버 규칙(backend/services/utils.py 의 TICKER_RE)과 같아야 한다
      setSaveError('티커는 영문·숫자·점(.)·붙임표(-)로 15자까지 적어 주세요 (예: NFLX, BRK-B)')
      return
    }
    // 일반 사용자: 숨겨진 필드는 기존 값 유지 (없으면 빈 값)
    // moat/growth_plan(구조화 분석)은 모달에서 편집하지 않으며 서버가 기존 값을 보존한다.
    const competitors = isAdmin
      ? form.competitors.split(',').map(s => s.trim().toUpperCase()).filter(Boolean)
      : (isEdit && Array.isArray(stock.competitors) ? stock.competitors : [])
    const name = form.name.trim()
    const base = {
      ticker,
      ...(isEdit && name === filledName.current.trim() ? {} : { name }),
      competitors,
      market: form.market,
      exchange: form.market === 'KR' ? (form.exchange || 'KS') : '',
      security_type: form.security_type || 'EQUITY',
    }
    setSaving(true)
    setSaveError('')
    try {
      if (mode === 'holding') {
        await onSave({
          ...base,
          quantity: parseFloat(form.quantity),
          avg_cost: parseFloat(form.avg_cost),
          target_price: form.target_price !== '' ? parseFloat(form.target_price) : null,
          stop_price: form.stop_price !== '' ? parseFloat(form.stop_price) : null,
        })
      } else {
        await onSave(base)
      }
    } catch (err) {
      setSaving(false)
      setSaveError(err?.response?.data?.detail || '저장에 실패했습니다. 다시 시도해 주세요.')
    }
  }

  const isKR = form.market === 'KR'
  const title = mode === 'watchlist' ? (isEdit ? '관심종목 수정' : '관심종목 추가') : (isEdit ? '종목 수정' : '종목 추가')

  return (
    <div className="modal-overlay"
      onMouseDown={e => { mouseDownOnOverlay.current = e.target === e.currentTarget }}
      onClick={() => { if (mouseDownOnOverlay.current) onClose() }}
    >
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>{title}</h2>
        <form onSubmit={handleSubmit}>

          {/* 종목 검색 (신규 추가 시에만) */}
          {!isEdit && (
            <div className="form-field">
              <label>종목 검색 <span style={{ color: 'var(--text-3)', fontSize: 10, fontWeight: 400 }}>(종목명·티커·종목코드)</span></label>
              <StockSearchBox onSelect={handleSearchSelect} />
            </div>
          )}

          {/* 시장 선택 */}
          <div className="form-field">
            <label>시장</label>
            <select value={form.market} onChange={handleMarketChange} style={INPUT_STYLE} disabled={isEdit}>
              <option value="US">🇺🇸 미국 주식 (US)</option>
              <option value="KR">🇰🇷 국내 주식 (KR)</option>
            </select>
          </div>

          {/* KR: 거래소 선택 */}
          {isKR && (
            <div className="form-field">
              <label>거래소</label>
              <select value={form.exchange || 'KS'} onChange={set('exchange')} style={INPUT_STYLE} disabled={isEdit}>
                <option value="KS">KOSPI (.KS)</option>
                <option value="KQ">KOSDAQ (.KQ)</option>
              </select>
            </div>
          )}

          {/* 티커 */}
          <div className="form-field">
            <label>{isKR ? '종목코드' : '티커'}</label>
            <input
              type="text"
              value={form.ticker}
              onChange={e => setForm(f => ({ ...f, ticker: e.target.value, name: '' }))}  // 고른 이름은 그 티커의 것
              required
              disabled={isEdit}
              placeholder={isKR ? '6자리 종목코드 (예: 005930)' : '티커 (예: NFLX)'}
              style={INPUT_STYLE}
              maxLength={isKR ? 6 : undefined}
            />
          </div>

          {/* 회사명 */}
          <div className="form-field">
            <label>회사명</label>
            <input type="text" value={form.name} onChange={set('name')} placeholder="저장하면 자동으로 채워집니다" style={INPUT_STYLE} />
          </div>

          {/* 보유 전용 필드 */}
          {mode === 'holding' && (
            <>
              <div className="form-field">
                <label>보유 수량</label>
                <input type="number" value={form.quantity} onChange={set('quantity')} required step="0.01" style={INPUT_STYLE} />
              </div>
              <div className="form-field">
                <label>평균 매입가 ({isKR ? '₩' : '$'})</label>
                <input type="number" value={form.avg_cost} onChange={set('avg_cost')} required step={isKR ? '1' : '0.01'} style={INPUT_STYLE} />
              </div>
              <div className="form-field">
                <label>목표가 (선택, {isKR ? '₩' : '$'})</label>
                <input type="number" value={form.target_price} onChange={set('target_price')} step={isKR ? '1' : '0.01'} placeholder="익절 목표가" style={INPUT_STYLE} />
              </div>
              <div className="form-field">
                <label>손절가 (선택, {isKR ? '₩' : '$'})</label>
                <input type="number" value={form.stop_price} onChange={set('stop_price')} step={isKR ? '1' : '0.01'} placeholder="손절 기준가" style={INPUT_STYLE} />
              </div>
            </>
          )}

          {/* 경쟁사 — admin 전용. 해자/성장계획 등 구조화 분석은 리포트·Claude Cowork에서 관리 */}
          {isAdmin && (
            <div className="form-field">
              <label>경쟁사 {isKR ? '(종목코드, 쉼표 구분)' : '(티커, 쉼표 구분)'}</label>
              <input type="text" value={form.competitors} onChange={set('competitors')} style={INPUT_STYLE} />
            </div>
          )}

          {saveError && (
            <p style={{ color: 'var(--color-error)', fontSize: 13, marginTop: 12, marginBottom: 0 }}>{saveError}</p>
          )}
          <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
            <button type="button" className="btn" onClick={onClose} disabled={saving}>취소</button>
          </div>
        </form>
      </div>
    </div>
  )
}
