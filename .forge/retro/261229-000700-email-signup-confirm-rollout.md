# 2026-12-29 — 이메일 가입 확인 배포 순서

## 배포 순서
아래 순서를 지킨다. AI는 운영 DB와 `.env`를 건드리지 않는다.

1. **(사람)** 운영 실행 자리 `.env`에 메일 키 `SMTP_HOST`·`SMTP_PORT`·`SMTP_USER`·`SMTP_PASSWORD`·`MAIL_FROM`을 넣는다(`docs/CONFIGURATION.md`). 하나라도 없으면 이메일 가입 요청이 503이다.
2. **(사람)** dev에 올리기 **전에** 고친 `seed-test-account.py`를 dev에서 다시 돌린다(명령은 `verify-portfolion` SKILL.md 「떠 있는 dev 확인」). 빠뜨리면 시험 계정 로그인이 403이다.
3. dev에 배포하고 `dev-check.mjs`를 돌린다.
4. 운영에 배포한다.
5. **(사람)** 운영의 시험 계정에 `email_verified_at`을 넣고(`UPDATE users SET email_verified_at = NOW() WHERE email = '<시험 계정 이메일>';`), 자기 메일로 가입을 한 번 해 본다. 넣기 전에는 그 계정으로 로그인하는 운영 점검 스크립트가 403으로 실패한다.

## 확인하지 못한 것
- 진짜 메일 업체로의 발송과 도착(스팸함 여부 포함), 진짜 구글·깃허브 로그인. 위 5번에서 가입을 해 볼 때 메일이 오는지 본다.
