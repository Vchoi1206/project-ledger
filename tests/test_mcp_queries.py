# AI 초안, 검토: 최다정 (2026-11-27)
# MCP 조회 함수: 숫자가 SQL로 맞게 나오는지, 권한별로 걸러지는지 확인한다.
import sqlite3
from pathlib import Path

import pytest

from ledger_mcp import queries as q

DB_DIR = Path(__file__).parent.parent / "db"
A, B, C = 1, 2, 3  # A=행사팀원, B=정산팀원, C=기획과 과장


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
        c.executescript((DB_DIR / f).read_text(encoding="utf-8"))
    yield c
    c.close()


def test_visible_persons_by_role(conn):
    assert q.visible_person_ids(conn, q.Viewer(A, "member")) == [A]
    assert q.visible_person_ids(conn, q.Viewer(C, "manager")) == [A, B, C]  # 과 아래 팀 전부
    assert q.visible_person_ids(conn, q.Viewer(A, "manager")) == [A]        # 팀 아래엔 아무도 없음
    assert q.visible_person_ids(conn, q.Viewer(B, "all")) == [A, B, C]


def test_unknown_role_is_rejected(conn):
    with pytest.raises(ValueError):
        q.visible_person_ids(conn, q.Viewer(A, "admin"))


def test_project_status_counts_exclude_rejected(conn):
    rows = {r["project_id"]: r for r in q.project_status(conn, q.Viewer(C, "all"), today="2026-12-01")}
    # 프로젝트 1: 줄 1,2,8 연결 (줄 5는 rejected라 빠짐)
    assert rows[1]["linked_items"] == 3
    assert rows[1]["unconfirmed_items"] == 3   # needs_check 1, ask 2
    assert rows[1]["state"] == "진행중"
    assert 3 not in rows                       # ADR 006: 정산(상시 업무)은 프로젝트가 아님 → 줄 4, 6, 7은 no_match


def test_member_sees_only_own_items(conn):
    rows = {r["project_id"]: r for r in q.project_status(conn, q.Viewer(B, "member"), today="2026-12-01")}
    assert rows[1]["linked_items"] == 0   # 프로젝트 1의 줄은 모두 A 기록
    assert 3 not in rows                  # B의 줄 6, 7은 공통 업무 (ADR 006)


def test_workload_by_person(conn):
    rows = q.workload(conn, q.Viewer(C, "manager"), "2026-12-01", "2026-12-31")
    by = {r["person_id"]: r for r in rows}
    assert by[A]["logs"] == 2 and by[A]["items"] == 5
    assert by[B]["items"] == 3 and by[B]["project_items"] == 0  # 공통 업무만
    assert C not in by                                         # 기록 없는 사람은 빠짐


def test_recent_logs_and_evidence(conn):
    v = q.Viewer(A, "member")
    logs = q.recent_logs(conn, v, project_id=1)
    assert [r["log_id"] for r in logs] == [1, 3]   # 최신 날짜 먼저
    ev = q.evidence(conn, v, project_id=1)
    assert {r["item_id"] for r in ev} == {1, 2, 8}
    assert ev[0]["method"] in ("alias", "date")
    assert q.evidence(conn, q.Viewer(B, "member"), project_id=1) == []  # 남의 근거는 못 봄


def test_server_has_four_readonly_tools(tmp_path, monkeypatch):
    import asyncio
    db = tmp_path / "t.db"
    with sqlite3.connect(db) as c:
        for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
            c.executescript((DB_DIR / f).read_text(encoding="utf-8"))
    monkeypatch.setenv("LEDGER_DB", str(db))
    from ledger_mcp import server
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"project_status", "workload", "recent_logs", "evidence"}
    with pytest.raises(sqlite3.OperationalError):  # 읽기 전용 연결은 쓰기를 거절
        server._conn().execute("DELETE FROM worklogs")
