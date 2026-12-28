# 2026-12-28 — 프론트 패키지 보안 패치에서 걸린 것 (vite·axios·minimatch·glob 등)

## Learnings
- **npm은 패키지를 새 판으로 갈아 끼울 때 그 아래에서만 쓰던 하위 패키지도 최신판으로 다시 고른다.** 옛 판이 새 요구 범위에 들어도 남기지 않는다. 이번에 `tslib`, `path-scurry` 아래 `lru-cache`가 필요 없이 올라갔고, 하나는 「새 판이 요구해서 올랐다」고 잘못 보고돼 뒤에 되돌렸다.
  - 점검: 패치 전 잠금 파일과 견줘 판이 바뀐 항목마다 **옛 판이 지금의 모든 요구 범위(overrides 반영)를 만족하는지 계산**한다. 올리려던 패키지가 아닌데 만족하면 되돌린다. diff를 눈으로 보고 까닭을 짐작하지 않는다.
  - 되돌리기(잠금 파일은 손으로 고치지 않는다): 맨 위 자리는 `npm install --package-lock-only -D <이름>@<옛 판>` 뒤 `npm uninstall --package-lock-only <이름>`. 중첩된 자리는 임시 `overrides`를 걸어 설치하고, 지운 뒤 한 번 더 설치한다. `tslib`처럼 여러 곳이 쓰는 것에 임시 `overrides`를 걸면 사본이 여러 자리에 생긴다.
- **`npm update <이름>`은 정해 둔 판에서 멈추지 않고 허용 범위의 최신판까지 올린다.** `minimatch`를 11.0.10으로 올리려 했는데 2026-12-28에 나온 11.0.30이 잡혔고 하위 패키지 2개도 따라 올라갔다. `npm update minimatch --package-lock-only --before=2026-12-01`처럼 날짜를 끊어 목표 판에 맞췄다.
- **`minimatch` 11 + `glob` 11은 오류 없이 빈 결과를 낸다.** 빌드는 성공하는데 `sw.js`의 precache가 9개에서 1개로 줄었다. `glob`·`minimatch`·`workbox-build`를 건드리면 빌드 성공만 보지 말고 precache 목록을 바꾸기 전과 견줄 것.
- **`glob` 13.0.7은 옛 `minimatch`·`brace-expansion` 코드를 자기 파일 안에 품고 있다.** 잠금 파일의 판만 맞고 옛 코드가 돌아서 14.0.9를 골랐다. `overrides` 두 건은 `filelist`가 `minimatch` ^5, `workbox-build`가 `glob` ^11만 허용해서 있다.
