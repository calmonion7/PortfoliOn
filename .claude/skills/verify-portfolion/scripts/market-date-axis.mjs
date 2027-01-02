// 「시장지표」 카드 14개의 차트에서 X축 날짜가 360·390·1280 폭에서 겹치거나 잘리지 않고 처음과 끝 날짜를 보이는지, 세로 점선이 날짜 자리와 맞는지, 선이 끊기지 않고 끝까지 이어지는지 본다. 「수급지표」의 대차잔고 차트도 같은 것을 보고, 레버리지 차트는 세로 점선만 본다. launch-local.sh 로 띄운 것에서만 쓴다.
// 전용 DB 에는 시장 자료가 없고 서버는 바깥에 물으므로, /api/market/ 는 브라우저에서 모두 지어낸 응답으로 막는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/market-date-axis.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

const iso = (d) => d.toISOString().slice(0, 10);
/** 2026-12-30 까지의 평일 n개 */
const days = (n) => {
  const out = [];
  for (const d = new Date("2026-12-30T00:00:00Z"); out.length < n; d.setUTCDate(d.getUTCDate() - 1)) if (d.getUTCDay() % 6) out.unshift(iso(d));
  return out;
};
/** 2026-12 까지의 달 n개. FRED 월간 자료처럼 매달 1일로 적는다 */
const months = (n) => Array.from({ length: n }, (_, i) => iso(new Date(Date.UTC(2026, 12 - n + i, 1))));
const line = (dates, from, step) => dates.map((date, i) => ({ date, value: +(from + i * step).toFixed(2) }));

// 개수는 서버가 실제로 주는 길이에 맞춘다: 시세 1년, 선물 120봉, 심리 60일, 방향 신호 180일, FRED 3~9년
const YEAR = days(260), FUTURES = days(120), MOOD = days(60), SIGNAL = days(180), DAILY3Y = days(780);
const MONTHS3Y = months(36), FORMATION = months(82), LABOR = months(70), INFLATION = months(100);
const price = (current) => ({ current, change_pct: 0.4, unit: "USD" });
const survey = (from) => ({ history: line(LABOR, from, 90), latest: from + 6210, latest_date: LABOR.at(-1), change_12m: 1080 });
const sector = (from) => ({ ma3: line(FORMATION, from, 20), latest_raw: from + 1650, latest_ma3: from + 1620, latest_date: FORMATION.at(-1), prev_raw: from + 1600 });
const inflation = (from) => ({ history: line(INFLATION, from, 0.01), latest: from + 0.99, latest_date: INFLATION.at(-1) });
const signal = (date, i) => ({ date, signal: ["bullish", "bearish", "neutral"][i % 3], composite_pct: [0.7, -0.8, 0.1][i % 3], band: 0.4, actual_close_pct: [0.5, -0.6, 0.2][i % 3], hit: true });
// 모양은 backend/services/lending_service.py 의 get_lending_data 와 같다
const LENDINGS = MONTHS3Y.map((date, i) => ({ date, foreign_borrow: +(60 + i * 0.5).toFixed(2), domestic_borrow: +(30 + i * 0.3).toFixed(2), foreign_lend: +(10 + i * 0.1).toFixed(2), domestic_lend: +(45 + i * 0.2).toFixed(2), borrow_foreign_ratio: 66.7 }));
const MEMORY = "지어낸 DRAM 16Gb", CREDIT = days(90).map((date, i) => ({ date, total_credit: +(18 + i * 0.02).toFixed(2), liquidation_ratio: +(0.5 + (i % 7) * 0.05).toFixed(2) }));
const REPLIES = {
  indices: { indices: { gspc: { current: 5777, change_pct: 0.4, history: line(YEAR, 5000, 3) }, sox: { current: 5100, change_pct: 0.4, history: line(YEAR, 4000, 4) } } },
  semiconductor: { categories: [{ key: "dram", label: "DRAM", updated_at: YEAR.at(-1), items: [{ id: "dram:475", name: MEMORY, avg: 12.3, change_pct: 0.4, history: line(YEAR, 5, 0.02) }] }] },
  leverage: { history: CREDIT, latest: CREDIT.at(-1), signals: {} },
  lending: { history: LENDINGS, latest: LENDINGS.at(-1) },
  "kospi-futures": { current: { price: 900, change_pct: 0.4, basis: 1.2, contract: "F 202703" }, history: FUTURES.map((date, i) => ({ date, close: 800 + i })) },
  treasury: {
    rates: Object.fromEntries(["3m", "5y", "10y", "30y"].map((k) => [k, { current: 4.2, change_bp: 1.5 }])),
    history: { "3m": line(YEAR, 4.5, -0.003), "10y": line(YEAR, 4.1, 0.002) },
  },
  fx: { rates: { usdkrw: price(1390) }, history: { usdkrw: line(YEAR, 1330, 0.25) } },
  vix: { current: 18.4, change: 0.3, history: line(YEAR, 14, 0.07) },
  "fear-greed": { score: 52, rating: "neutral", previous_close: 50, history: line(MOOD, 30, 0.4) },
  commodities: {
    prices: { gold: price(2700), oil: price(72), copper: price(4.5) },
    history: { gold: line(YEAR, 2400, 1.2), oil: line(YEAR, 66, 0.03), copper: line(YEAR, 4, 0.002) },
  },
  "econ-indicators": { cpi: line(MONTHS3Y, 305, 0.6), unemployment: line(MONTHS3Y, 3.7, 0.02) },
  "macro-signals": { yield_curve: line(DAILY3Y, -0.5, 0.002), hy_spread: line(DAILY3Y, 3, 0.003), m2: line(MONTHS3Y, 20800, 40), fed_funds: line(DAILY3Y, 5.3, -0.002), signals: {} },
  "trimmed-inflation": { core_pce: inflation(2), headline_pce: inflation(1.8), dallas_trimmed: inflation(2.3), cleveland_trimmed: inflation(2.6) },
  "labor-surveys": { household: survey(156000), establishment: survey(150000) },
  "business-formation": { information: sector(4000), professional: sector(12000) },
  "kospi-signal": { current: { ...signal(SIGNAL.at(-1), 0), drivers: { sp500: 0.9, nasdaq: 1.1, usdkrw: -0.2, sox: 1.3 } }, history: SIGNAL.map(signal), hit_rate: 0.58, neutral: { total: 12, hit: 7 } },
};

