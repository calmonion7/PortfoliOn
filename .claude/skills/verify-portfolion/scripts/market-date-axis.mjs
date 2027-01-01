// 「시장지표」 S&P 500 차트의 X축 날짜가 360·390·1280 폭에서 겹치거나 잘리지 않고 처음과 끝 날짜를 보이는지 본다. launch-local.sh 로 띄운 것에서만 쓴다.
// 전용 DB 에는 시장 자료가 없고 서버는 바깥에 물으므로, /api/market/ 는 브라우저에서 모두 지어낸 응답으로 막는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/market-date-axis.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

// 평일만 260일. 차트는 뒤의 252일을 그린다
const HISTORY = [];
for (const d = new Date("2026-01-01T00:00:00Z"); HISTORY.length < 260; d.setUTCDate(d.getUTCDate() + 1)) {
  if (d.getUTCDay() % 6) HISTORY.push({ date: d.toISOString().slice(0, 10), value: 5000 + HISTORY.length * 3 });
}
const INDICES = { indices: { gspc: { current: 5777, change_pct: 0.4, history: HISTORY } } };
const ENDS = [HISTORY.at(-252), HISTORY.at(-1)].map((p) => p.date.slice(5));

await drive("market-date-axis", "http://127.0.0.1:4370", async ({ BASE, page, ok, snap, enter }) => {
  await page.route(/\/api\/market\//, (r) => r.fulfill(new URL(r.request().url()).pathname === "/api/market/indices"
    ? { json: INDICES } : { status: 500, json: { detail: "지어낸 실패" } }));
  await page.emulateMedia({ reducedMotion: "reduce" }); // 카드는 화면에 들어올 때 나타난다. 캡처에 다 남게

  const chart = page.locator(".chartbox").filter({ hasText: "S&P 500 추이" });
  const check = async (label) => {
    await chart.locator(".recharts-wrapper text").first().waitFor();
    await page.evaluate(() => document.fonts.ready);
    // 날짜는 클래스가 아니라 기하로 고른다: 그림 안 글자 가운데 가장 아래 행
    const { row, left, right, bottom, wide } = await chart.evaluate((box) => {
      const svg = box.querySelector(".recharts-wrapper > .recharts-surface");
      const all = [...svg.querySelectorAll("text")].map((t) => ({ text: t.textContent, ...t.getBoundingClientRect().toJSON() })).filter((r) => r.width > 0);
      const low = Math.max(...all.map((r) => r.top));
      const { left, right, bottom } = svg.getBoundingClientRect();
      const doc = document.documentElement;
      return { row: all.filter((r) => low - r.top <= 2).sort((a, b) => a.left - b.left), left, right, bottom, wide: [doc.scrollWidth, doc.clientWidth] };
    });
    const texts = row.map((r) => r.text);
    const gaps = row.slice(1).map((r, i) => +(r.left - row[i].right).toFixed(1));
    ok(`${label}: 날짜가 2개 이상이다`, row.length >= 2, texts.join(" "));
    ok(`${label}: 이웃 날짜 사이가 2px 이상이다`, gaps.every((g) => g >= 2), `날짜 ${row.length}개, 가장 좁은 사이 ${Math.min(...gaps)}px`);
    ok(`${label}: 첫 날짜와 마지막 날짜가 자료의 처음·끝이다`, texts[0] === ENDS[0] && texts.at(-1) === ENDS[1], `${texts[0]}…${texts.at(-1)} ≠ ${ENDS.join("…")}`);
    ok(`${label}: 날짜가 그림 밖으로 잘리지 않는다`, row.every((r) => r.left >= left - 0.5 && r.right <= right + 0.5 && r.bottom <= bottom + 0.5), JSON.stringify(row));
    ok(`${label}: 문서가 가로로 넘치지 않는다`, wide[0] <= wide[1], wide.join(" > "));
    console.log(`  ${label}: 날짜 ${row.length}개, 가장 좁은 사이 ${Math.min(...gaps)}px`);
  };

  await enter();
  for (const width of [360, 390, 1280]) {
    await page.setViewportSize({ width, height: 1300 });
    await page.goto(`${BASE}/market/indicators`);
    await check(`${width}`);
    await snap(`${width}-indices`);
    if (width === 360) {
      const head = page.getByRole("button", { name: /주요 지수/ });
      await head.click();
      await chart.waitFor({ state: "detached" });
      await head.click();
      await check("360 다시 펼침");
      await snap("360-indices-reopened");
    }
  }
});
