// 리포트 히스토리 탭의 「크게 움직인 날」이 1280·390 폭에서 넘치지 않고 보이는지, 한 달 주가 선과 점이 그려지는지, 0건과 실패 문구가 나오는지 본다. launch-local.sh 로 띄운 것에서만 쓴다(리포트 상세는 바깥을 부를 수 있다).
// 움직인 날 주소만 브라우저에서 지어낸 응답으로 채우므로 일봉을 받으러 바깥에 나가지 않는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/history-moves.mjs --out <캡처 폴더>
import { drive, TICKER } from "./lib.mjs";

const LONG = "검증용 가짜 종목, 차세대 반도체 장비 대규모 공급계약 체결 소식에 증권가가 연간 실적 전망치를 잇달아 올려 잡았다는 아주 긴 제목의 지어낸 기사";
const news = (i, title = `지어낸 기사 ${i}`) => ({ title, link: `https://example.invalid/news/${i}`, publisher: "가상일보", date: "2026-12-18" });
const MOVES = [
  {
    date: "2026-12-18", change_pct: 6.2, news: [news(1, LONG)],
    disclosures: [{ rcept_no: "1", rcept_dt: "2026-12-17", report_nm: "단일판매ㆍ공급계약체결(자율공시)(지어낸 공시)", pblntf_ty: "I", dart_url: "https://example.invalid/dart/1" }],
  },
  { date: "2026-12-11", change_pct: -5.4, news: [], disclosures: [] },
  { date: "2026-12-04", change_pct: 8, news: [11, 12, 13, 14, 15, 16].map((i) => news(i)), disclosures: [] },
];
// 한 달 종가(과거→현재). 움직인 날의 등락률은 MOVES 와 맞고 나머지 날은 1% 안쪽으로 움직인다
const CLOSES = [
  ["2026-11-27", 100], ["2026-11-30", 100.8], ["2026-12-01", 100.2], ["2026-12-02", 99.5], ["2026-12-03", 100],
  ["2026-12-04", 108], ["2026-12-07", 108.9], ["2026-12-08", 108.2], ["2026-12-09", 109], ["2026-12-10", 110],
  ["2026-12-11", 104.06], ["2026-12-14", 103.4], ["2026-12-15", 104.1], ["2026-12-16", 104.8], ["2026-12-17", 105],
  ["2026-12-18", 111.51], ["2026-12-21", 111], ["2026-12-22", 111.9], ["2026-12-23", 112.4], ["2026-12-24", 112],
].map(([date, close]) => ({ date, close }));