/** 그리는 자료의 처음과 끝 날짜를 화면의 표기로 */
const ends = (dates, from, to) => [dates[0], dates.at(-1)].map((d) => d.slice(from, to)).join("…");
const DAY = ends(YEAR.slice(-252), 5), M36 = ends(MONTHS3Y, 0, 7), D780 = ends(DAILY3Y, 0, 7);
/** 카드 이름 → 차트마다 [소제목의 앞부분, 처음…끝 날짜]. 카드에 차트가 더 있거나 덜 있으면 실패한다 */
const CARDS = {
  "주요 지수": [["S&P 500 추이", DAY]],
  반도체: [["SOX 추이", DAY], [MEMORY, ends(YEAR, 5)]],
  "코스피200 선물": [["일봉 종가 추이", ends(FUTURES, 5)]],
  "미국 국채금리": [["3개월 / 10년 금리 추이", DAY]],
  환율: [["USD/KRW 추이", DAY]],
  "변동성지수 (VIX)": [["VIX 추이", DAY]],
  "공포·탐욕지수 (Fear & Greed)": [["추이 (최근 60일)", ends(MOOD, 5)]],
  원자재: [["금 추이", DAY], ["WTI 추이", DAY], ["구리 추이", DAY]],
  "경제지표 (미국)": [["CPI", M36], ["실업률", M36]],
  "매크로 신호 (미국)": [["장단기 금리차", D780], ["하이일드 스프레드", D780], ["M2 통화량", M36], ["연방기금금리", D780]],
  "절사평균 물가 (미국)": [["전년동월비", ends(INFLATION, 0, 7)]],
  "고용 조사 격차 (미국)": [["가계조사(좌)", ends(LABOR, 0, 7)]],
  "신규 창업 신청 (미국)": [["정보", ends(FORMATION, 0, 7)], ["전문·과학·기술", ends(FORMATION, 0, 7)]],
  "코스피 방향 신호": [["합성 신호 vs 실제", ends(SIGNAL.slice(-60), 5)]],
};
/** 대차잔고 카드에는 소제목이 없다. 이 차트만 날짜를 2024.01 꼴로 적는다 */
const LENDING = "대차잔고 추이 (내외국인)", LENDING_WANT = [["", ends(MONTHS3Y, 0, 7).replaceAll("-", ".")]];

