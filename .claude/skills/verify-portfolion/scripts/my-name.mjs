// 수정 창에서 고친 회사명이 내 목록과 상세에 보이고 추천·비교에는 공용 이름이 보이는지, 보유로 옮기거나 수량만 고쳐도 남고, 원래 이름으로 고치면 돌아오는지 본다. launch-local.sh 로 띄운 것에서만 쓴다(리포트 상세는 바깥을 부를 수 있다).
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/my-name.mjs --out <캡처 폴더>
import { drive, TICKER } from "./lib.mjs";

const SHARED = "검증용 가짜 종목", MINE = "내가 정한 이름";

await drive("my-name", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter, tab, card, promote, edit } = t;
  const modal = page.locator(".modal");
  /** 수정 창은 목록과 따로 받는 자료로 채워진다. 비었으면 닫고 다시 연다(lib.mjs 의 edit 와 같은 까닭) */
  const rename = async (from, to) => {
    const field = modal.locator(".form-field").filter({ hasText: "회사명" }).locator("input");
    let was = "";
    for (let i = 0; i < 15 && !was; i++) {
      if (i) await modal.getByRole("button", { name: "취소" }).click();
      await card.getByTitle("수정").click();
      for (let j = 0; j < 20 && !was; j++) { was = await field.inputValue(); if (!was) await page.waitForTimeout(100); }
    }
    ok(`수정 창에 지금 이름이 있다: ${from}`, was === from, was || "비어 있음");
    await field.fill(to);
    await modal.getByRole("button", { name: "저장" }).click();
    await modal.waitFor({ state: "hidden" });
  };
  /** 새로 연 목록의 카드와 상세 제목을 본다. 전체 캡처는 화면을 첫 탭으로 되돌릴 수 있어 떠나기 직전에만 찍는다 */
  const shows = async (label, name, shot) => {
    await page.goto(`${BASE}/reports`);
    await tab(label).click();
    await card.waitFor();
    ok(`${label} 카드에 보인다: ${name}`, await card.getByText(name, { exact: true }).isVisible(), await card.innerText());
    await card.click();
    const title = page.locator(".detail-header-title");
    await page.locator(".detail-header").getByText("$100.00").waitFor(); // 자료가 오기 전에는 제목에 티커가 보인다
    ok(`${label} 상세 제목에 보인다: ${name}`, await title.getByText(name, { exact: true }).isVisible(), await title.innerText());
    await snap(shot);
    await page.goto(`${BASE}/reports`);
    await tab(label).click();
    await card.waitFor();
  };

  /** 추천·비교는 모두가 같은 이름을 본다. 이름을 고친 뒤에도 공용 이름이어야 한다 */
  const sharedScreens = async (shot) => {
    await page.goto(`${BASE}/recommend`);
    await page.getByText(TICKER, { exact: true }).waitFor();
    ok("추천에는 공용 이름이 보인다", await page.getByText(SHARED, { exact: true }).isVisible() && !(await page.getByText(MINE).count()));
    await page.goto(`${BASE}/compare`);
    await page.locator("label").filter({ hasText: TICKER }).getByRole("checkbox").check();
    const chip = page.getByRole("button", { name: /선택 해제$/ });
    ok("비교 후보와 선택 칩에는 공용 이름이 보인다", (await chip.innerText()).includes(SHARED) && await page.locator("label").getByText(SHARED, { exact: true }).isVisible() && !(await page.getByText(MINE).count()), await chip.innerText());
    await snap(shot, false); // 전체 캡처는 화면을 다시 그려 고른 종목이 사라진다
    await page.goto(`${BASE}/reports`);
  };

  /** 리포트 없는 종목의 목록. 시험 종목에는 리포트가 있으므로 서버의 진짜 응답에서 날짜와 요약만 비운다(name 은 서버가 준 그대로).
   *  카드는 누르지 않는다. 누르면 리포트 생성이 시작돼 바깥을 부른다 */
  const noReport = async () => {
    await page.route("**/api/report/list", async (route) => {
      const res = await route.fetch();
      const json = await res.json();
      Object.assign(json.stocks[TICKER], { dates: [], summary: null });
      await route.fulfill({ response: res, json });
    });
    const size = page.viewportSize();
    for (const [width, item, shot] of [[size.width, card, "1-no-report-pc"], [390, page.locator(".report-item").filter({ hasText: TICKER }), "1-no-report-phone"]]) {
      await page.setViewportSize({ width, height: size.height });
      await page.goto(`${BASE}/reports`);
      await tab("관심").click();
      await item.getByText("클릭하여 생성").waitFor();
      ok(`폭 ${width}: 리포트가 없어도 이름이 보인다: ${MINE}`, await item.getByText(MINE, { exact: true }).isVisible(), await item.innerText());
      await page.waitForTimeout(1000); // 카드는 흐리게 나타난다. 다 보인 뒤에 찍는다
      await snap(shot, false);
    }
    await page.unroute("**/api/report/list");
    await page.setViewportSize(size);
    await page.goto(`${BASE}/reports`);
    await tab("관심").click();
    await card.waitFor();
  };

  await enter();
  await tab("관심").click();
  await rename(SHARED, MINE);
  await shows("관심", MINE, "1-watchlist-detail");
  await sharedScreens("1-watchlist-compare");
  await noReport();
  await promote(10, 100);
  await shows("보유", MINE, "2-holding-detail");
  await sharedScreens("2-holding-compare");
  await tab("보유").click();
  await card.waitFor();
  await edit(10, 12.5);
  await page.goto(`${BASE}/reports`);
  await tab("보유").click();
  await card.waitFor();
  ok(`수량만 고쳐도 카드에 남는다: ${MINE}`, await card.getByText(MINE, { exact: true }).isVisible(), await card.innerText());
  await rename(MINE, SHARED);
  await shows("보유", SHARED, "3-back-detail");
});
