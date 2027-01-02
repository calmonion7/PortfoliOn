// 폰을 돌리듯 폭을 390→844→390 으로 바꿔도 「포트폴리오」에서 고른 것과 적던 것이 남고, 자료를 다시 받지 않으며, 산점도의 점이 새 폭에 맞는 자리에 있고 도넛이 온전한지 본다. launch-local.sh 로 띄운 것에서만 쓴다.
// 전용 DB 에는 보유 종목과 시세가 없고 서버는 바깥에 물으므로, 포트폴리오와 분석 자료는 브라우저에서 지어낸 응답으로 막는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/screen-width.mjs --out <캡처 폴더>
import { drive, TICKER } from "./lib.mjs";

const SECTORS = ["Technology", "Energy", "Healthcare", "Utilities", "Financials", "Industrials"];
const HOLDINGS = [TICKER, "ZZW01", "ZZW02", "ZZW03", "ZZW04", "ZZW05"].map((ticker, i) => ({
  ticker, name: `지어낸 종목 ${i + 1}`, market: "US", quantity: 10 + i * 4, avg_cost: 80 + i * 9, current_price: 100, daily_change_pct: 0.4, target_mean: 70 + i * 18, buy: 5, hold: 3, sell: 1, rsi: 48, sector: SECTORS[i],
}));
const LAST30 = Array.from({ length: 30 }, (_, i) => `2026-12-${String(i + 1).padStart(2, "0")}`);
const scatter = (indicator, slope) => LAST30.map((date, i) => ({ indicator, date, macro_delta: +(((i * 7) % 30 - 14.5) / 10).toFixed(2), portfolio_return: +((((i * 7) % 30 - 14.5) / 10) * slope + ((i % 5) - 2) / 10).toFixed(2) }));
const sectors = (names) => ({ sectors: names.map((name, i) => ({ name, etf: `ZZ${i}`, return_1w: [1.24, -0.85][i % 2], return_1mo: [3.41, -2.16][i % 2], return_3mo: [-11.52, 12.07][i % 2] })), portfolio_sectors: { [TICKER]: names[0] } });
const MACRO = { correlations: [{ ticker: "TLT", indicator: "미국 10년물 금리", corr_90d: -0.412 }, { ticker: "UUP", indicator: "달러 인덱스", corr_90d: 0.337 }], scatter: [...scatter("TLT", -0.6), ...scatter("UUP", 0.8)] };
const REPLIES = {
  "/api/portfolio": () => ({ stocks: HOLDINGS, watchlist: [] }),
  "/api/stocks/dashboard": () => ({ holdings: HOLDINGS, totals: null }),
  "/api/market/fx": () => ({ rates: { usdkrw: { current: 1400, change_pct: 0.1 } }, history: {} }),
  "/api/analysis/sector": (q) => sectors(q.get("market") === "KR" ? ["지어낸 업종 가", "지어낸 업종 나"] : SECTORS),
  "/api/analysis/macro-correlation": () => MACRO,
  "/api/analytics/correlation": () => ({ tickers: HOLDINGS.map((h) => h.ticker), matrix: HOLDINGS.map((_, i) => HOLDINGS.map((_, j) => (i === j ? 1 : 0.2))) }),
  "/api/portfolio/rebalance": () => ({ holdings: HOLDINGS.map(({ ticker, name, market }) => ({ ticker, name, market, current_weight: 16.7, target_weight: 15, drift_pp: 1.7, suggested_trade_krw: -240000, suggested_shares: -2 })) }),
};
const pct = (now, was) => parseFloat(((now - was) / was * 100).toFixed(1));