await drive("market-date-axis", "http://127.0.0.1:4370", async ({ BASE, page, ok, snap, enter }) => {
  let down = []; // 실패로 답할 자료
  let asked = 0; // /api/market/ 요청 수
  await page.route(/\/api\/market\//, (r) => {
    asked++;
    const name = new URL(r.request().url()).pathname.split("/").pop(), json = !down.includes(name) && REPLIES[name];
    return r.fulfill(json ? { json } : { status: 500, json: { detail: "지어낸 실패" } });
  });
  await page.emulateMedia({ reducedMotion: "reduce" }); // 카드는 화면에 들어올 때 나타난다. 캡처에 다 남게

  // 끝 날짜의 글자는 안쪽으로 밀릴 수 있다. 점선은 글자가 아니라 날짜마다 축에 그은 짧은 눈금 선과 견준다
  const marks = (els) => els.map((box) => {
    const xs = (group) => [...box.querySelectorAll(`.recharts-wrapper > .recharts-surface ${group} line`)].map((l) => +l.getAttribute("x1")).sort((a, b) => a - b);
    return { ticks: xs(".recharts-xAxis-tick-lines"), grid: xs(".recharts-cartesian-grid-vertical") };
  });
  const level = ({ ticks, grid }) => ticks.length > 0 && ticks.length === grid.length && ticks.every((x, i) => Math.abs(x - grid[i]) <= 1);

  // stroke-dasharray 는 선과 공백의 길이를 번갈아 적은 것이다. 폭이 바뀐 뒤 옛 길이가 남으면 선이 끝나기 전에 긴 공백이 온다. 점선의 공백은 짧다
  const torn = (els) => els.map((box) => {
    const paths = [...box.querySelectorAll(".recharts-line-curve")];
    return {
      n: paths.length,
      holes: paths.flatMap((path) => {
        const total = path.getTotalLength(), dash = path.getAttribute("stroke-dasharray") || "", parts = dash.split(/[,\s]+/).map(parseFloat).filter((v) => v >= 0);
        if (!parts.some((v) => v > 0)) return [];
        for (let i = 0, at = 0; at < total - 1; i++) { if (i % 2 && parts[i % parts.length] > 20) return [`선 ${total.toFixed(1)}px 에 ${dash.slice(-30)}`]; at += parts[i % parts.length]; }
        return [];
      }),
    };
  });

  const cardOf = (title) => page.locator(".reveal", { has: page.locator(`.mkt-title:text-is("${title}")`) });
  /** boxes 는 차트 하나씩을 감싼 상자, want 는 차트마다 [소제목의 앞부분, 처음…끝 날짜] */
  const measure = async (label, boxes, want) => {
    await boxes.nth(want.length - 1).waitFor().catch(() => {}); // 없으면 아래 단언이 카드 이름으로 실패한다
    await page.evaluate(() => document.fonts.ready);
    // 날짜는 클래스가 아니라 기하로 고른다: 그림 안 글자 가운데 가장 아래 행
    const charts = await boxes.evaluateAll((els) => els.map((box) => {
      const svg = box.querySelector(".recharts-wrapper > .recharts-surface");
      const all = [...svg.querySelectorAll("text")].map((t) => ({ text: t.textContent, ...t.getBoundingClientRect().toJSON() })).filter((r) => r.width > 0);
      const low = Math.max(...all.map((r) => r.top));
      const row = all.filter((r) => low - r.top <= 2).sort((a, b) => a.left - b.left);
      // 카드는 넘치는 것을 잘라 낸다. 그림이 카드보다 넓으면 보이는 끝은 카드의 끝이다
      const pic = svg.getBoundingClientRect(), edge = box.closest(".reveal").getBoundingClientRect();
      const left = Math.max(pic.left, edge.left), right = Math.min(pic.right, edge.right);
      return {
        sub: box.querySelector(".sub")?.textContent ?? "", n: row.length, ends: `${row[0].text}…${row.at(-1).text}`,
        gap: +Math.min(...row.slice(1).map((r, i) => r.left - row[i].right)).toFixed(1),
        cut: row.filter((r) => r.left < left - 0.5 || r.right > right + 0.5 || r.bottom > pic.bottom + 0.5).map((r) => r.text),
      };
    }));
    // 점선은 날짜가 정해진 뒤에 그려진다. 자리가 잡히기를 잠깐 기다리고, 그래도 어긋나면 아래에서 실패한다
    let lines = await boxes.evaluateAll(marks);
    for (let i = 0; i < 20 && !lines.every(level); i++) { await page.waitForTimeout(100); lines = await boxes.evaluateAll(marks); }
    const curves = await boxes.evaluateAll(torn);
    const all = (f) => charts.length > 0 && charts.every(f), say = (f) => charts.map((c, i) => `${c.sub}: ${f(c, i)}`).join(" / ");
    ok(`${label}: 차트 ${want.length}개를 찾았다`, charts.length === want.length && want.every(([sub], i) => charts[i].sub.startsWith(sub)), charts.map((c) => c.sub).join(" / ") || "없음");
    ok(`${label}: 날짜가 2개 이상이다`, all((c) => c.n >= 2), say((c) => c.n));
    ok(`${label}: 이웃 날짜 사이가 2px 이상이다`, all((c) => c.gap >= 2), say((c) => `${c.n}개, 가장 좁은 사이 ${c.gap}px`));
    ok(`${label}: 첫 날짜와 마지막 날짜가 자료의 처음·끝이다`, all((c, i) => c.ends === want[i]?.[1]), say((c, i) => `${c.ends} ≠ ${want[i]?.[1]}`));
    ok(`${label}: 날짜가 그림 밖으로 잘리지 않는다`, all((c) => c.cut.length === 0), say((c) => c.cut.join(" ") || "-"));
    ok(`${label}: 세로 점선이 날짜 자리와 맞다`, all((_, i) => level(lines[i])), say((_, i) => level(lines[i]) ? "-" : `날짜 ${lines[i].ticks.map(Math.round).join("·")} 점선 ${lines[i].grid.map(Math.round).join("·")}`));
    ok(`${label}: 선이 끊기지 않고 끝까지 이어진다`, all((_, i) => curves[i].n > 0 && curves[i].holes.length === 0), say((_, i) => curves[i].holes.join(" ") || (curves[i].n ? "-" : "선이 없음")));
    console.log(`  ${say((c) => `날짜 ${c.n}개, 가장 좁은 사이 ${c.gap}px`)}`);
  };
  const check = (width, title) => measure(`${width} ${title}`, cardOf(title).locator(".chartbox", { has: page.locator(".recharts-wrapper text") }), CARDS[title]);
  const checkLending = async (label) => {
    const boxes = cardOf(LENDING).locator(".recharts-responsive-container", { has: page.locator(".recharts-wrapper text") });
    await measure(`${label} 대차잔고`, boxes, LENDING_WANT);
    const n = await cardOf(LENDING).locator(".recharts-line-curve").count();
    ok(`${label} 대차잔고: 선이 4개다`, n === 4, `${n}개`);
    await fits(`${label} 대차잔고`);
    await snap(`${label.replaceAll(" ", "-").replace("→", "-")}-lending`, false);
  };
  const openLending = () => cardOf(LENDING).getByRole("button").first().click();
  /** 펼친 채로 폭을 바꾸고, 그려져 있던 그림이 모두 새 폭에 들어갈 때까지 기다린다 */
  const resize = async (width) => {
    await page.setViewportSize({ width, height: 14000 });
    await page.waitForFunction(() => {
      const pics = [...document.querySelectorAll(".recharts-responsive-container .recharts-wrapper > .recharts-surface")];
      return pics.length > 0 && pics.every((svg) => Math.abs(svg.getBoundingClientRect().width - svg.closest(".recharts-responsive-container").getBoundingClientRect().width) <= 1);
    });
  };
  const fits = async (width) => {
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    ok(`${width}: 문서가 가로로 넘치지 않는다`, wide[0] <= wide[1], wide.join(" > "));
  };

  await enter();
  for (const width of [360, 390, 1280]) {
    // 카드를 모두 펼친 길이보다 긴 창으로 연다. 펼친 카드가 모두 창 안에 들어 전체 페이지 캡처가 필요 없다
    await page.setViewportSize({ width, height: 14000 });
    await page.goto(`${BASE}/market/indicators`);
    for (const title of Object.keys(CARDS)) {
      const head = cardOf(title).getByRole("button").first();
      if (title !== "주요 지수" && title !== "반도체") await head.click(); // 주요 지수와 반도체는 처음부터 펼쳐져 있다
      await check(width, title);
    }
    await fits(width);
    await snap(`${width}-indicators`, false);
    if (width === 360) {
      const card = cardOf("주요 지수"), head = card.getByRole("button").first();
      await head.click();
      await card.locator(".chartbox").waitFor({ state: "detached" });
      await head.click();
      await check("360 다시 펼침", "주요 지수");
      await fits("360 다시 펼침");
    }
  }

  // 펼친 채로 폭을 바꾼다. 768 을 넘나들어도 카드는 펼친 채 남고 자료를 다시 받지 않는다.
  // 앞 반복이 1280 에서 끝났으므로 줄이기부터 하고, 이어서 폰을 돌리듯 390→844→390 으로 간다
  const before = asked;
  for (const [width, label] of [[900, "1280→900"], [360, "1280→360"], [390, ""], [844, "390→844"], [390, "844→390"]]) {
    await resize(width);
    if (!label) continue; // 360 에서 390 으로 옮기기만 한다
    for (const title of Object.keys(CARDS)) await check(label, title);
    await fits(label);
    await snap(`${label.replace("→", "-")}-indicators`, false);
  }
  ok("폭을 바꾸는 동안 /api/market/ 요청이 늘지 않는다", before > 0 && asked === before, `${before} → ${asked}`);

  // 라이브러리가 글자를 잰 크기는 앞에 그린 차트의 것이 남는다. 새로 연 화면에서 월별 차트를 가장 먼저 그려 본다
  const first = "고용 조사 격차 (미국)";
  // 반도체 메모리 차트가 먼저 그려지지 않게 지수와 함께 실패시킨다
  const noIndex = ["indices", "semiconductor"];
  for (const [width, fail] of [[390, []], [360, noIndex], [390, noIndex], [1280, noIndex]]) {
    down = fail;
    await page.setViewportSize({ width, height: 14000 });
    await page.goto(`${BASE}/market/indicators`);
    await cardOf(first).getByRole("button").first().click();
    await check(`${width} 먼저 펼침${fail.length ? ", 지수 실패" : ""}`, first);
  }

  // 레버리지 카드는 수급지표에 있고 .chartbox 와 소제목이 없다. 처음부터 펼쳐져 있고, 새로 연 화면의 첫 차트다
  down = [];
  const leverage = page.locator(".reveal", { has: page.locator('.mkt-title:has-text("한국 레버리지")') }).locator(".recharts-responsive-container");
  const dotted = async (label) => {
    await leverage.locator(".recharts-xAxis-tick-lines line").first().waitFor().catch(() => {});
    await page.evaluate(() => document.fonts.ready);
    let lines = await leverage.evaluateAll(marks);
    for (let i = 0; i < 20 && !lines.every(level); i++) { await page.waitForTimeout(100); lines = await leverage.evaluateAll(marks); }
    ok(`${label} 레버리지: 날짜가 2개 이상이고 세로 점선이 날짜 자리와 맞다`, lines.length === 1 && lines[0].ticks.length >= 2 && level(lines[0]),
      lines.map((l) => `날짜 ${l.ticks.map(Math.round).join("·")} 점선 ${l.grid.map(Math.round).join("·")}`).join(" / ") || "차트가 없음");
    await snap(`${label.replace("→", "-")}-flow`, false);
  };
  // 대차잔고 카드는 접혀 있다. 레버리지 다음에 펼친다
  for (const width of [360, 390, 1280]) {
    await page.setViewportSize({ width, height: 1400 });
    await page.goto(`${BASE}/market/flow`);
    await dotted(`${width}`);
    await openLending();
    await checkLending(`${width}`);
    if (width === 360) {
      await openLending();
      await cardOf(LENDING).locator(".recharts-responsive-container").waitFor({ state: "detached" });
      await openLending();
      await checkLending("360 다시 펼침");
    }
  }
  await resize(360);
  await dotted("1280→360");
  await checkLending("1280→360");

  // 레버리지가 실패하면 대차잔고가 새 화면의 첫 차트다
  down = ["leverage"];
  for (const width of [360, 390, 1280]) {
    await page.setViewportSize({ width, height: 1400 });
    await page.goto(`${BASE}/market/flow`);
    await openLending();
    await checkLending(`${width} 먼저 펼침`);
  }
});
