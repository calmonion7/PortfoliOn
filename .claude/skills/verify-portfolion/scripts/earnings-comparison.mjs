// 리포트 상세 「지표 → 재무·수주」의 실적 예상 비교 표에 넣어 둔 예상·실제·차이가 보이고, 좁은 화면에서도 잘리지 않는지 본다. launch-local.sh 로 띄운 것에서만 쓴다(리포트 상세는 바깥을 부를 수 있다).
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/earnings-comparison.mjs --out <캡처 폴더>
import { drive, TICKER } from "./lib.mjs";

/** seed-test-account.py 의 earnings_history 와 같다. 최신 분기가 먼저다 */
const ROWS = [
  ["25.09 EPS", "1.50", "1.65", "+0.15 (+10%)"],
  ["25.06 EPS", "—", "1.40", "—"], // 예상치를 구하지 못한 분기
  ["25.03 EPS", "1.30", "1.17", "-0.13 (-10%)"],
  ["24.12 EPS", "-0.20", "0.05", "+0.25"], // 적자 예상에는 퍼센트가 없다
];

await drive("earnings-comparison", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter, tab } = t;
  await enter();
  for (const [width, height] of [[1440, 900], [390, 844], [278, 653]]) {
    await page.setViewportSize({ width, height });
    await page.goto(`${BASE}/reports`);
    await tab("관심").click();
    // 640px 이하에서는 카드 대신 목록이 보인다
    await page.locator(".stock-card, .report-item").filter({ hasText: TICKER }).filter({ visible: true }).click();
    await page.getByRole("button", { name: "📈 지표" }).click();
    await page.getByRole("button", { name: "재무·수주", exact: true }).click();
    const table = page.getByRole("table").filter({ hasText: "분기·항목" });
    await table.waitFor();
    await table.evaluate((el) => Promise.all(el.closest(".anim-fade-up").getAnimations().map((a) => a.finished))); // 나타나는 도중에 찍으면 흐리다
    ok(`${width}: 표 제목이 보인다`, await page.getByText("실적 예상 비교", { exact: true }).isVisible());
    const rows = await table.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.children].map((td) => td.textContent)));
    ok(`${width}: 분기마다 예상·실제·차이가 보이고 없는 예상은 「—」다`, JSON.stringify(rows) === JSON.stringify(ROWS), JSON.stringify(rows));
    // 상세의 바깥 상자가 넘친 것을 잘라 숨긴다(overflow-x: hidden). 페이지 폭만 보면 잘린 표를 놓친다
    const box = await table.evaluate((el) => {
      const [a, b] = [el.getBoundingClientRect(), el.parentElement.getBoundingClientRect()];
      return { page: document.documentElement.scrollWidth, view: window.innerWidth, table: [a.left, a.right], card: [b.left, b.right] };
    });
    ok(`${width}: 표가 카드와 화면을 넘지 않는다`, box.page <= box.view && box.table[0] >= box.card[0] && box.table[1] <= box.card[1] && box.card[0] >= 0 && box.card[1] <= box.view, JSON.stringify(box));
    await table.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await snap(`${width}`, false); // 전체 캡처는 열린 상세를 닫을 때가 있다
  }
});
