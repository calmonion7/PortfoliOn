// 리포트 없는 종목의 이름 표시 — 요약(summary.name)이 없으면 목록 항목의 name 을 쓴다.
import { describe, it, expect } from 'vitest'
import { render } from '@testing-library/react'

import StockCard from '../components/reports/StockCard.jsx'
import TickerListItem from '../components/reports/TickerListItem.jsx'

const props = (info) => ({
  ticker: 'ZZCHECK', info, pnl: null, guruMap: {}, isAdmin: false,
  generating: null, genProgress: { done: 0, total: 0, failed: [] }, touchStyle: {},
  openDetail: () => {}, generateOne: () => {}, openEdit: () => {}, handleDelete: () => {},
  handleGlobalDelete: () => {}, setPromoteTarget: () => {}, handlePinToggle: () => {},
  selected: { ticker: null }, view: 'list',
})

describe.each([['StockCard', StockCard], ['TickerListItem', TickerListItem]])('%s 종목 이름', (_label, Comp) => {
  it('리포트가 없으면 항목의 이름을 「클릭하여 생성」과 함께 보인다', () => {
    const view = render(<Comp {...props({ dates: [], summary: null, name: '지어낸 이름', market: 'US' })} />)
    expect(view.getByText('지어낸 이름')).toBeTruthy()
    expect(view.getByText('클릭하여 생성')).toBeTruthy()
  })

  it('요약의 이름이 있으면 그 이름을 보인다', () => {
    const view = render(<Comp {...props({ dates: ['2026-12-01'], summary: { name: '요약 이름', price: 10 }, name: '항목 이름' })} />)
    expect(view.getByText('요약 이름')).toBeTruthy()
    expect(view.queryByText('항목 이름')).toBeNull()
  })
})

it('TickerListItem — 이름이 종목코드와 같으면 종목코드는 한 번만 보인다', () => {
  const view = render(<TickerListItem {...props({ dates: [], summary: null, name: 'ZZCHECK' })} />)
  expect(view.getAllByText('ZZCHECK')).toHaveLength(1)
})
