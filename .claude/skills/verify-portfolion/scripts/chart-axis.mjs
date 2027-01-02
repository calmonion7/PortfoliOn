// 리포트 상세 「지표 → 재무·수주」 실적·수주잔고 그래프와 「히스토리」 목표가 그래프의 금액 눈금과 실적 그래프의 증감률 글자가 360·1280 폭에서 잘리지 않는지, 수주잔고의 분기 이름 네 개가 모두 보이는지 본다. launch-local.sh 로 띄운 것에서만 쓴다(리포트 상세는 바깥을 부를 수 있다).
// ZZCHECK 는 미국 종목이라 브라우저에서 상세·목록 응답에 시장과 지어낸 실적을 끼워 넣고, 히스토리와 수주잔고는 지어낸 응답으로 채운다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/chart-axis.mjs --out <캡처 폴더>
import { drive, TICKER } from "./lib.mjs";

/** 최신이 먼저다. 값은 [매출, 영업이익, 순이익, FCF] */
const rows = (periods, values, unit) => periods.map((period, i) => {
  const [revenue, operating_income, net_income, fcf] = values[i].map((v) => v * unit);
  return { period, revenue, operating_income, net_income, fcf };
});
const YEARS = ["2025", "2024", "2023"], QUARTERS = ["2025-09", "2025-06", "2025-03"];
// 국내 분기는 가장 많을 때가 6개다
const KR_QUARTERS = [...QUARTERS, "2024-12", "2024-09", "2024-06"];
// 원. 매출은 최대 1조, 가장 오래된 것 하나는 적자
const KR = {
  market: "KR",
  financials_annual: rows(YEARS, [[10000, 1200, 900, 800], [8200, 700, 500, -300], [6100, -1500, -1800, 400]], 1e8),
  financials: rows(KR_QUARTERS, [[10000, 1100, 800, 200], [7400, 600, 400, 100], [5200, -1400, -1600, -200], [6800, 900, 700, 150], [6000, 500, 300, 80], [5500, 450, 250, 60]], 1e8),
};
// 원. 눈금이 조·억의 소수점 값에 걸린다. 매출은 최대 1.38조, FCF 는 최대 2.9억. 최신 연간 영업이익의 증감률은 네 자리(+1242.9%)
const KR_DECIMAL = {
  market: "KR",
  financials_annual: rows(YEARS, [[13800, 9400, 900, 2.9], [12000, 700, 500, 1.2], [10000, 600, 400, 0.8]], 1e8),
  financials: rows(QUARTERS, [[13800, 1100, 800, 2.9], [12000, 600, 400, 1.2], [10000, 500, 300, 0.8]], 1e8),
};
// 달러. FCF 는 최대 250B
const US = {
  market: "US",
  financials_annual: rows(YEARS, [[400, 120, 90, 250], [350, 100, 80, 180], [300, 80, 60, 120]], 1e9),
  financials: rows(QUARTERS, [[100, 30, 22, 60], [90, 26, 20, 50], [80, 22, 18, 40]], 1e9),
};

// 목표가가 백만 원대인 날짜들. 비교 표는 상세를 더 부르지 않게 has_snapshot 을 끈다
const HISTORY = ["2026-12-01", "2026-12-08", "2026-12-15", "2026-12-22"].map((date, i) => ({
  date, has_snapshot: false, price: 1_100_000 + i * 20_000,
  target_high: 1_500_000 + i * 10_000, target_mean: 1_350_000 + i * 10_000, target_low: 1_200_000,
  rsi_daily: 50 + i, rsi_weekly: 55, rsi_monthly: 60,
}));

