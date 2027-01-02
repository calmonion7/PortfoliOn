// 시장 「수급지표」·「시장지표」 카드의 제목과 오류 안내 글이 278·360·390·1280 폭에서 글자 중간에 끊기지 않고, 요약과 펼침 표시가 카드 안에 있는지 본다. launch-local.sh 로 띄운 것에서만 쓴다.
// 전용 DB 에는 시장 자료가 없고 서버는 바깥에 물으므로, /api/market/ 는 브라우저에서 모두 지어낸 응답으로 막는다.
// 사용:  BASE·PORTFOLION_TEST_PASSWORD 는 instance.env 의 값. node .claude/skills/verify-portfolion/scripts/market-card-title.mjs --out <캡처 폴더>
import { drive } from "./lib.mjs";

const MONTHS = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"];
// 요약이 가장 길어지게 세 자리 조로 둔다
const LENDING = {
  history: MONTHS.map((date, i) => ({ date, foreign_borrow: 118.4 + i, domestic_borrow: 101.2 + i, foreign_lend: 96.1 + i, domestic_lend: 120.3 + i })),
  latest: { date: "2026-12", foreign_borrow: 123.4, domestic_borrow: 106.2 },
};
const leverage = (signals) => ({
  history: MONTHS.map((m, i) => ({ date: `${m}-15`, total_credit: 21.5 + i, liquidation_ratio: 1.1 + i / 10 })),
  latest: { date: "2026-12-15", total_credit: 26.5, liquidation_ratio: 1.6 },
  signals: { credit_ratio_p90: 0.95, ...signals },
});
const CALM = leverage({ credit_ratio_alert: false, margin_call_signal: "NORMAL", credit_momentum: "STABLE" });
const HOT = leverage({ credit_ratio_alert: true, margin_call_signal: "ALERT", credit_momentum: "ACCELERATING" });
const BADGES = ["빚투 과열", "반대매매 급증", "신용잔고 가속"];
// 억원. 제목이 가장 긴 카드이고 요약 옆에 증감도 붙는다
const TOP2 = {
  quarters: ["2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2"].map((q, i) => ({ q, top2: 150000 + i * 20000, rest: 320000 + i * 5000, estimated: false })),
};

