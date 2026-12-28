"""users.email_verified_at 컬럼 — 스키마 파일과 기동 마이그레이션(ADR-0006)의 쌍을 못박는다."""
import pathlib

import main


def _migrate_ddl(monkeypatch) -> list[str]:
    import services.db as db

    ddl = []
    monkeypatch.setattr(db, "execute", lambda sql, *a, **k: ddl.append(sql))
    main._migrate()
    return ddl


def test_migrate_and_schema_both_declare_email_verified_at(monkeypatch):
    ddl = _migrate_ddl(monkeypatch)
    assert "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMPTZ" in ddl

    schema = pathlib.Path(main.__file__).parent.joinpath("auth_schema.sql").read_text(encoding="utf-8")
    block = schema.split("CREATE TABLE users (")[1].split(");")[0]
    column = [line.split("--")[0].split() for line in block.splitlines() if "email_verified_at" in line]
    # NOT NULL·DEFAULT 없이 — 비어 있음이 「아직 확인 안 됨」이다.
    assert [[w.rstrip(",") for w in c] for c in column] == [["email_verified_at", "TIMESTAMPTZ"]]


def test_migrate_does_not_change_existing_user_rows(monkeypatch):
    """기동 마이그레이션은 users에 컬럼만 더하고 기존 행의 값은 고치지 않는다."""
    touching_users = [s for s in _migrate_ddl(monkeypatch) if " users " in f" {' '.join(s.split())} "]
    assert touching_users == ["ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMPTZ"]
