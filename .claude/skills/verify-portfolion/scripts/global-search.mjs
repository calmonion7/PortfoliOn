// PC 상단 검색의 결과 목록이 메뉴 줄 위에 펼쳐지고, 거기서 연 관심종목 추가 창이 화면 전체를 덮는지 본다. 저장은 누르지 않는다.
// 검색 응답은 지어낸 종목으로 채워 바깥을 부르지 않는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/global-search.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

const FOUND = Array.from({ length: 6 }, (_, i) => ({
  ticker: `ZZFIND${i + 1}`, name: `지어낸 검색 종목 ${i + 1}`, market: "US", exchange: "", exchange_display: "NASDAQ", security_type: "EQUITY",
}));

await drive("global-search", "http://127.0.0.1:4370", async (t) => {
  const { page, ok, snap, enter, tab } = t;
  await page.route("**/api/stocks/search?*", (r) => r.fulfill({ json: FOUND }));
  await enter();
  await tab("관심").waitFor();
  const header = page.locator("header.masthead"), menu = page.locator(".masthead-sticky");
  await header.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished))); // 나타나는 도중이 아니라 다 나타난 뒤를 본다

  await header.getByPlaceholder("종목 검색…").fill("ZZ");
  const first = header.getByText(FOUND[0].name, { exact: true });
  await first.waitFor();
  // 항목 가운데를 누르면 그 항목이 받는지. 목록 상자 밖으로 밀려 스크롤해야 보이는 항목은 뺀다
  const items = await first.evaluate((name) => {
    const list = name.parentElement.parentElement.parentElement, box = list.getBoundingClientRect();
    const bar = document.querySelector(".masthead-sticky").getBoundingClientRect();
    return [...list.children].map((item) => {
      const r = item.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
      return { text: item.innerText.split("\n")[1], seen: y < box.bottom, onMenu: y > bar.top && y < bar.bottom, hit: item.contains(document.elementFromPoint(x, y)) };
    }).filter((i) => i.seen);
  });
  ok("메뉴 줄과 겹치는 항목이 있다", items.some((i) => i.onMenu), JSON.stringify(items));
  ok(`보이는 항목 ${items.length}개가 모두 맨 위에 있다`, items.length > 0 && items.every((i) => i.hit), items.filter((i) => !i.hit).map((i) => i.text).join(", "));
  await snap("1-search-list", false);

  const at = await first.boundingBox();
  await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
  const overlay = page.locator(".modal-overlay");
  await overlay.getByRole("heading", { name: "관심종목 추가" }).waitFor();
  const bar = await menu.boundingBox();
  const cover = await overlay.evaluate((el, [x, y]) => {
    const r = el.getBoundingClientRect();
    return { rect: [r.x, r.y, r.width, r.height], view: [0, 0, innerWidth, innerHeight], onMenu: el.contains(document.elementFromPoint(x, y)) };
  }, [bar.x + bar.width / 2, bar.y + bar.height / 2]);
  ok("추가 창이 화면 전체를 덮는다", cover.rect.join() === cover.view.join(), JSON.stringify(cover));
  ok("추가 창이 메뉴 줄 위에 있다", cover.onMenu);
  await snap("2-add-modal", false);

  await overlay.getByRole("button", { name: "취소" }).click();
  await overlay.waitFor({ state: "detached" });
  ok("취소하면 창이 사라진다", (await overlay.count()) === 0);
});
