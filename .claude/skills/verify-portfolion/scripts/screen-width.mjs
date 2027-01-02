// 폰을 돌리듯 폭을 390→844→390 으로 바꿔도 「포트폴리오」와 「구루」와 「설정」에서 고른 것과 적던 것이 남고, 자료를 다시 받지 않으며, 산점도의 점이 새 폭에 맞는 자리에 있고 도넛이 온전한지 본다. launch-local.sh 로 띄운 것에서만 쓴다.
// 전용 DB 에는 보유 종목과 시세와 구루가 없고 서버는 바깥에 물으므로, 포트폴리오와 분석과 구루 자료는 브라우저에서 지어낸 응답으로 막는다. 배치 목록도 늘 같은 것을 보려고 지어낸다.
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
const GURU_HOLDINGS = Array.from({ length: 30 }, (_, i) => ({ rank: i + 1, ticker: `ZZG${String(i + 1).padStart(2, "0")}`, name: `지어낸 보유 ${i + 1}`, weight_pct: [18, 12, 9, 8, 7, 6, 5, 4, 3, 2][i] ?? 1.3 }));
const TOP10 = GURU_HOLDINGS.slice(0, 10);
const MANAGERS = ["지어낸 운용역 나 - 지어낸 펀드 나", "지어낸 운용역 가 - 지어낸 펀드 가", "다른 펀드"].map((name, i) => ({ id: `zz${i}`, name, portfolio_value: (3 - i) * 1e9, num_stocks: GURU_HOLDINGS.length, top10: TOP10 }));
const stats = () => TOP10.map((h, i) => ({ ticker: h.ticker, name: h.name, count: 10 - i, score: 3 - i * 0.2 }));
const allocation = (n) => ({ total_value: 6e9, all_total_value: 9e9, manager_count: n, all_manager_count: 30, ticker_count: n, periods: { "Q3 2026": n }, estimated_count: 0, last_updated: "2026-12-31T09:00:00", rows: GURU_HOLDINGS.slice(0, n).map((h) => ({ ticker: h.ticker, name: h.name, value: h.weight_pct * 6e7, ratio: h.weight_pct, holder_count: 3 })) });
const batch = (id, label, market, category) => ({ id, label, market, category, editable: true, schedule: { enabled: true, type: "daily", time: "08:00" }, schedule_desc: "매일 08:00", usage: ["지어낸 사용처"], source: ["지어낸 소스"], recent_runs: [{ status: "success", trigger: "auto", started_at: "2026-12-31T08:00:00+09:00", finished_at: "2026-12-31T08:01:00+09:00" }], next_run: "2027-01-01T08:00:00+09:00", manual_endpoint: null });
const BATCHES = [batch("zz_kr", "지어낸 국내 배치", "KR", "report"), batch("zz_us1", "지어낸 해외 배치 가", "US", "report"), batch("zz_us2", "지어낸 해외 배치 나", "US", "market")];
const REPLIES = {
  "/api/portfolio": () => ({ stocks: HOLDINGS, watchlist: [] }),
  "/api/stocks/dashboard": () => ({ holdings: HOLDINGS, totals: null }),
  "/api/market/fx": () => ({ rates: { usdkrw: { current: 1400, change_pct: 0.1 } }, history: {} }),
  "/api/analysis/sector": (q) => sectors(q.get("market") === "KR" ? ["지어낸 업종 가", "지어낸 업종 나"] : SECTORS),
  "/api/analysis/macro-correlation": () => MACRO,
  "/api/analytics/correlation": () => ({ tickers: HOLDINGS.map((h) => h.ticker), matrix: HOLDINGS.map((_, i) => HOLDINGS.map((_, j) => (i === j ? 1 : 0.2))) }),
  "/api/portfolio/rebalance": () => ({ holdings: HOLDINGS.map(({ ticker, name, market }) => ({ ticker, name, market, current_weight: 16.7, target_weight: 15, drift_pp: 1.7, suggested_trade_krw: -240000, suggested_shares: -2 })) }),
  "/api/guru/managers": () => ({ last_updated: "2026-12-31T09:00:00", managers: MANAGERS }),
  "/api/guru/managers/zz1": () => ({ ...MANAGERS[1], period: "Q3 2026", portfolio_date: "2026-09-30", holdings: GURU_HOLDINGS }),
  "/api/guru/stats/popularity": stats,
  "/api/guru/stats/weighted": stats,
  "/api/guru/stats/allocation": (q) => allocation(Number(q.get("top")) || 30),
  "/api/batches": () => BATCHES,
  "/api/batches/fomc-coverage": () => ({ needs_update: false }),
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

  /** 도넛이 끝까지 그려져 그림 안에 있는가. count 는 조각 수, size 는 이 폭에서 그려져야 하는 지름이다. 조각은 세 시 방향에서 시작해 한 바퀴 돌아온다. 바깥 크기는 덜 돌아도 차므로 마지막 조각과 첫 조각의 사이(gap)도 본다. 다 돌면 2~4px 이다 */
  const donut = async (label, count, size) => {
    const read = () => page.evaluate(() => {
      const svg = document.querySelector(".recharts-wrapper:has(.recharts-pie) > .recharts-surface");
      if (!svg) return null;
      const pic = svg.getBoundingClientRect(), parts = [...svg.querySelectorAll(".recharts-pie-sector path")].map((el) => el.getBoundingClientRect());
      const left = Math.min(...parts.map((b) => b.left)) - pic.left, top = Math.min(...parts.map((b) => b.top)) - pic.top;
      const right = Math.max(...parts.map((b) => b.right)) - pic.left, bottom = Math.max(...parts.map((b) => b.bottom)) - pic.top;
      return { n: parts.length, gap: Math.round(parts.at(-1)?.top - parts[0]?.bottom), box: [left, top, right, bottom].map(Math.round), pic: [pic.width, pic.height].map(Math.round) };
    });
    const fits = (d) => [d.box[2] - d.box[0], d.box[3] - d.box[1]].every((v) => Math.abs(v - size) <= 4);
    const whole = (d) => d?.n === count && d.gap >= 0 && d.gap <= 4 && fits(d) && d.box[0] >= 0 && d.box[1] >= 0 && d.box[2] <= d.pic[0] && d.box[3] <= d.pic[1];
    let now = await read();
    for (let i = 0; i < 50 && !whole(now); i++) { await page.waitForTimeout(100); now = await read(); } // 처음 그릴 때 2초쯤 돌아간다
    ok(`${label}: 도넛이 끝까지 그려져 그림 안에 있다`, whole(now), JSON.stringify(now));
  };

  /** 구루 도넛의 글. 가운데 글은 도넛의 한가운데에서 조각과 겹치지 않고, 조각 위의 글은 조각 안에 있어야 한다 */
  const donutText = async (label) => {
    const at = await page.evaluate(() => {
      const box = document.querySelector(".guru-donut"), parts = [...box.querySelectorAll(".recharts-pie-sector path")];
      const onPart = (x, y) => parts.some((el) => el.isPointInFill(new DOMPoint(x, y).matrixTransform(el.getScreenCTM().inverse())));
      const corners = (el) => { const b = el.getBoundingClientRect(); return [[b.left, b.top], [b.right, b.top], [b.left, b.bottom], [b.right, b.bottom]].map(([x, y]) => onPart(x, y)); };
      const mid = (rects) => [["left", "right"], ["top", "bottom"]].map(([a, b]) => (Math.min(...rects.map((r) => r[a])) + Math.max(...rects.map((r) => r[b]))) / 2);
      const words = [...box.querySelectorAll("span")], marks = [...box.querySelectorAll("svg text")].filter((el) => el.textContent); // 작은 조각에는 빈 글이 남는다
      const ring = mid(parts.map((el) => el.getBoundingClientRect())), text = mid(words.map((el) => el.getBoundingClientRect()));
      return { words: words.length, over: words.filter((el) => corners(el).some(Boolean)).length, apart: Math.max(Math.abs(ring[0] - text[0]), Math.abs(ring[1] - text[1])), marks: marks.length, out: marks.filter((el) => !corners(el).every(Boolean)).map((el) => el.textContent) };
    });
    ok(`${label}: 도넛 가운데 글이 한가운데에 있고 조각과 겹치지 않는다`, at.words === 2 && at.over === 0 && at.apart <= 3, JSON.stringify(at));
    ok(`${label}: 조각 위의 글이 조각 안에 있다`, at.marks > 0 && at.out.length === 0, JSON.stringify(at));
  };

  /** 지금 화면에서 390→844→390 으로 돌리며 check 를 부른다. segs 는 폰에서 나오는 탭 줄의 수다 */
  const turn = async (name, segs, check) => {
    const before = asked.length;
    for (const [width, label, file] of [[390, "390", "1-390"], [844, "390→844", "2-844"], [390, "844→390", "3-390"]]) {
      await resize(width);
      await check(`${name} ${label}`, width);
      const wide = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
      ok(`${name} ${label}: 화면이 옆으로 밀리지 않는다`, wide[0] <= wide[1], wide.join(" > "));
      const bars = await page.evaluate(() => ["h1", ".seg-pad > .seg", ".page > .page-head"].map((s) => document.querySelectorAll(s).length));
      ok(`${name} ${label}: 제목과 탭이 한 번씩만 나온다`, bars[0] === 1 && (width === 390 ? bars[1] === segs && bars[2] === 0 : bars[1] === 0 && bars[2] === 1), bars.join(" "));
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
  await turn("대시보드", 1, async (label) => ok(`${label}: 종목 카드 ${HOLDINGS.length}개가 같은 카드로 남는다`, await cards.count() === HOLDINGS.length && await page.locator(".dashcard__ticker[data-kept]").count() === 1));

  await button("분석").click();
  await button(/국내/).click();
  await page.getByText("지어낸 업종 나").waitFor();
  await turn("섹터", 2, async (label) => ok(`${label}: 고른 「국내」가 남는다`, await shown(page.locator("button.is-active", { hasText: "국내" })) && await shown(page.getByText("지어낸 업종 나"))));

  await button("매크로").click();
  await page.getByRole("cell", { name: "UUP" }).click();
  await turn("매크로", 2, async (label) => {
    ok(`${label}: 고른 지표가 남는다`, await shown(page.getByRole("heading", { name: /^달러 인덱스 vs/ })));
    await placed(label, MACRO.scatter.filter((d) => d.indicator === "UUP").map((d) => [d.macro_delta, d.portfolio_return]));
  });

  await button("상관관계").click();
  await page.getByRole("heading", { name: "상관관계 히트맵" }).waitFor();
  await turn("상관관계", 2, async (label) => {
    await placed(label, HOLDINGS.map((h) => [pct(h.target_mean, h.current_price), pct(h.current_price, h.avg_cost)]));
    await donut(label, SECTORS.length, 220);
  });

  await button("리밸런싱").click();
  const weight = page.getByPlaceholder("%").first();
  await weight.fill("12.5");
  await turn("리밸런싱", 2, async (label) => ok(`${label}: 저장 전에 적은 목표 비중이 남는다`, await weight.inputValue() === "12.5", await weight.inputValue()));

  await page.goto(`${BASE}/guru`);
  const names = () => page.locator(".guru-name").allInnerTexts();
  const tickers = () => page.locator(".guru-stat-ticker").allInnerTexts();
  const word = page.locator(".m-page, .page").getByPlaceholder(/검색/); // PC 는 머리글에도 검색칸이 있다
  await button("이름순").click();
  await word.fill("지어낸 운용역");
  await turn("구루 매니저", 1, async (label) => {
    ok(`${label}: 검색어가 남는다`, await word.inputValue() === "지어낸 운용역", await word.inputValue());
    ok(`${label}: 고른 「이름순」대로 나온다`, await shown(page.locator("button.is-active", { hasText: "이름순 ↑" })) && (await names()).join() === "지어낸 운용역 가,지어낸 운용역 나", (await names()).join());
  });

  await button("인기순").click();
  await word.fill("ZZG03");
  await turn("구루 인기순", 1, async (label) => ok(`${label}: 검색어와 찾은 종목이 남는다`, await word.inputValue() === "ZZG03" && (await tickers()).join() === "ZZG03", `${await word.inputValue()} ${await tickers()}`));

  await button("투자금").click();
  await button("10명").click();
  await button("데이터 기준").click();
  await page.locator(".guru-alloc-caption", { hasText: "10종목" }).waitFor();
  await turn("구루 투자금", 1, async (label) => {
    ok(`${label}: 고른 「10명」이 남는다`, await shown(page.locator("button.is-active", { hasText: "10명" })) && (await tickers()).length === 10, `${(await tickers()).length}개`);
    ok(`${label}: 펼친 「데이터 기준」이 남는다`, await shown(page.getByText("이 화면이 세는 범위")));
  });

  await page.goto(`${BASE}/guru/zz1`);
  await button("전체 30종목 보기").click();
  const rows = page.getByTestId("holding-row"), pill = page.locator(".list-pill");
  await page.evaluate(() => { for (const s of ["[data-testid=holding-row]", ".guru-donut .recharts-wrapper"]) document.querySelector(s).dataset.kept = "1"; });
  await turn("구루 상세", 0, async (label, width) => {
    ok(`${label}: 펼친 목록 30줄과 도넛이 같은 것으로 남는다`, await rows.count() === 30 && await page.locator("[data-kept]").count() === 2, `${await rows.count()}줄 ${await page.locator("[data-kept]").count()}개`);
    await donut(label, TOP10.length + 1, width === 390 ? 260 : 328); // 그림의 높이가 폰은 320, PC 는 400 이다
    await donutText(label);
    const at = await pill.boundingBox(), view = page.viewportSize();
    ok(`${label}: 「☰ 목록」이 화면 오른쪽 아래에 하나 떠 있다`, await pill.count() === 1 && Math.abs(at.x + at.width - (view.width - 20)) <= 1 && at.y > view.height / 2 && at.y + at.height <= view.height, JSON.stringify(at));
  });

  await page.goto(`${BASE}/settings`);
  await button("해외").click();
  const heads = page.locator(".list-card > button");
  await heads.filter({ hasText: "지어낸 해외 배치 나" }).click();
  await turn("설정", 1, async (label) => {
    ok(`${label}: 고른 「해외」의 배치가 나온다`, await shown(page.locator("button.is-active", { hasText: "해외" })) && await heads.count() === 2, `${await heads.count()}개`);
    ok(`${label}: 펼친 배치만 펼친 채 남는다`, (await heads.allInnerTexts()).map((t) => t.trim().at(-1)).join("") === "▼▲" && await shown(page.getByText("주기: 매일 08:00")), (await heads.allInnerTexts()).join(" / "));
    ok(`${label}: 진단 로그가 하나다`, await page.getByTestId("diag-log-pre").count() === 1);
  });
});
