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
  // 폭이 768px 을 넘나들어도 보던 상세가 남는다. 상단 바(header.appbar)가 보이고 사라지는 것으로 틀이 바뀐 것을 안다
  for (const [width, state] of [[768, "visible"], [1280, "hidden"]]) {
    await page.setViewportSize({ width, height: 820 });
    await page.locator("header.appbar").waitFor({ state });
    ok(`폭 ${width}: 보던 상세가 남는다`, await head.isVisible() && await head.getByText("$100.00").isVisible());
  }
  await snap("1-detail");
  await page.getByRole("button", { name: "← 목록으로" }).first().click();

  await promote(10, 100);
  await edit(10, 12.5);
  await page.goto(`${BASE}/portfolio`);
  const kpi = (label) => page.locator(".kpi").filter({ hasText: label }).locator(".val").first();
  await page.waitForFunction(() => [...document.querySelectorAll(".kpi")].some((k) => k.textContent.includes("보유 종목") && k.querySelector(".val")?.textContent === "1"));
  // 시세가 없으면 원가로 보인다: 12.5주 × $100 × 기준환율
  await kpi("투자 원가").filter({ hasText: /^₩[1-9]/ }).waitFor(); // 「보유 종목」이 뜬 직후에는 카운트업이 시작되기 전이라 ₩— 이다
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

  // 아주 큰 금액도 좁은 폰에서 한 줄에 들어간다. 종목은 drive 가 끝나며 관심으로 돌려놓는다
  await promote(123456789012, 99999999.99);
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto(`${BASE}/portfolio`);
  const hero = page.locator(".hero .val");
  await hero.filter({ hasText: /경$/ }).waitFor();
  await page.waitForTimeout(1000); // 카운트업 800ms
  const box = await hero.evaluate((el) => ({ page: document.documentElement.scrollWidth, scroll: el.scrollWidth, client: el.clientWidth, height: el.getBoundingClientRect().height, text: el.textContent }));
  ok("360px 에서 큰 금액이 화면을 옆으로 밀지 않는다", box.page <= 360 && box.scroll <= box.client, JSON.stringify(box));
  ok("360px 에서 큰 금액이 한 줄이다", box.height < 60, JSON.stringify(box));
  await snap("3-big-amount");

  // 여는 도중에 좁혀도 좁은 틀이 나온다. 좁은 폭에서는 card(.stock-card) 대신 .report-item 이 보인다
  await page.setViewportSize({ width: 1280, height: 820 });
  await page.goto(`${BASE}/reports`, { waitUntil: "commit" });
  await page.setViewportSize({ width: 360, height: 740 });
  const item = page.locator(".report-item").filter({ hasText: TICKER });
  for (const [what, el] of [["상단 제목이", page.locator("header.appbar")], ["알약 메뉴가", page.locator(".seg")], ["종목이", item]]) {
    ok(`여는 중에 360px 로 좁혀도 ${what} 보인다`, await el.waitFor().then(() => true, () => false));
  }
  await snap("4-narrowed-while-opening");
});