// 억원. 왼쪽 눈금의 가장 큰 값이 「1,800억」이 된다. 부문 있음은 분기 합의 최대가 1,800억
const BACKLOG_AMOUNTS = [1200, 1500, 1650, 1800];
const BACKLOG = ["2024Q4", "2025Q1", "2025Q2", "2025Q3"].map((quarter, i) => ({ quarter, amount: BACKLOG_AMOUNTS[i], unit: "억원", source: "dart", segments: null }));
const BACKLOG_SEGMENTED = BACKLOG.map((row) => ({
  ...row,
  segments: [{ sector: "방산", entity: "가상방산", amount: row.amount - 600 }, { sector: "해양", entity: "가상해양", amount: 600 }],
}));

await drive("chart-axis", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter, tab } = t;
  let summary = KR;
  // 수주잔고를 재는 동안만 채운다. 늘 주면 막대가 있는 그림으로 FCF 그래프를 고르는 단언에 두 개가 걸린다
  let backlog = {};
  await page.route(new RegExp(`/api/report/${TICKER}/\\d{4}-\\d{2}-\\d{2}$`), async (r) => {
    const response = await r.fetch();
    const body = await response.json();
    await r.fulfill({ response, json: { ...body, summary: { ...body.summary, ...summary } } });
  });
  // 히스토리의 시장은 상세가 아니라 목록에서 온다
  await page.route("**/api/report/list", async (r) => {
    const response = await r.fetch();
    const body = await response.json();
    body.stocks[TICKER].market = summary.market;
    await r.fulfill({ response, json: body });
  });
  await page.route(`**/api/report/${TICKER}/history`, (r) => r.fulfill({ json: HISTORY }));
  await page.route(`**/api/report/${TICKER}/moves`, (r) => r.fulfill({ json: { threshold_pct: 5, moves: [], closes: [] } }));
  // 국내 종목으로 보이면 바깥을 부를 수 있는 주소
  await page.route(`**/api/stocks/${TICKER}/news**`, (r) => r.fulfill({ json: { news: [] } }));
  await page.route(`**/api/report/${TICKER}/backlog`, (r) => r.fulfill({ json: backlog }));

  const openDetail = async () => {
    await page.goto(`${BASE}/reports`);
    await tab("관심").click();
    // 768px 이하에서는 카드 대신 목록이 보인다
    await page.locator(".stock-card, .report-item").filter({ hasText: TICKER }).filter({ visible: true }).click();
  };
  const open = async () => {
    await openDetail();
    await page.getByRole("button", { name: "📈 지표" }).click();
    await page.getByRole("button", { name: "재무·수주", exact: true }).click();
  };
  const charts = page.locator(".recharts-wrapper > svg");
  /** 그림 왼쪽·오른쪽 밖으로 나간 글자. 그림(svg)은 밖으로 나간 글자를 넘침 없이 잘라 버린다 */
  const cutOff = (svg, selector) => svg.evaluate((el, selector) => {
    const box = el.getBoundingClientRect();
    return [...el.querySelectorAll(selector)].flatMap((n) => {
      const b = n.getBoundingClientRect();
      return b.left < box.left - 1 || b.right > box.right + 1 ? [`${n.textContent} [${(b.left - box.left).toFixed(1)}, ${(b.right - box.left).toFixed(1)}] / ${box.width}`] : [];
    });
  }, selector);
  /** 눈금 글자와, 그 가운데 잘린 것 */
  const ticks = async (svg) => {
    await svg.locator("text.recharts-cartesian-axis-tick-value").first().waitFor();
    await svg.evaluate((el) => Promise.all(el.closest(".anim-fade-up").getAnimations().map((a) => a.finished))); // 나타나는 도중에는 크기가 다르다
    await page.waitForTimeout(1800); // 자동 너비는 글자를 그려 잰 뒤에 정해지고, 선은 1.5초 동안 그려진다(캡처에 다 남게)
    const tick = "text.recharts-cartesian-axis-tick-value";
    return { all: await svg.locator(tick).allTextContents(), cut: await cutOff(svg, tick) };
  };
  /** 실적 그래프의 증감률 글자, 그 가운데 잘린 것, 같은 선의 이웃끼리 겹친 것. ticks 로 다 그려진 뒤에 부른다 */
  const changes = async (svg) => {
    await svg.locator("text", { hasText: /^[+-]\d+\.\d%$/ }).first().waitFor(); // 선이 다시 그려지는 동안에는 증감률 글자가 없다
    const found = await svg.evaluate((el) => {
      const texts = [...el.querySelectorAll("text")].filter((n) => /^[+-]\d+\.\d%$/.test(n.textContent));
      texts.forEach((n) => n.setAttribute("data-chg", ""));
      // 선마다 글자 색(올랐으면 위, 내렸으면 아래)이 섞이므로 색이 아니라 LabelList 묶음으로 선을 가른다
      const lines = new Map();
      texts.forEach((n) => lines.set(n.parentNode, [...(lines.get(n.parentNode) ?? []), n]));
      const overlap = [...lines.values()].flatMap((line) => line.slice(1).flatMap((n, i) => {
        const a = line[i].getBoundingClientRect(), b = n.getBoundingClientRect();
        return a.right > b.left && a.bottom > b.top && b.bottom > a.top ? [`${line[i].textContent} | ${n.textContent} (${(a.right - b.left).toFixed(1)}px)`] : [];
      }));
      return { all: texts.map((n) => n.textContent), lines: lines.size, overlap };
    });
    return { ...found, cut: await cutOff(svg, "text[data-chg]") };
  };
  const fits = async (label) => {
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    ok(`${label}: 문서가 가로로 넘치지 않는다`, wide[0] <= wide[1], wide.join(" > "));
  };

  await enter();
  for (const [width, height] of [[360, 780], [1280, 900]]) {
    await page.setViewportSize({ width, height });

    summary = KR;
    await open();
    for (const [step, name, title] of [[1, "연간", "📈 연간 실적 추이"], [2, "분기", "📊 분기 실적 추이"], [3, "연간", "📈 연간 실적 추이"]]) {
      await page.getByRole("button", { name: new RegExp(`${name}$`) }).click();
      await page.getByText(title, { exact: true }).waitFor();
      const label = `${width} ${step}번째 ${name}`;
      const seen = await ticks(charts.first());
      ok(`${label}: 네 자리 억 눈금과 음수 억 눈금이 있다`, seen.all.some((v) => /^\d{4}억$/.test(v)) && seen.all.some((v) => /^-\d+억$/.test(v)), seen.all.join(" "));
      ok(`${label}: 축 글자가 잘리지 않는다`, seen.cut.length === 0, seen.cut.join(" / "));
      const chg = await changes(charts.first());
      ok(`${label}: 매출·영업이익 증감률 글자가 있고 잘리지 않는다`, chg.lines === 2 && chg.cut.length === 0, `${chg.all.join(" ")} / ${chg.cut.join(" / ")}`);
      if (name === "분기") {
        ok(`${label}: 마지막 증감률 +35.1% 가 있다`, chg.all.includes("+35.1%"), chg.all.join(" "));
        ok(`${label}: 같은 선의 이웃한 증감률 글자가 겹치지 않는다`, chg.overlap.length === 0, chg.overlap.join(" / "));
      }
      await fits(label);
      await charts.first().evaluate((el) => el.scrollIntoView({ block: "center" }));
      await snap(`${width}-${step}-${name}`, false);
    }

    summary = KR;
    for (const [name, data, title] of [
      ["부문 없음", BACKLOG, "📦 수주잔고 추이"],
      ["부문 있음", BACKLOG_SEGMENTED, "📦 수주잔고 추이 (사업부문별)"],
    ]) {
      backlog = data;
      await open();
      const label = `${width} 수주잔고 ${name}`;
      // 제목(.rpt-title)을 바로 아래에 둔 카드
      const chart = page.locator("div:has(> .rpt-title)").filter({ has: page.getByText(title, { exact: true }) }).locator(".recharts-wrapper > svg");
      const seen = await ticks(chart);
      ok(`${label}: 네 자리 억 눈금이 있다`, seen.all.some((v) => /^\d,\d{3}억$/.test(v)), seen.all.join(" "));
      ok(`${label}: 분기 이름이 모두 보인다`, data.every((d) => seen.all.includes(d.quarter)), seen.all.join(" "));
      ok(`${label}: 축 글자가 잘리지 않는다`, seen.cut.length === 0, seen.cut.join(" / "));
      await fits(label);
      await chart.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await page.mouse.move(0, 0); // 탭을 누른 자리에 남은 마우스가 띄운 툴팁이 눈금을 가린다
      await snap(`${width}-backlog-${data === BACKLOG ? "single" : "segmented"}`, false);
    }
    backlog = {};

    summary = KR_DECIMAL;
    await open();
    await page.getByText("📈 연간 실적 추이", { exact: true }).waitFor();
    for (const [name, chart, decimal] of [
      ["실적", charts.first(), /^\d+\.\d{1,2}조$/],
      ["FCF", charts.filter({ has: page.locator(".recharts-bar") }), /^\d+\.\d{1,2}억$/],
    ]) {
      const label = `${width} 국내 소수점 ${name}`;
      const seen = await ticks(chart);
      ok(`${label}: 소수점 눈금이 있다`, seen.all.some((v) => decimal.test(v)), seen.all.join(" "));
      ok(`${label}: 같은 눈금 글자가 겹치지 않는다`, new Set(seen.all).size === seen.all.length, seen.all.join(" "));
      ok(`${label}: 축 글자가 잘리지 않는다`, seen.cut.length === 0, seen.cut.join(" / "));
      if (name === "실적") {
        const chg = await changes(chart);
        ok(`${label}: 네 자리 증감률 +1242.9% 가 있다`, chg.all.includes("+1242.9%"), chg.all.join(" "));
        ok(`${label}: 증감률 글자가 잘리지 않는다`, chg.cut.length === 0, chg.cut.join(" / "));
      }
      await fits(label);
      await chart.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await snap(`${width}-decimal-${name}`, false);
    }

    summary = KR;
    await openDetail();
    await page.getByRole("button", { name: /히스토리/ }).click();
    for (const [step, name] of [[1, "목표가"], [2, "RSI"], [3, "목표가"]]) {
      await page.getByRole("button", { name, exact: true }).click();
      if (name === "RSI") { await page.getByText("과매수", { exact: true }).waitFor(); continue; }
      const label = `${width} ${step}번째 목표가`;
      await page.getByText("과매수", { exact: true }).waitFor({ state: "detached" });
      const seen = await ticks(charts.first());
      ok(`${label}: ₩1,000,000 이상 눈금이 있다`, seen.all.some((v) => /^₩\d(,\d{3}){2}$/.test(v)), seen.all.join(" "));
      ok(`${label}: 축 글자가 잘리지 않는다`, seen.cut.length === 0, seen.cut.join(" / "));
      await fits(label);
      await charts.first().evaluate((el) => el.scrollIntoView({ block: "center" }));
      await snap(`${width}-target-${step}`, false);
    }

    summary = US;
    await open();
    await page.getByText("📈 연간 실적 추이", { exact: true }).waitFor();
    const fcf = charts.filter({ has: page.locator(".recharts-bar") });
    const seen = await ticks(fcf);
    ok(`${width} 미국 FCF: 세 자리 B 눈금이 있다`, seen.all.some((v) => /^\d{3}\.\dB$/.test(v)), seen.all.join(" "));
    ok(`${width} 미국 FCF: 축 글자가 잘리지 않는다`, seen.cut.length === 0, seen.cut.join(" / "));
    await fits(`${width} 미국 FCF`);
    await fcf.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await snap(`${width}-us-fcf`, false);
  }
});
