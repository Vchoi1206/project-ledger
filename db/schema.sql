PRAGMA foreign_keys = ON;  -- [수정] SQLite는 이게 있어야 REFERENCES를 검사한다

-- 조직 단위 (부서/과/팀 트리)
CREATE TABLE units (
    unit_id      INTEGER PRIMARY KEY,
    parent_id    INTEGER REFERENCES units(unit_id),  -- [수정] REFERENCE → REFERENCES / 상위 단위
    unit_type    TEXT NOT NULL,                      -- 과, 팀 등
    name         TEXT NOT NULL,
    start_date   TEXT NOT NULL,
    end_date     TEXT                                -- 비어있으면 현재 조직
);

-- 사람
CREATE TABLE persons (
    person_id    INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    telegram_id  TEXT UNIQUE                         -- [수정] 괄호 하나 삭제
);

-- 소속 이력 : 누가 언제부터 언제까지 어느 단위에
CREATE TABLE memberships (
    membership_id    INTEGER PRIMARY KEY,
    person_id        INTEGER NOT NULL REFERENCES persons(person_id),
    unit_id          INTEGER NOT NULL REFERENCES units(unit_id),
    membership_type  TEXT NOT NULL DEFAULT '주소속',  -- 주소속, 겸직, 파견, 임시배치
    start_date       TEXT NOT NULL,
    end_date         TEXT                             -- 비어있으면 현재 소속
);

-- [수정] 두 번째 CREATE TABLE units(persons 복사본) 삭제

CREATE TABLE worklogs (
    log_id      INTEGER PRIMARY KEY,
    person_id   INTEGER NOT NULL REFERENCES persons(person_id),
    work_date   TEXT NOT NULL,                        -- [수정] INTEGER → TEXT ('2026-01-05')
    raw_text    TEXT NOT NULL,                        -- [수정] text → raw_text (원문 통째로)
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))  -- [수정] 끝의 마침표 삭제
);

-- [추가] 업무 분류 코드 (ADR 003): 모든 줄에 붙는 두 번째 축
CREATE TABLE work_categories (
    category_code  TEXT PRIMARY KEY,   -- 'meeting', 'report', 'study', ...
    name           TEXT NOT NULL       -- '회의', '보고', '학습', ...
);

CREATE TABLE worklog_items (
    item_id       INTEGER PRIMARY KEY,
    log_id        INTEGER NOT NULL REFERENCES worklogs(log_id),
    line_no       INTEGER NOT NULL,
    line_text     TEXT NOT NULL,                    -- [수정] text → line_text (쪼갠 한 줄)
    split_method  TEXT NOT NULL CHECK (split_method IN ('rule', 'llm')),
    category_code TEXT REFERENCES work_categories(category_code),  -- [추가] 비어 있으면 아직 분류 전
    UNIQUE (log_id, line_no)
);

CREATE TABLE project_types (
    type_code  TEXT PRIMARY KEY,     -- 'event', 'regular', 'special', 'urgent' (ADR 006: routine 삭제)
    name       TEXT NOT NULL,        -- '특별·기념 행사', '정기 사업', '대규모 콘텐츠·기록 사업', '긴급 업무'
    has_stage  INTEGER NOT NULL DEFAULT 1 CHECK (has_stage IN (0, 1))  -- 단계가 없는 유형이면 0
);

CREATE TABLE projects (
    project_id     INTEGER PRIMARY KEY,
    official_name  TEXT NOT NULL,
    type_code      TEXT NOT NULL REFERENCES project_types(type_code),
    start_date     TEXT NOT NULL,
    end_date       TEXT CHECK (end_date IS NULL OR end_date >= start_date),  -- [추가] 비어있으면 진행중
    project_pm     INTEGER REFERENCES persons(person_id),
    created_by     INTEGER NOT NULL REFERENCES persons(person_id),  -- 코드가 반드시 넣음
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE project_aliases (
    alias_id    INTEGER PRIMARY KEY,                -- [수정] aliase_id 오타
    project_id  INTEGER NOT NULL REFERENCES projects(project_id),
    alias       TEXT NOT NULL,                      -- [수정] name → alias (정식 명칭과 구분)
    UNIQUE (alias, project_id)                       -- [추가] ADR 001: 같은 짝 두 번 저장 금지
);

CREATE TABLE item_links (
    link_id     INTEGER PRIMARY KEY,
    item_id     INTEGER NOT NULL REFERENCES worklog_items(item_id),  -- [수정] 쉼표 추가, worklogitem_id → item_id
    project_id  INTEGER REFERENCES projects(project_id),  -- 비어 있으면 '프로젝트 아닌 업무'
    -- [추가] ADR 002: 연결마다 근거를 남긴다
    method        TEXT NOT NULL CHECK (method IN ('exact', 'alias', 'date', 'human', 'no_match')),  -- [추가] no_match: 프로젝트 없음으로 판단
    confidence    REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    status        TEXT NOT NULL CHECK (status IN ('auto', 'needs_check', 'ask', 'confirmed', 'rejected')),
    confirmed_by  INTEGER REFERENCES persons(person_id),  -- 사람이 확정/거절했을 때만
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (item_id, project_id)                          -- 같은 줄을 같은 프로젝트에 두 번 연결 금지
);
