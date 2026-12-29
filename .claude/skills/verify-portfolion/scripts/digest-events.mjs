// 좁은 폰 폭에서 다이제스트의 「향후 7일 이벤트」 줄이 글자 중간에서 꺾이거나 카드를 넘지 않는지 잰다.
// 다이제스트 응답은 브라우저에서 지어낸 것으로 바꾼다. launch-local.sh 로 띄운 것에서만 쓴다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/digest-events.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

const ROWS = [
  { label: "짧은 이름", ticker: "ZZCHECK", name: "가짜전자", type: "earnings" },
  { label: "띄어쓰기 있는 긴 한글 이름", ticker: "ZZKOR", name: "가짜 차세대 반도체 장비 소재 부품 홀딩스 우선주", type: "earnings", long: true },
  { label: "띄어쓰기 없는 긴 한글 이름", ticker: "ZZJOIN", name: "가짜차세대반도체장비소재부품홀딩스우선주식회사", type: "dividend", long: true },
  { label: "긴 영어 이름", ticker: "ZZENG", name: "Imaginary Semiconductor Manufacturing Internationalization Holdings", type: "earnings", long: true },
  { label: "'-' 가 든 코드와 긴 이름", ticker: "ZZCHK-B", name: "가짜 글로벌 에너지 인프라 투자 지주회사 클래스 비", type: "dividend", long: true },
];

const DIGEST = {
  date: "2026-01-05",
  portfolio_summary: { total_value_krw: 1000000, daily_change_pct: 0.5, daily_change_krw: 5000 },
  stocks: ROWS.map((r) => ({ ticker: r.ticker, name: r.name, is_holding: false, change_pct: 0.5 })),
  events_7d: ROWS.map((r, i) => ({ ticker: r.ticker, event_type: r.type, date: `2026-01-0${6 + i}`, days_until: 1 + i })),
  anomalies: [],
  insider_trades: [],
  news: [],
};

await drive("digest-events", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter } = t;
  await enter();
  await page.route("**/api/digest/latest", (r) => r.fulfill({ json: DIGEST }));
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(`${BASE}/digest`);
  const card = page.locator(".card").filter({ hasText: "향후 7일 이벤트" });
  await card.waitFor();
  // 나타나는 애니메이션 중에는 캡처가 흐리다. 되풀이하는 것은 끝나지 않으므로 뺀다
  await page.evaluate(() => Promise.all([document.fonts.ready, ...document.getAnimations()
    .filter((a) => a.effect.getTiming().iterations !== Infinity).map((a) => a.finished)]));

  const { rows, cardRight, pageWidth } = await card.evaluate((el) => {
    const measure = (span) => {
      const range = document.createRange();
      range.selectNodeContents(span);
      const rects = [...range.getClientRects()];
      return {
        text: span.textContent,
        lines: new Set(rects.map((r) => Math.round(r.top))).size,
        right: Math.max(span.getBoundingClientRect().right, ...rects.map((r) => r.right)),
        scrollWidth: span.scrollWidth,
        clientWidth: span.clientWidth,
      };
    };
    return {
      rows: [...el.children[1].children].map((row) => [...row.children].map(measure)),
      cardRight: el.getBoundingClientRect().right,
      pageWidth: document.documentElement.scrollWidth,
    };
  });

  ok("이벤트 줄이 5개다", rows.length === ROWS.length, `${rows.length}개`);
  ROWS.forEach((r, i) => {
    const [day, ticker, name, type] = rows[i] ?? [];
    if (!type) return ok(`${r.label}: 칸이 넷이다`, false, `${rows[i]?.length ?? 0}칸`);
    for (const [what, cell] of [["D-n", day], ["종목 코드", ticker], ["종류 글자", type]]) {
      ok(`${r.label}: ${what}가 한 줄이다`, cell.lines === 1, `${cell.text} ${cell.lines}줄`);
    }
    if (r.long) ok(`${r.label}: 이름이 온전하고 이름 칸을 넘지 않는다`, name.text === r.name && name.scrollWidth <= name.clientWidth, `${name.scrollWidth}/${name.clientWidth} ${name.text}`);
    else ok(`${r.label}: 이름도 한 줄이다`, name.lines === 1, `${name.lines}줄`);
    const right = Math.max(...rows[i].map((c) => c.right));
    ok(`${r.label}: 줄의 오른쪽 끝이 카드 안이다`, right <= cardRight, `${right.toFixed(1)} > ${cardRight.toFixed(1)}`);
  });
  ok("화면이 가로로 넘치지 않는다", pageWidth <= 360, `${pageWidth}px`);
  await snap("360-digest");
});
