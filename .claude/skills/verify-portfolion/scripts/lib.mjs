// 구동 스크립트가 함께 쓰는 것: 인자, 비밀번호, 단언, 캡처, 로그인, 종목 옮기기, 끝내기.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

/** seed-test-account.py 와 같다 */
export const EMAIL = "catalyst-check@example.invalid", TICKER = "ZZCHECK";
const arg = (name, fallback) => { const i = process.argv.indexOf(name); return i < 0 ? fallback : process.argv[i + 1]; };
/** 한 번의 구동. 단언이 하나도 없거나 하나라도 실패하면 1 로 끝난다. 끝나면 종목을 처음 자리(관심)로 돌려놓는다 */
export async function drive(name, fallbackBase, work) {
  const BASE = arg("--base", process.env.BASE || fallbackBase), OUT = arg("--out", "");
  // 자동 진행은 파일로 준다. 환경 변수는 같은 계정으로 함께 도는 다른 프로젝트의 AI 가 볼 수 있다
  const file = process.env.PORTFOLION_TEST_PASSWORD_FILE, password = process.env.PORTFOLION_TEST_PASSWORD || (file && fs.readFileSync(file, "utf8").trim());
  if (!password) { console.error("PORTFOLION_TEST_PASSWORD 가 필요하다"); process.exit(1); }
  let failed = 0, passed = 0;
  const ok = (what, cond, detail = "") => { cond ? passed++ : failed++; console.log(`${cond ? "✓" : "✗"} ${what}${!cond && detail ? ` — ${detail}` : ""}`); };
  const browser = await chromium.launch();
  let back = async () => {};
  try {
    // 서비스워커가 /api 를 가로채면 막은 주소가 새어 나간다
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 820 }, locale: "ko-KR", serviceWorkers: "block" });
    // 시세를 물으면 서버가 바깥(야후)을 부른다. 지어낸 종목이라 답도 없다
    await ctx.route("**/api/portfolio/prices", (r) => r.fulfill({ json: {} }));
    const page = await ctx.newPage();
    page.setDefaultTimeout(30_000);
    page.on("dialog", (d) => d.accept());
    const snap = async (n, fullPage = true) => { if (OUT) { fs.mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: path.join(OUT, `${n}.png`), fullPage }); } };
    const call = async (method, url) => {
      const token = await page.evaluate(() => localStorage.getItem("access_token")).catch(() => null);
      return ctx.request.fetch(`${BASE}${url}`, { method, headers: token ? { Authorization: `Bearer ${token}` } : {} });
    };
    const mine = async () => (await call("GET", "/api/portfolio")).json();
    back = async () => { if ((await mine()).stocks?.some((s) => s.ticker === TICKER)) await call("DELETE", `/api/portfolio/${TICKER}`); };
    const login = async (pw) => {
      await page.goto(`${BASE}/`);
      await page.locator('input[type="email"]').fill(EMAIL);
      await page.locator('input[type="password"]').fill(pw);
      await page.getByRole("button", { name: "로그인", exact: true }).click();
    };
    const enter = async () => {
      await login(password);
      await page.getByRole("button", { name: /^관심\d+$/ }).waitFor();
      await back(); // 앞의 구동이 끊겨 보유에 남았을 수 있다
      await page.goto(`${BASE}/reports`);
    };
    const tab = (label) => page.getByRole("button", { name: new RegExp(`^${label}\\d+$`) });
    const card = page.locator(".stock-card").filter({ hasText: TICKER });
    /** 관심에 있는 종목을 보유로 옮긴다 */
    const promote = async (quantity, cost) => {
      await tab("관심").click();
      await card.getByTitle("보유로 이동").click();
      const modal = page.locator(".modal");
      await modal.locator("input").nth(0).fill(String(quantity));
      await modal.locator("input").nth(1).fill(String(cost));
      await modal.getByRole("button", { name: "보유종목으로 전환" }).click();
      await modal.waitFor({ state: "hidden" });
      await card.getByTitle("보유로 이동").waitFor({ state: "detached" });
      await card.waitFor();
    };
    /** 보유 수량을 고친다. 수정 창은 목록과 따로 받는 보유 자료로 채워지고, 그 자료가 오기 전에 열면 빈 채로 남는다. 채워지기를 잠깐 기다리고, 그래도 비었으면 닫고 다시 연다 */
    const edit = async (from, to) => {
      const field = page.locator(".modal .form-field").filter({ hasText: "보유 수량" }).locator("input");
      let was = "";
      for (let i = 0; i < 15 && !was; i++) {
        if (i) await page.locator(".modal").getByRole("button", { name: "취소" }).click();
        await card.getByTitle("수정").click();
        for (let j = 0; j < 20 && !was; j++) { was = await field.inputValue(); if (!was) await page.waitForTimeout(100); }
      }
      ok("수정 창에 지금 수량이 있다", Number(was) === from, was || "비어 있음");
      await field.fill(String(to));
      await page.locator(".modal").getByRole("button", { name: "저장" }).click();
      await page.locator(".modal").waitFor({ state: "hidden" });
    };
    await work({ BASE, page, ok, snap, call, mine, login, enter, tab, card, promote, edit, password });
  } catch (e) {
    ok("끝까지 써 본다", false, e.message.split("\n")[0]);
  } finally {
    await back().catch(() => {});
    await browser.close();
  }
  console.log(`${name}: 통과 ${passed} · 실패 ${failed} (${BASE})`);
  process.exit(failed === 0 && passed > 0 ? 0 : 1);
}
