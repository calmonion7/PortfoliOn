-- backend/auth_schema.sql
-- Authentication schema for Docker PostgreSQL
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email         TEXT UNIQUE NOT NULL,
    password_hash TEXT,
    oauth_provider TEXT,
    oauth_sub     TEXT,
    role          TEXT NOT NULL DEFAULT 'user',
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    email_verified_at TIMESTAMPTZ  -- 이메일 확인 시각(NULL = 아직 확인 안 됨)
);

CREATE TABLE refresh_tokens (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    UUID REFERENCES users(id) ON DELETE CASCADE,
    token      TEXT UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Role column added 2026-05-30
-- ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user';
-- UPDATE users SET role = 'admin' WHERE email = 'calmonion@gmail.com';