await drive("screen-width", "http://127.0.0.1:4370", async ({ BASE, page, ok, snap, enter }) => {
  await enter();
  let asked = [];
  await page.route((url) => url.pathname in REPLIES, (r) => {
    const url = new URL(r.request().url());
    asked.push(url.pathname);
    return r.fulfill({ json: REPLIES[url.pathname](url.searchParams) });
  });

  const button = (name) => page.getByRole("button", { name, exact: true });
  const shown = (el) => el.waitFor({ timeout: 5000 }).then(() => true, () => false);
  const resize = async (width) => {
    await page.setViewportSize({ width, height: width > 500 ? 390 : 844 });
    await page.locator(".appbar").waitFor({ state: width <= 768 ? "visible" : "detached" });
  };

  /** 산점도의 점이 축의 눈금으로 셈한 자리에 있는가. 점은 움직여 가므로 자리가 잡히기를 잠깐 기다린다 */
  const placed = async (label, want) => {
    const read = () => page.evaluate((want) => {
      const box = document.querySelector(".recharts-responsive-container:has(.recharts-scatter)"), svg = box?.querySelector(".recharts-wrapper > .recharts-surface");
      if (!svg) return { n: 0, off: ["산점도가 없음"] };
      const pic = svg.getBoundingClientRect(), off = [];
      // 두 눈금의 값과 자리로 축의 나머지 자리를 셈한다
      const scale = (name, attr) => {
        const at = [...svg.querySelectorAll(`.recharts-${name}Axis-tick-lines line`)].map((l) => +l.getAttribute(attr)), value = [...svg.querySelectorAll(`.recharts-${name}Axis-tick-labels text`)].map((t) => parseFloat(t.textContent));
        return (v) => at[0] + (v - value[0]) * (at.at(-1) - at[0]) / (value.at(-1) - value[0]);
      };
      const x = scale("x", "x1"), y = scale("y", "y1");
      const dots = [...svg.querySelectorAll(".recharts-scatter-symbol")].map((el) => (el.querySelector("circle") || el.querySelector("path")).getBoundingClientRect());
      if (Math.abs(pic.width - box.getBoundingClientRect().width) > 1) off.push(`그림 ${pic.width} 칸 ${box.getBoundingClientRect().width}`);
      dots.forEach((d, i) => {
        const cx = d.left + d.width / 2 - pic.left, cy = d.top + d.height / 2 - pic.top;
        if (!(Math.abs(cx - x(want[i]?.[0])) <= 1 && Math.abs(cy - y(want[i]?.[1])) <= 1)) off.push(`${i}번 점 ${cx.toFixed(1)},${cy.toFixed(1)} ≠ ${x(want[i]?.[0]).toFixed(1)},${y(want[i]?.[1]).toFixed(1)}`);
        if (cx < 0 || cx > pic.width || cy < 0 || cy > pic.height) off.push(`${i}번 점이 그림 밖`);
      });
      return { n: dots.length, off };
    }, want);
    let now = await read();
    for (let i = 0; i < 30 && (now.n !== want.length || now.off.length); i++) { await page.waitForTimeout(100); now = await read(); }
    ok(`${label}: 산점도의 점 ${want.length}개가 새 폭의 축에 맞는 자리에 있다`, now.n === want.length && now.off.length === 0, `${now.n}개 ${now.off.slice(0, 3).join(" / ")}`);
  };

  /** 도넛이 끝까지 그려져 그림 안에 있는가. 조각은 세 시 방향에서 시작해 한 바퀴 돌아온다. 바깥 크기는 덜 돌아도 차므로 마지막 조각과 첫 조각의 사이(gap)도 본다. 다 돌면 2px 쯤이다 */
  const donut = async (label) => {
    const read = () => page.evaluate(() => {
      const svg = document.querySelector(".recharts-wrapper:has(.recharts-pie) > .recharts-surface");
      if (!svg) return null;
      const pic = svg.getBoundingClientRect(), parts = [...svg.querySelectorAll(".recharts-pie-sector path")].map((el) => el.getBoundingClientRect());
      const left = Math.min(...parts.map((b) => b.left)) - pic.left, top = Math.min(...parts.map((b) => b.top)) - pic.top;
      const right = Math.max(...parts.map((b) => b.right)) - pic.left, bottom = Math.max(...parts.map((b) => b.bottom)) - pic.top;
      return { n: parts.length, gap: Math.round(parts.at(-1)?.top - parts[0]?.bottom), box: [left, top, right, bottom].map(Math.round), pic: [pic.width, pic.height].map(Math.round) };
    });
    const whole = (d) => d?.n === SECTORS.length && d.gap >= 0 && d.gap <= 4 && d.box[2] - d.box[0] >= 215 && d.box[3] - d.box[1] >= 215 && d.box[0] >= 0 && d.box[1] >= 0 && d.box[2] <= d.pic[0] && d.box[3] <= d.pic[1];
    let now = await read();
    for (let i = 0; i < 50 && !whole(now); i++) { await page.waitForTimeout(100); now = await read(); } // 처음 그릴 때 2초쯤 돌아간다
    ok(`${label}: 도넛이 끝까지 그려져 그림 안에 있다`, whole(now), JSON.stringify(now));
  };

  /** 지금 화면에서 390→844→390 으로 돌리며 check 를 부른다 */
  const turn = async (name, check) => {
    const before = asked.length;
    for (const [width, label, file] of [[390, "390", "1-390"], [844, "390→844", "2-844"], [390, "844→390", "3-390"]]) {
      await resize(width);
      await check(`${name} ${label}`);
      const wide = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
      ok(`${name} ${label}: 화면이 옆으로 밀리지 않는다`, wide[0] <= wide[1], wide.join(" > "));
      const bars = await page.evaluate(() => ["h1", ".seg-pad > .seg", ".page > .page-head"].map((s) => document.querySelectorAll(s).length));
      ok(`${name} ${label}: 제목과 탭이 한 번씩만 나온다`, bars[0] === 1 && (width === 390 ? bars[1] === (name === "대시보드" ? 1 : 2) && bars[2] === 0 : bars[1] === 0 && bars[2] === 1), bars.join(" "));
      await page.evaluate(() => { scrollTo(0, 0); return Promise.all(document.getAnimations().filter((a) => a.effect.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))); }); // 나타나는 도중이 찍히지 않게
      await snap(`${name}-${file}`);
    }
    ok(`${name}: 폭을 바꾸는 동안 자료를 다시 받지 않는다`, asked.length === before, asked.slice(before).join(" "));
  };

  await resize(390);
  await page.goto(`${BASE}/portfolio`);
  const cards = page.locator(".dashcard__ticker");
  await cards.first().waitFor();
  await page.locator(".hero .val").filter({ hasText: "1,680만" }).waitFor(); // 금액은 처음에 0 부터 올라간다
  await cards.first().evaluate((el) => { el.dataset.kept = "1"; });
  await turn("대시보드", async (label) => ok(`${label}: 종목 카드 ${HOLDINGS.length}개가 같은 카드로 남는다`, await cards.count() === HOLDINGS.length && await page.locator(".dashcard__ticker[data-kept]").count() === 1));

  await button("분석").click();
  await button(/국내/).click();
  await page.getByText("지어낸 업종 나").waitFor();
  await turn("섹터", async (label) => ok(`${label}: 고른 「국내」가 남는다`, await shown(page.locator("button.is-active", { hasText: "국내" })) && await shown(page.getByText("지어낸 업종 나"))));

  await button("매크로").click();
  await page.getByRole("cell", { name: "UUP" }).click();
  await turn("매크로", async (label) => {
    ok(`${label}: 고른 지표가 남는다`, await shown(page.getByRole("heading", { name: /^달러 인덱스 vs/ })));
    await placed(label, MACRO.scatter.filter((d) => d.indicator === "UUP").map((d) => [d.macro_delta, d.portfolio_return]));
  });

  await button("상관관계").click();
  await page.getByRole("heading", { name: "상관관계 히트맵" }).waitFor();
  await turn("상관관계", async (label) => {
    await placed(label, HOLDINGS.map((h) => [pct(h.target_mean, h.current_price), pct(h.current_price, h.avg_cost)]));
    await donut(label);
  });

  await button("리밸런싱").click();
  const weight = page.getByPlaceholder("%").first();
  await weight.fill("12.5");
  await turn("리밸런싱", async (label) => ok(`${label}: 저장 전에 적은 목표 비중이 남는다`, await weight.inputValue() === "12.5", await weight.inputValue()));
});
