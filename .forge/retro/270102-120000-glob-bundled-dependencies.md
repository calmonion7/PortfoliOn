# 2027-01-02 — `glob`은 하위 패키지 코드를 배포 파일에 묶어 넣는다

## Learnings
- **잠금 파일의 판이 맞아도 `glob` 안에서 도는 코드는 다를 수 있다.** `glob` 15.0.14의 기본 배포 파일(`index.min.js`)은 `minimatch` 등을 안에 묶어 넣는다. [12-28 회고](261228-120000-frontend-package-patch-lockfile.md)의 13.0.7만의 일이 아니다.
  - 점검: `minimatch`·`brace-expansion`·`@isaacs/nonrecursive-glob-match`를 패치할 때는 `glob` 소스맵에 묶인 판도 목표 판과 견준다. 묶인 판이 낮으면 잠금 파일에서 그 패키지만 올려서는 안 되고 `glob`도 올려야 한다.
  - 15.0.14에 묶인 판은 `minimatch` 11.0.26, `nonrecursive-glob-match` 1.1.13, `brace-expansion` 5.1.6으로 이번 잠금 파일과 같았다.