await drive("history-moves", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter, tab } = t;
  let reply = { json: { threshold_pct: 5, moves: MOVES, closes: CLOSES } };
  await page.route("**/api/report/*/moves", (r) => r.fulfill(reply));
  const title = page.getByText("최근 한 달, 크게 움직인 날", { exact: true });
  const section = page.locator("div:has(> .rpt-title)").filter({ has: title });
  // 폭에 따라 종목이 카드(.stock-card)나 목록 줄(.report-item)로 그려진다
  const item = page.locator(".stock-card:visible, .report-item:visible").filter({ hasText: TICKER });
  const open = async () => {
    await page.goto(`${BASE}/reports`);
    await tab("관심").click();
    await item.click();
    await page.getByRole("button", { name: /히스토리/ }).click();
    await title.waitFor();
  };
  const line = section.locator(".recharts-line-curve"), dots = section.locator(".recharts-reference-dot circle");
  /** 점 세 개가 왼쪽부터 빨강·파랑·빨강이고 모두 선 위에 있다. 점에 올리면 그날 종가와 등락률이 나온다 */
  const chart = async (label) => {
    await dots.nth(2).waitFor();
    ok(`${label}: 선 1개와 점 3개`, await line.count() === 1 && await dots.count() === 3, `${await line.count()} · ${await dots.count()}`);
    const seen = await section.evaluate((el) => {
      const paint = (v) => { const n = document.createElement("i"); n.style.color = `var(${v})`; el.append(n); const c = getComputedStyle(n).color; n.remove(); return c; };
      const path = el.querySelector(".recharts-line-curve"), len = path.getTotalLength();
      const names = { [paint("--up")]: "up", [paint("--down")]: "down" };
      return [...el.querySelectorAll(".recharts-reference-dot circle")].map((c) => {
        const x = +c.getAttribute("cx"), y = +c.getAttribute("cy");
        let gap = Infinity;
        for (let d = 0; d <= len; d += 0.5) { const p = path.getPointAtLength(d); gap = Math.min(gap, Math.hypot(p.x - x, p.y - y)); }
        return { x, gap, color: names[getComputedStyle(c).fill] };
      }).sort((a, b) => a.x - b.x);
    });
    ok(`${label}: 오른 날은 빨강, 내린 날은 파랑`, seen.map((d) => d.color).join() === "up,down,up", JSON.stringify(seen));
    ok(`${label}: 점이 선 위에 있다`, seen.every((d) => d.gap < 1), JSON.stringify(seen));
    for (const [i, date, close, pct] of [[0, "2026-12-04", "$108.00", "+8.0%"], [1, "2026-12-11", "$104.06", "-5.4%"], [2, "2026-12-18", "$111.51", "+6.2%"]]) {
      await dots.nth(i).hover();
      const tip = section.locator(".recharts-tooltip-wrapper");
      await tip.getByText(date).waitFor({ timeout: 5_000 });
      const text = await tip.innerText();
      ok(`${label}: ${date} 점에 올리면 종가와 등락률이 나온다`, text.includes(close) && text.includes(pct), text);
    }
    await title.hover();
  };
  /** 문서가 옆으로 넘치지 않고, 구역 안의 어느 것도 화면 밖으로 나가거나 글이 잘리지 않는다 */
  const fits = async (label) => {
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    ok(`${label}: 문서가 가로로 넘치지 않는다`, wide[0] <= wide[1], wide.join(" > "));
    const out = await section.evaluate((el) => [el, ...el.querySelectorAll("*")]
      .filter((n) => { const b = n.getBoundingClientRect(); return b.right > window.innerWidth + 1 || b.left < -1 || (n.clientWidth > 0 && n.scrollWidth > n.clientWidth + 1); })
      .map((n) => `${n.tagName} ${n.textContent.slice(0, 30)}`));
    ok(`${label}: 구역의 글이 화면 안에 다 있다`, out.length === 0, out.join(" / "));
    // 그림(svg)은 밖으로 나간 글자를 넘침 없이 잘라 버리므로 따로 잰다
    const cut = await section.evaluate((el) => [...el.querySelectorAll(".recharts-wrapper > svg")].flatMap((svg) => {
      const box = svg.getBoundingClientRect();
      return [...svg.querySelectorAll("text")].filter((t) => { const b = t.getBoundingClientRect(); return b.left < box.left - 1 || b.right > box.right + 1; }).map((t) => t.textContent);
    }));
    ok(`${label}: 축 글자가 잘리지 않는다`, cut.length === 0, cut.join(" / "));
  };

  await enter();
  // 전체 캡처는 열린 상세를 닫을 때가 있어, 화면을 높여 놓고 보이는 부분만 찍는다
  for (const [width, height, theme] of [[1280, 1700, "light"], [390, 1900, "light"], [390, 1900, "dark"]]) {
    const at = theme === "dark" ? `${width}-dark` : `${width}`;
    await page.setViewportSize({ width, height });
    await page.evaluate((v) => localStorage.setItem("theme", v), theme);
    await open();
    await section.getByRole("link", { name: LONG }).waitFor();
    ok(`${at}: 뉴스와 공시가 원문 링크다`, await section.getByRole("link", { name: LONG }).getAttribute("href") === "https://example.invalid/news/1"
      && await section.getByRole("link", { name: /지어낸 공시/ }).getAttribute("href") === "https://example.invalid/dart/1");
    ok(`${at}: 소식 없는 날은 없다고 적는다`, await section.getByText("모아 둔 소식이 없습니다.", { exact: true }).isVisible());
    ok(`${at}: 6건인 날은 5건과 「외 1건」`, await section.getByRole("link", { name: /^지어낸 기사 / }).count() === 5 && await section.getByText("외 1건", { exact: true }).isVisible());
    await chart(at);
    await fits(`${at} 목록`);
    await section.scrollIntoViewIfNeeded();
    await snap(`${at}-list`, false);
  }

  await page.evaluate(() => localStorage.setItem("theme", "light"));
  // 0건의 종가는 다섯 자리 달러다. 글자 수가 백만 원대 국내 종목(₩1,234,500)과 같아 축 글자가 가장 길다
  for (const [name, next, message, lines] of [
    ["empty", { json: { threshold_pct: 5, moves: [], closes: CLOSES.map((c) => ({ ...c, close: c.close * 110 })) } }, "최근 한 달 동안 하루 5% 이상 움직인 날이 없습니다.", 1],
    ["failed", { status: 502, json: { detail: "일봉을 받지 못했습니다" } }, "움직인 날을 불러오지 못했습니다.", 0],
  ]) {
    reply = next;
    await open();
    await section.getByText(message, { exact: true }).waitFor();
    ok(`${name}: 문구가 보인다`, true);
    if (lines) await line.waitFor();
    ok(`${name}: 선 ${lines}개, 점 없음`, await line.count() === lines && await dots.count() === 0, `${await line.count()} · ${await dots.count()}`);
    await fits(name);
    await section.scrollIntoViewIfNeeded();
    await snap(`390-${name}`, false);
  }
});
