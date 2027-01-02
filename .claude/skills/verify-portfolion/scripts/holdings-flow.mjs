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

  // 768px 까지는 폰 배치다. 상세에서는 옆 목록과 필터가 빠지고, 목록은 표 대신 한 줄씩 보인다
  const fits = async (label) => {
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
    ok(`${label}: 화면이 옆으로 밀리지 않는다`, wide[0] <= wide[1], wide.join(" > "));
  };
  const side = page.locator(".reports-sidebar"), filters = page.locator(".reports-filters");
  for (const [width, phone] of [[641, true], [768, true], [769, false], [1280, false]]) {
    await page.setViewportSize({ width, height: 820 });
    await page.locator("header.appbar").waitFor({ state: phone ? "visible" : "hidden" });
    const seen = [await side.isVisible(), await filters.isVisible(), await head.isVisible()];
    ok(`폭 ${width} 상세: 옆 목록과 필터가 ${phone ? "안 보이고" : "보이고"} 머리글은 보인다`, seen[0] === !phone && seen[1] === !phone && seen[2], seen.join(" "));
    if (phone) await fits(`폭 ${width} 상세`);
    if (width === 768) await snap("1-detail-768");
  }
  await page.getByRole("button", { name: "← 목록으로" }).first().click();
  ok("「← 목록으로」를 누르면 목록이 보인다", await card.waitFor().then(() => true, () => false));

  // 「심층」 표시는 발행물이 있어야 붙는다. 이 구간에서만 지어낸 발행물로 답한다
  const pubs = "**/api/analyst-reports";
  await page.route(pubs, (r) => r.fulfill({ json: { reports: [{ ticker: TICKER, date: "2026-01-02" }] } }));
  await page.goto(`${BASE}/reports`);
  await tab("관심").click();
  const item = page.locator(".report-item").filter({ hasText: TICKER });
  const apart = (a, b) => a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
  /** 한 줄 안의 글과 단추의 자리 */
  const measure = async () => {
    await item.getByText("심층", { exact: true }).waitFor();
    await item.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished))); // 나타나는 도중에는 자리가 다르다
    return item.evaluate((el, ticker) => {
      const box = (n) => { const { left, top, right, bottom, width, height } = n.getBoundingClientRect(); return { left, top, right, bottom, width, height }; };
      const text = (t) => box([...el.querySelectorAll("span, div")].find((n) => n.textContent === t));
      const { left, right } = box(el);
      return { left, right, textRight: box(el.firstElementChild).right, code: text(ticker), deep: text("심층"), name: box(el.firstElementChild.querySelector(":scope > div")), buttons: [...el.querySelectorAll("button")].map((n) => ({ name: n.title || n.textContent, ...box(n) })) };
    }, TICKER);
  };
  for (const width of [641, 768]) {
    await page.setViewportSize({ width, height: 820 });
    await page.locator("header.appbar").waitFor();
    const rowSeen = await item.waitFor({ timeout: 5000 }).then(() => true, () => false);
    ok(`폭 ${width} 목록: 종목이 표가 아니라 한 줄로 보인다`, rowSeen && !(await card.isVisible()));
    if (!rowSeen) continue;
    const row = await measure();
    ok(`폭 ${width} 목록: 고정·수정·보유로 이동·삭제가 44px 이상이다`, row.buttons.map((b) => b.name).join() === "고정,수정,보유로 이동,삭제" && row.buttons.every((b) => b.width >= 44 && b.height >= 44), JSON.stringify(row.buttons));
    ok(`폭 ${width} 목록: 단추가 종목 코드와 「심층」을 덮지 않고 줄 안에 있다`, row.buttons.every((b) => apart(b, row.code) && apart(b, row.deep) && b.right <= row.right), JSON.stringify(row));
    ok(`폭 ${width} 목록: 「심층」이 한 줄이다`, row.deep.height > 0 && row.deep.height < 20, JSON.stringify(row.deep));
    await fits(`폭 ${width} 목록`);
    if (width === 768) await snap("1-list-768");
  }
  // 769px 부터는 상세 옆의 좁은 목록에 같은 줄이 보인다. 단추가 하나 더 있는 관리자도 본다(시험 계정은 일반 사용자라 역할만 바꿔 답한다).
  // 긴 이름이 칸을 넘지 않는지도 보려고 이름만 길게 바꿔 답한다
  const me = "**/api/auth/me", names = "**/api/report/list";
  const rewrite = (change) => async (r) => { const res = await r.fetch(); await r.fulfill({ response: res, json: change(await res.json()) }); };
  await page.route(names, rewrite((body) => JSON.parse(JSON.stringify(body).replaceAll("검증용 가짜 종목", "검증용 가짜 종목 ".repeat(5).trim()))));
  for (const [who, buttons] of [["관리자", "생성,고정,수정,보유로 이동,삭제"], ["일반 사용자", "고정,수정,보유로 이동,삭제"]]) {
    if (who === "관리자") await page.route(me, rewrite((body) => ({ ...body, role: "admin" })));
    await page.setViewportSize({ width: 1280, height: 820 });
    await page.goto(`${BASE}/reports`);
    await tab("관심").click();
    await card.click(); // 「생성」은 누르지 않는다. 리포트를 새로 만든다
    await head.getByText("$100.00").waitFor();
    for (const width of [769, 1024, 1280]) {
      const label = `폭 ${width} 상세 옆 목록(${who})`;
      await page.setViewportSize({ width, height: 820 });
      await page.locator("header.appbar").waitFor({ state: "hidden" });
      const row = await measure();
      ok(`${label}: 단추가 ${buttons.split(",").length}개다`, row.buttons.map((b) => b.name).join() === buttons, JSON.stringify(row.buttons));
      ok(`${label}: 단추가 종목 코드, 「심층」, 종목 이름을 덮지 않고 줄 안에 있다`, row.buttons.every((b) => [row.code, row.deep, row.name].every((t) => apart(b, t)) && b.left >= row.left && b.right <= row.right), JSON.stringify(row));
      ok(`${label}: 글 칸이 줄 안에 있다`, row.textRight <= row.right && row.name.right <= row.right, JSON.stringify(row));
      await fits(label);
      if (who === "관리자" && width === 769) await snap("1-side-admin-769");
    }
    await page.unroute(me);
  }
  await page.unroute(names);
  await page.unroute(pubs);
  await page.goto(`${BASE}/reports`);

  // 목록을 받지 못해도 「다시 시도」로 되살린다. 앞 화면의 요청이 끼어들 수 있어 횟수로 세지 않고 켜고 끈다
  const list = "**/api/report/list", retry = page.getByRole("button", { name: "다시 시도" }); // 숨은 단추는 잡히지 않는다
  const main = page.locator(".reports-main"), pin = item.getByTitle("고정", { exact: true });
  const shown = (el) => el.waitFor().then(() => true, () => false);
  const clickAndAsk = (button) => Promise.all([page.waitForResponse(list), button.click()]);
  // 받지 못한 목록의 종목 수는 0이 아니라 「—」다(보유·관심 탭, 시장 단추 3개). 폰 배치의 상세가 아닌 목록 화면에서 센다
  const unknownCounts = async (label) => {
    const texts = await page.locator(".reports-filters button").allInnerTexts();
    const counted = texts.filter((s) => /^(보유|관심|전체|🇰🇷 국내|🇺🇸 해외)/.test(s));
    ok(`${label}: 보유·관심·시장 단추의 수가 「—」다`, counted.length === 5 && counted.every((s) => s.includes("—") && !/\d/.test(s)), texts.join(" | "));
  };
  let down = true;
  await page.route(list, (r) => down ? r.fulfill({ status: 500, json: {} }) : r.fallback());
  for (const width of [360, 641, 768]) {
    const label = `폭 ${width} 목록 조회 실패`;
    down = true;
    await page.setViewportSize({ width, height: 820 });
    await page.goto(`${BASE}/reports`);
    await page.getByTestId("report-list-error-side").waitFor({ state: "attached" });
    const seen = [await side.isVisible(), await main.isVisible(), await retry.count()];
    ok(`${label}: 옆 목록의 안내만 보이고 「다시 시도」가 하나다`, seen[0] && !seen[1] && seen[2] === 1, seen.join(" "));
    await fits(label);
    await unknownCounts(label);
    if (width !== 641) await snap(`1-list-failed-${width}`);
    if (seen[2] !== 1) continue;
    const { height } = await retry.boundingBox();
    ok(`${label}: 「다시 시도」의 높이가 44px 이상이다`, height >= 44, String(height));
    await clickAndAsk(retry);
    ok(`${label}: 또 실패하면 「다시 시도」가 다시 나온다`, await shown(retry));
    down = false;
    await retry.click();
    await tab("관심").click();
    ok(`${label}: 「다시 시도」를 누르면 종목이 한 줄로 보인다`, await shown(item) && await retry.count() === 0);
    if (width === 641) continue;
    // 「고정」은 저장한 뒤 목록을 다시 받는다
    down = true;
    await clickAndAsk(pin);
    ok(`폭 ${width} 목록 재조회 실패: 받은 종목과 「다시 시도」가 함께 보인다`, await shown(retry) && await item.isVisible() && await retry.count() === 1);
    await fits(`폭 ${width} 목록 재조회 실패`);
    down = false;
    await retry.click();
    await item.getByTitle("고정 해제").click();
    await pin.waitFor();
  }
  down = true;
  await page.setViewportSize({ width: 1280, height: 820 });
  await page.goto(`${BASE}/reports`);
  await page.getByTestId("report-list-error").waitFor();
  await unknownCounts("폭 1280 목록 조회 실패");
  ok("폭 1280 목록 조회 실패: 보이는 「다시 시도」가 하나다", await retry.count() === 1, String(await retry.count()));
  await page.unroute(list);
  await page.goto(`${BASE}/reports`);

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
  for (const [what, el] of [["상단 제목이", page.locator("header.appbar")], ["알약 메뉴가", page.locator(".seg")], ["종목이", item]]) {
    ok(`여는 중에 360px 로 좁혀도 ${what} 보인다`, await el.waitFor().then(() => true, () => false));
  }
  await snap("4-narrowed-while-opening");
});
