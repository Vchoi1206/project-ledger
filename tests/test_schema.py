# AI 초안, 검토: 최다정 (2026-11-26)
# schema.sql + sample.sql이 실제로 실행되고, 핵심 제약이 동작하는지 확인한다.
import sqlite3
from pathlib import Path

import pytest

DB_DIR = Path(__file__).parent.parent / "db"


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")  # 파일 없이 메모리에만 만드는 DB
    c.executescript((DB_DIR / "schema.sql").read_text(encoding="utf-8"))
    c.executescript((DB_DIR / "sample.sql").read_text(encoding="utf-8"))
    yield c
    c.close()


def test_sample_lines_all_have_category(conn):
    # ADR 003: 업무 분류는 모든 줄에 붙는다
    missing = conn.execute(
        "SELECT COUNT(*) FROM worklog_items WHERE category_code IS NULL"
    ).fetchone()[0]
    assert missing == 0


def test_unknown_category_is_rejected(conn):
    # 목록에 없는 분류는 REFERENCES가 막아야 한다
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO worklog_items VALUES (99, 1, 99, '테스트', 'rule', 'dance')"
        )
