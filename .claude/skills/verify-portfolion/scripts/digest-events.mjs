// 다이제스트의 「향후 7일 이벤트」 줄이 좁은 폰 폭에서 글자 중간에 꺾이거나 카드를 넘지 않는지,
// 좁은 폭과 넓은 폭에서 모든 줄의 종목 코드·이름·종류 글자가 같은 자리에 서는지 잰다.
// 다이제스트 응답은 브라우저에서 지어낸 것으로 바꾼다. launch-local.sh 로 띄운 것에서만 쓴다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/digest-events.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

const ROWS = [
  { label: "짧은 이름", ticker: "ZZCHECK", name: "가짜전자", type: "earnings" },
  { label: "띄어쓰기 있는 긴 한글 이름", ticker: "ZZKOR", name: "가짜 차세대 반도체 장비 소재 부품 홀딩스 우선주", type: "earnings", long: true },
  { label: "띄어쓰기 없는 긴 한글 이름", ticker: "ZZJOIN", name: "가짜차세대반도체장비소재부품홀딩스우선주식회사", type: "dividend", long: true },
  { label: "긴 영어 이름", ticker: "ZZENG", name: "Imaginary Semiconductor Manufacturing Internationalization Holdings", type: "earnings", long: true },
  { label: "'-' 가 든 코드와 긴 이름", ticker: "ZZCHK-B", name: "가짜 글로벌 에너지 인프라 투자 지주회사 클래스 비", type: "dividend", long: true },
  { label: "이름이 코드와 같은 종목", ticker: "ZZSAME", name: "ZZSAME", type: "earnings" },
  { label: "주주총회", ticker: "ZZAGM", name: "ZZAGM", type: "agm" },
  { label: "경제지표", ticker: "FOMC", name: "FOMC", type: "econ" },
  { label: "미국 휴장", ticker: "NYSE", name: "NYSE", type: "holiday_us" },
  { label: "국내 휴장", ticker: "KRX", name: "KRX", type: "holiday_kr" },
];

const DIGEST = {
  date: "2026-01-05",
  portfolio_summary: { total_value_krw: 1000000, daily_change_pct: 0.5, daily_change_krw: 5000 },
  stocks: ROWS.map((r) => ({ ticker: r.ticker, name: r.name, is_holding: false, change_pct: 0.5 })),
  events_7d: ROWS.map((r, i) => ({ ticker: r.ticker, event_type: r.type, date: `2026-01-${String(6 + i).padStart(2, "0")}`, days_until: 1 + i })),
  anomalies: [],
  insider_trades: [],
  news: [],
};

await drive("digest-events", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter } = t;
  await enter();
  await page.route("**/api/digest/latest", (r) => r.fulfill({ json: DIGEST }));
  const look = async (width) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto(`${BASE}/digest`);
    const card = page.locator(".card").filter({ hasText: "향후 7일 이벤트" });
    await card.waitFor();
    // 나타나는 애니메이션 중에는 캡처가 흐리다. 되풀이하는 것은 끝나지 않으므로 뺀다
    await page.evaluate(() => Promise.all([document.fonts.ready, ...document.getAnimations()
      .filter((a) => a.effect.getTiming().iterations !== Infinity).map((a) => a.finished)]));
    return card.evaluate((el) => {
      const measure = (cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        const rects = [...range.getClientRects()];
        return {
          text: cell.textContent,
          lines: new Set(rects.map((r) => Math.round(r.top))).size,
          left: rects[0].left,
          top: rects[0].top,
          bottom: rects[0].bottom,
          right: Math.max(cell.getBoundingClientRect().right, ...rects.map((r) => r.right)),
          scrollWidth: cell.scrollWidth,
          clientWidth: cell.clientWidth,
        };
      };
      return {
        // 글자를 담은 요소만 차례로 읽는다: D-n, 종목 코드, (이름), 종류
        rows: [...el.children[1].children].map((row) => [...row.querySelectorAll("*")].filter((c) => !c.children.length).map(measure)),
        cardRight: el.getBoundingClientRect().right,
        pageWidth: document.documentElement.scrollWidth,
      };
    });
  };
  const named = (r) => r.name !== r.ticker;
  const split = (cells) => ({ day: cells[0], ticker: cells[1], name: cells.length > 3 ? cells[2] : null, type: cells.at(-1) });
  const same = (values) => Math.max(...values) - Math.min(...values) <= 1;
  const px = (values) => values.map((v) => v.toFixed(1)).join(" ");
  /** 모든 줄이 같은 모양인지 본다. 오차 1px */
  const aligned = (width, rows) => {
    const cells = rows.map(split), names = cells.filter((c) => c.name);
    ok(`폭 ${width}: 모든 줄의 종목 코드가 같은 자리에서 시작한다`, same(cells.map((c) => c.ticker.left)), px(cells.map((c) => c.ticker.left)));
    ok(`폭 ${width}: 모든 줄의 종류 글자가 같은 자리에서 끝난다`, same(cells.map((c) => c.type.right)), px(cells.map((c) => c.type.right)));
    ok(`폭 ${width}: 이름이 종목 코드 바로 아래에서 시작한다`, names.length === ROWS.filter(named).length
      && names.every((c) => same([c.name.left, c.ticker.left]) && c.name.top >= c.ticker.bottom - 1),
    names.map((c) => `${c.ticker.text} 왼쪽 ${px([c.ticker.left, c.name.left])} 위아래 ${px([c.ticker.bottom, c.name.top])}`).join(", "));
    ok(`폭 ${width}: D-n·종목 코드·종류 글자의 높이가 같다`, cells.every((c) => same([c.day.top, c.ticker.top, c.type.top])),
      cells.map((c) => `${c.ticker.text} ${px([c.day.top, c.ticker.top, c.type.top])}`).join(", "));
  };

  const { rows, cardRight, pageWidth } = await look(360);
  ok("이벤트 줄이 10개다", rows.length === ROWS.length, `${rows.length}개`);
  ROWS.forEach((r, i) => {
    const count = named(r) ? 4 : 3;
    if (rows[i]?.length !== count) return ok(`${r.label}: 칸이 ${count}개다`, false, `${rows[i]?.length ?? 0}칸`);
    const { day, ticker, name, type } = split(rows[i]);
    for (const [what, cell] of [["D-n", day], ["종목 코드", ticker], ["종류 글자", type]]) {
      ok(`${r.label}: ${what}가 한 줄이다`, cell.lines === 1, `${cell.text} ${cell.lines}줄`);
    }
    if (r.long) ok(`${r.label}: 이름이 온전하고 이름 칸을 넘지 않는다`, name.text === r.name && name.scrollWidth <= name.clientWidth, `${name.scrollWidth}/${name.clientWidth} ${name.text}`);
    else if (name) ok(`${r.label}: 이름도 한 줄이다`, name.lines === 1, `${name.lines}줄`);
    const right = Math.max(...rows[i].map((c) => c.right));
    ok(`${r.label}: 줄의 오른쪽 끝이 카드 안이다`, right <= cardRight, `${right.toFixed(1)} > ${cardRight.toFixed(1)}`);
  });
  ok("화면이 가로로 넘치지 않는다", pageWidth <= 360, `${pageWidth}px`);
  aligned(360, rows);
  await snap("360-digest");

  aligned(1280, (await look(1280)).rows);
  await snap("1280-digest");
});