await drive("market-card-title", "http://127.0.0.1:4370", async (t) => {
  const { BASE, page, ok, snap, enter } = t;
  let replies = {};
  await page.route(/\/api\/market\//, (r) => {
    const json = replies[new URL(r.request().url()).pathname.split("/").pop()];
    return r.fulfill(json ? { json } : { status: 500, json: { detail: "지어낸 실패" } });
  });
  await page.emulateMedia({ reducedMotion: "reduce" }); // 카드는 화면에 들어올 때 나타난다. 캡처에 다 남게

  /** 요소 안에서 두 줄에 걸친 낱말 */
  const splitWords = (el) => {
    const split = [], walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      for (const m of n.data.matchAll(/\S+/g)) {
        const range = document.createRange();
        range.setStart(n, m.index);
        range.setEnd(n, m.index + m[0].length);
        if (new Set([...range.getClientRects()].map((b) => Math.round(b.top))).size !== 1) split.push(m[0]);
      }
    }
    return split;
  };
  // 브라우저 안에서 함께 쓰게 페이지를 열 때마다 심는다
  await page.addInitScript(`window.splitWords = ${splitWords}`);
  /** 보이는 카드 머리마다: 제목, 두 줄에 걸친 낱말, 카드 밖으로 나간 오른쪽 글자 */
  const heads = () => page.evaluate(() => [...document.querySelectorAll(".mkt-title")].filter((el) => el.getClientRects().length).map((el) => {
    const split = window.splitWords(el);
    const head = el.parentElement, card = head.parentElement.getBoundingClientRect();
    const out = [...head.querySelectorAll("span")].filter((n) => !el.contains(n)).filter((n) => {
      const b = n.getBoundingClientRect();
      return !b.width || b.left < card.left - 1 || b.right > card.right + 1 || b.top < card.top - 1 || b.bottom > card.bottom + 1;
    });
    return { title: el.textContent, split, out: out.map((n) => n.textContent) };
  }));
  const check = async (label, mustHave) => {
    const seen = await heads();
    const missing = mustHave.filter((v) => !seen.some((h) => h.title.includes(v)));
    ok(`${label}: 카드 제목 ${seen.length}개를 찾았다`, seen.length > 0 && missing.length === 0, `없음: ${missing.join(", ")}`);
    const split = seen.filter((h) => h.split.length), out = seen.filter((h) => h.out.length);
    ok(`${label}: 제목의 낱말이 줄 사이에서 쪼개지지 않는다`, split.length === 0, split.map((h) => `${h.title} → ${h.split.join(", ")}`).join(" / "));
    ok(`${label}: 요약과 펼침 표시가 카드 안에 있다`, out.length === 0, out.map((h) => `${h.title} → ${h.out.join(", ")}`).join(" / "));
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    ok(`${label}: 문서가 가로로 넘치지 않는다`, wide[0] <= wide[1], wide.join(" > "));
  };
  const open = async (path) => {
    await page.goto(`${BASE}${path}`);
    // 불러오는 중인 카드는 제목 옆이 「…」이다
    await page.waitForFunction(() => {
      const all = [...document.querySelectorAll(".mkt-title")];
      return all.length > 0 && all.every((el) => el.nextElementSibling?.textContent !== "…");
    });
    await page.evaluate(() => document.fonts.ready);
  };
  const lending = page.getByRole("button", { name: /대차잔고 추이/ });
  /** 대차잔고 머리의 제목·요약·펼침 표시 상자와 머리 안쪽의 오른쪽 끝 */
  const boxes = () => lending.evaluate((el) => {
    const box = (n) => { const { top, bottom, right } = n.getBoundingClientRect(); return { top, bottom, right }; };
    const spans = [...el.querySelectorAll("span")];
    return {
      title: box(el.querySelector(".mkt-title")),
      summary: box(spans.find((n) => n.textContent.startsWith("외국인 차입"))),
      mark: box(spans.at(-1)),
      edge: el.getBoundingClientRect().right - parseFloat(getComputedStyle(el).paddingRight),
    };
  });

  await enter();
  for (const [width, height] of [[278, 1500], [360, 1300], [390, 1300], [1280, 1300]]) {
    await page.setViewportSize({ width, height });

    for (const [name, reply, badges] of [["배지 없음", CALM, []], ["배지 셋", HOT, BADGES]]) {
      replies = { lending: LENDING, leverage: reply };
      await open("/market/flow");
      await check(`${width} 수급지표 ${name}`, ["대차잔고 추이 (내외국인)", "한국 레버리지: 신용잔고·반대매매", ...badges]);
      await snap(`${width}-flow-${badges.length ? "badges" : "plain"}`);
    }

    const at = await boxes(), seen = JSON.stringify(at);
    if (width === 360) {
      ok("360 대차잔고: 요약이 제목 아랫줄에 있다", at.summary.top >= at.title.bottom - 1, seen);
      ok("360 대차잔고: 펼침 표시가 오른쪽 끝에 붙는다", Math.abs(at.mark.right - at.edge) <= 1, seen);
      for (const [step, name, mark] of [[1, "펼침", "∧"], [2, "접음", "∨"], [3, "다시 펼침", "∧"]]) {
        await lending.click();
        await lending.getByText(mark, { exact: true }).waitFor();
        await check(`360 대차잔고 ${name}`, ["대차잔고 추이 (내외국인)"]);
        await snap(`360-lending-${step}`);
      }
    }
    if (width === 1280) ok("1280 대차잔고: 제목과 요약이 한 줄에 있다", at.summary.top < at.title.bottom && at.title.top < at.summary.bottom, seen);

    replies = { "kr-top2-earnings": TOP2 };
    await open("/market/indicators");
    await page.getByText(/^Top2 \d/).waitFor();
    await check(`${width} 시장지표`, ["삼성전자+SK하이닉스 vs KOSPI 나머지 전체 순이익"]);
    await snap(`${width}-indicators`);

    replies = {};
    await open("/market/indicators");
    await check(`${width} 시장지표 오류`, ["삼성전자+SK하이닉스 vs KOSPI 나머지 전체 순이익"]);
    const marks = await page.evaluate(() => [...document.querySelectorAll(".mkt-title")].filter((el) => el.getClientRects().length && el.nextElementSibling?.textContent === "오류").map((el) => {
      const range = document.createRange();
      range.selectNodeContents(el.nextElementSibling);
      return { title: el.textContent, lines: new Set([...range.getClientRects()].map((b) => Math.round(b.top))).size };
    }));
    const broken = marks.filter((m) => m.lines !== 1);
    ok(`${width} 시장지표 오류: 「오류」가 한 줄이다`, marks.some((m) => m.title === "삼성전자+SK하이닉스 vs KOSPI 나머지 전체 순이익") && broken.length === 0, `오류 카드 ${marks.length}개, 갈라짐: ${broken.map((m) => m.title).join(", ")}`);
    const notes = await page.getByText("데이터를 불러오지 못했습니다.").evaluateAll((els) => els.filter((el) => el.getClientRects().length).map((el) => window.splitWords(el)));
    const torn = notes.filter((s) => s.length);
    ok(`${width} 시장지표 오류: 안내 글의 낱말이 줄 사이에서 쪼개지지 않는다`, notes.length > 0 && torn.length === 0, `안내 글 ${notes.length}개, 쪼개짐: ${torn.map((s) => s.join(", ")).join(" / ")}`);
    await snap(`${width}-indicators-error`);
  }
});
