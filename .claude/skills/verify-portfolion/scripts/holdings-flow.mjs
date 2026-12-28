// 관심에서 보유로 옮기고 포트폴리오 화면까지 본다. launch-local.sh 로 띄운 것에서만 쓴다(리포트 상세와 대시보드는 바깥을 부를 수 있다).
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/holdings-flow.mjs --out <캡처 폴더>
import { drive, TICKER } from "./lib.mjs";

await drive("holdings-flow", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter, tab, card, promote, edit } = t;
  await enter();
  await tab("관심").click();
  await card.click();
  const head = page.locator(".detail-header");
  await head.getByText("검증용 가짜 종목").waitFor();
  ok("리포트 상세에 넣은 값이 보인다", await head.getByText("$100.00").isVisible() && await head.getByText("PER 15.0").isVisible(), await head.innerText());
  await snap("1-detail");
  await page.getByRole("button", { name: "← 목록으로" }).first().click();

  await promote(10, 100);
  await edit(10, 12.5);
  await page.goto(`${BASE}/portfolio`);
  const kpi = (label) => page.locator(".kpi").filter({ hasText: label }).locator(".val").first();
  await page.waitForFunction(() => [...document.querySelectorAll(".kpi")].some((k) => k.textContent.includes("보유 종목") && k.querySelector(".val")?.textContent === "1"));
  // 시세가 없으면 원가로 보인다: 12.5주 × $100 × 기준환율
  ok("포트폴리오에 보유 1개와 투자 원가가 보인다", /^₩[1-9]/.test(await kpi("투자 원가").innerText()), await kpi("투자 원가").innerText());
  await page.locator(".dashcard__ticker").filter({ hasText: TICKER }).waitFor({ timeout: 90_000 });
  ok("대시보드에 종목 카드가 있다", true);
  await snap("2-portfolio");

  await page.goto(`${BASE}/reports`);
  await card.getByTitle("삭제").click();
  await card.waitFor({ state: "detached" });
  await tab("관심").click();
  await card.waitFor();
  ok("보유에서 지우면 관심으로 돌아간다", await card.getByTitle("보유로 이동").isVisible());
});
