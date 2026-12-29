// 이미 떠 있는 dev 에서 핵심 흐름을 써 본다: 막힌 API → 소셜 로그인 안내 → 로그인 → 관심 종목 → 보유로 이동 → 수량 고치기 → 삭제 → 로그아웃.
// Catalyst 자동 진행이 dev 배포 뒤 합격을 정하는 명령이다. 앱이 꺼졌거나 흐름이 깨지면 1 로 끝난다.
// 사용:  PORTFOLION_TEST_PASSWORD=<시험 계정의 비밀번호> node .claude/skills/verify-portfolion/scripts/dev-check.mjs [--base http://127.0.0.1:8084] [--out <캡처 폴더>]
// 지어낸 종목 하나만 옮겼다가 돌려놓는다. 종목 추가·리포트 만들기·리포트 상세는 바깥 시세나 AI 를 부를 수 있어 하지 않는다.
import { drive, TICKER } from "./lib.mjs";

await drive("dev-check", "http://127.0.0.1:8084", async (t) => {
  const { BASE, password, page, ok, snap, call, mine, login, enter, tab, card, promote, edit } = t;
  const health = await fetch(`${BASE}/health`, { signal: AbortSignal.timeout(10_000) });
  ok("앱이 답한다", health.ok && (await health.json()).service === "portfolion", `HTTP ${health.status}`);
  ok("로그인하지 않으면 막는다", (await fetch(`${BASE}/api/portfolio`)).status === 401);

  // 이 확인을 돌리는 곳(dev, launch-local.sh)에는 소셜 로그인 키가 없어 누르면 바깥에 나가지 않고 돌아온다
  for (const provider of ["Google", "GitHub"]) {
    await page.goto(`${BASE}/`);
    await page.getByRole("button", { name: `${provider}로 계속` }).click();
    await page.getByText("이 로그인은 지금 안 돼요. 다른 방법을 써 주세요.").waitFor();
    ok(`${provider} 로그인을 못 쓰면 안내와 이메일 칸이 보인다`, await page.locator('input[type="email"]').isVisible());
    await snap(`0-${provider.toLowerCase()}-unavailable`);
  }

  await login(`${password}x`);
  await page.getByText("이메일이나 비밀번호가 맞지 않아요.").waitFor();
  ok("틀린 비밀번호로는 들어가지 못한다", await page.locator('input[type="password"]').isVisible());
  await enter();
  await tab("관심").click();
  await card.waitFor();
  ok("비밀번호로 들어가면 관심 종목이 보인다", await card.getByText(TICKER, { exact: true }).isVisible());
  await snap("1-watchlist");

  await promote(10, 100);
  const held = (await mine()).stocks.find((s) => s.ticker === TICKER);
  ok("보유로 옮긴 것이 저장된다", Number(held?.quantity) === 10 && Number(held?.avg_cost) === 100, JSON.stringify(held));
  await page.reload();
  await card.waitFor();
  await edit(10, 12.5);
  await page.reload();
  await card.waitFor();
  ok("고친 수량이 새로고침 뒤에도 남는다", Number((await mine()).stocks.find((s) => s.ticker === TICKER)?.quantity) === 12.5);
  await snap("2-holding");

  await card.getByTitle("삭제").click();
  await card.waitFor({ state: "detached" });
  await tab("관심").click();
  await card.waitFor();
  const after = await mine();
  ok("보유에서 지우면 관심으로 돌아간다", !after.stocks.some((s) => s.ticker === TICKER) && after.watchlist.some((s) => s.ticker === TICKER));

  await page.getByTitle("로그아웃").first().click();
  await page.locator('input[type="password"]').waitFor();
  ok("로그아웃하면 다시 막힌다", (await call("GET", "/api/portfolio")).status() === 401);
});
