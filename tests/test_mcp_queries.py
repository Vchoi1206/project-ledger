# AI 초안, 검토: 최다정 (2026-11-27)
# MCP 조회 함수: 숫자가 SQL로 맞게 나오는지, 권한별로 걸러지는지 확인한다.
import sqlite3
from pathlib import Path

import pytest

from core.stages import seed
from ledger_mcp import queries as q

DB_DIR = Path(__file__).parent.parent / "db"
A, B, C = 1, 2, 3  # A=행사팀원, B=정산팀원, C=기획과 과장


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
        c.executescript((DB_DIR / f).read_text(encoding="utf-8"))
    seed(c)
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
    assert names == {"project_status", "workload", "recent_logs", "evidence", "metrics", "calculate", "find_person", "find_projects"}
    with pytest.raises(sqlite3.OperationalError):  # 읽기 전용 연결은 쓰기를 거절
        server._conn().execute("DELETE FROM worklogs")


def test_status_shows_planned_and_logged_people(conn):
    rows = {r["project_id"]: r for r in q.project_status(conn, q.Viewer(C, "all"), today="2026-12-31")}
    assert rows[2]["planned_members"] == 2 and rows[2]["logged_people"] == 1   # C는 명단에만
    assert rows[1]["pm_person_id"] == A


def test_workload_hours_split_and_missing_clock(conn):
    by = {r["person_id"]: r for r in q.workload(conn, q.Viewer(C, "all"), "2026-11-01", "2026-12-31")}
    # A: 12/16 09:00~18:00 = 8시간, 4줄 / 12/12 09:00~13:00 = 4시간(휴게 없음), 1줄
    assert by[A]["est_hours"] == 12.0
    # 12/16 프로젝트 줄 3개 × 2시간 + 12/12 1줄 × 4시간
    assert by[A]["est_project_hours"] == 10.0 and by[A]["project_days"] == 2
    # B: 11/20 08:30~19:30 = 11시간 - 1 = 10시간 / 12/14 미입력 → 시간 빼고 비율에 남김
    assert by[B]["est_hours"] == 10.0 and by[B]["clock_missing_ratio"] == 0.5
    assert by[B]["common_ratio"] == round(5 / 6, 3)     # 6줄 중 no_match 5줄 (5번 줄은 거절이라 연결 없음)


def test_workload_never_returns_clock_times(conn):
    for unit in ("person", "team"):
        for r in q.workload(conn, q.Viewer(C, "all"), "2026-11-01", "2026-12-31", unit):
            assert not {"clock_in", "clock_out"} & set(r)
            assert not any(":" in str(v) for v in r.values())       # '09:00' 같은 값이 섞이지 않게
            assert r["basis"].startswith("일지 기반 추정")


def test_workload_team_sums_people(conn):
    person = q.workload(conn, q.Viewer(C, "all"), "2026-11-01", "2026-12-31")
    team = {r["name"]: r for r in q.workload(conn, q.Viewer(C, "all"), "2026-11-01", "2026-12-31", "team")}
    by = {r["person_id"]: r for r in person}
    assert team["행사팀"]["est_hours"] == by[A]["est_hours"] and team["행사팀"]["people"] == 1
    assert sum(t["est_hours"] for t in team.values()) == sum(p["est_hours"] for p in person)
    with pytest.raises(ValueError):
        q.workload(conn, q.Viewer(C, "all"), "2026-11-01", "2026-12-31", "dept")
