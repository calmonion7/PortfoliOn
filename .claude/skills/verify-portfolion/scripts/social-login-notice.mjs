// 소셜 로그인이 실패하고 돌아오면 로그인 화면이 알려 주는지, 되감기 뒤에도 안내가 남는지 본다. launch-local.sh 로 띄운 것에서만 쓴다.
// 구글 시작 주소만 브라우저에서 가로채므로 바깥에 나가지 않는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/social-login-notice.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

const NOTICE = "로그인하지 못했어요. 다시 시도해 주세요. 계속 안 되면 이메일이 확인된 계정인지 봐 주세요.";

await drive("social-login-notice", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter, tab } = t;
  const noticeIn = (p) => p.getByRole("alert").filter({ hasText: NOTICE });
  const notice = noticeIn(page);
  const google = page.getByRole("button", { name: "Google로 계속" });
  /** 돌아온 문서는 곧 되감기거나 바뀐다. error 없는 주소로 연 문서가 다 뜰 때까지 기다린다 */
  const settled = (p = page, landing = "/reports") => p.waitForFunction((path) => {
    const url = performance.getEntriesByType("navigation")[0].name;
    return location.pathname === path && !url.includes("error=") && document.readyState === "complete";
  }, landing);
  /** 구글 화면 대신 누를 링크 하나를 준다. 누르면 히스토리가 한 칸 쌓여 실제처럼 두 칸을 되감는다 */
  const comeBack = async (error) => {
    await page.unroute("**/api/auth/oauth/google");
    await page.route("**/api/auth/oauth/google", (r) => r.fulfill({ contentType: "text/html", body: `<a href="/?error=${error}">back</a>` }));
    await google.click();
    await page.getByRole("link", { name: "back" }).click();
    await settled();
    await google.waitFor();
  };

  for (const [width, height] of [[1280, 820], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await page.goto(`${BASE}/`);
    await comeBack("oauth_failed");
    ok(`${width}: 돌아온 주소에 error 가 없다`, !page.url().includes("error="), page.url());
    ok(`${width}: 실패하고 돌아오면 안내가 보인다`, await notice.isVisible());
    ok(`${width}: 이메일과 비밀번호 칸이 그대로 있다`, await page.locator('input[type="email"]').isVisible() && await page.locator('input[type="password"]').isVisible());
    await snap(`${width}-notice`);
    await comeBack("oauth_denied");
    ok(`${width}: 스스로 취소하면 안내가 없다`, (await notice.count()) === 0);
  }

  await page.setViewportSize({ width: 1280, height: 820 });
  // 다른 탭에서 실패해 안내가 남아 있는 채로 이 탭에서 로그인한다
  const other = await page.context().newPage();
  await other.goto(`${BASE}/?error=oauth_failed`);
  await settled(other, "/");
  await noticeIn(other).waitFor();
  await enter();
  await tab("관심").waitFor();
  await page.goto(`${BASE}/?error=oauth_failed`);
  await settled();
  await tab("관심").waitFor();
  ok("로그인한 채로는 앱이 그대로이고 안내가 없다", (await notice.count()) === 0 && (await page.locator('input[type="password"]').count()) === 0);

  await other.reload();
  await other.getByTitle("로그아웃").first().click();
  await other.locator('input[type="password"]').waitFor();
  ok("실패한 탭이 로그인된 뒤 로그아웃하면 지난 안내가 없다", (await noticeIn(other).count()) === 0);
});
