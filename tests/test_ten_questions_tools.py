# AI 초안, 검토: 최다정 (2026-11-27)
# 실제 질문 10개용 도구: find_person, find_projects, metrics(load, duration_days, project_ratio, division)
# 데모 DB, 오늘 = 2026-12-16 → 현재 = 2026-12-03 ~ 12-16
import sqlite3
from pathlib import Path

import pytest

from core.stages import seed
from ledger_mcp.metrics import MetricError, metrics
from ledger_mcp.org import current_window, find_person
from ledger_mcp.projects import duration_days, find_projects
from ledger_mcp.queries import Viewer

DB_DIR = Path(__file__).parent.parent / "db"
A, B, C = Viewer(1, "member"), Viewer(2, "member"), Viewer(3, "manager")


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setenv("LEDGER_TODAY", "2026-12-16")
    c = sqlite3.connect(":memory:")
    for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
        c.executescript((DB_DIR / f).read_text(encoding="utf-8"))
    seed(c)
    c.execute("INSERT INTO persons (person_id, name) VALUES (4, '가상인물A')")      # 동명이인
    c.execute("INSERT INTO memberships (person_id, unit_id, membership_type, start_date) VALUES (4, 4, '주소속', '2026-01-01')")
    yield c


def test_window_and_duration():
    assert current_window("2026-11-27") == ("2026-11-14", "2026-11-27")
    assert duration_days("2026-10-20", "2026-12-09") == 51
    assert duration_days("2026-10-20", None) is None


def test_find_person_namesakes_and_permission(conn):
    assert [p["person_id"] for p in find_person(conn, C, "가상인물A")] == [1, 4]   # 후보 둘
    assert find_person(conn, B, "가상인물A") == []                                # 팀원은 남을 못 찾음
    assert find_person(conn, C, "가상인물A")[0]["division"] == "기획과"


def test_find_projects_filters(conn):
    rows = find_projects(conn, C, name_contains="하반기워크숍")                   # 띄어쓰기 무시
    assert [r["project"] for r in rows] == ["2026 전직원 하반기 워크숍"]
    assert rows[0]["pm"] == "가상인물A" and rows[0]["division"] == "기획과" and rows[0]["duration_days"] == 31
    assert [r["project_id"] for r in find_projects(conn, C, state="진행중")] == [2]   # 1번은 12-15 종료
    mine = find_projects(conn, C, person=2)
    assert [(r["project_id"], r["participation"]) for r in mine] == [(1, "명단")]  # B: 명단만 (결산 줄은 거절됨)


def test_find_projects_permission(conn):
    assert find_projects(conn, B, year=2027) == []        # B는 상반기 워크숍 명단·기록 없음
    with pytest.raises(ValueError):
        find_projects(conn, C, state="곧")


def test_load_formula_and_materials(conn):
    rows = {r["person_id"]: r for r in metrics(conn, C, "load", ["person"])}
    a = rows[1]
    assert (a["est_project_hours"], a["active_projects"], a["load"]) == (10.0, 2, 20.0)   # 10시간 × 2개
    assert rows[2]["load"] == 0.0 and a["period"] == "2026-12-03~2026-12-16"


def test_load_by_division_is_per_person_average(conn):
    [d] = metrics(conn, Viewer(3, "all"), "load", ["division"], division="기획과")
    assert d["people"] == 4 and d["load"] == 5.0 and d["est_project_hours"] == 2.5      # 20 / 4명


def test_load_member_sees_only_self(conn):
    assert [r["person_id"] for r in metrics(conn, A, "load", ["person"])] == [1]
    with pytest.raises(MetricError):
        metrics(conn, C, "load", ["project"])


def test_duration_and_project_count(conn):
    [d] = metrics(conn, C, "duration_days", [], name_contains="워크숍")
    assert d["duration_days"] == 34.0 and d["projects"] == 2                          # (31 + 37) / 2
    [h] = metrics(conn, C, "est_hours", [], name_contains="워크숍")
    assert h["projects"] == 2


def test_project_and_common_ratio_by_division(conn):
    [p] = metrics(conn, C, "project_ratio", ["division"], current=True)
    [c] = metrics(conn, C, "common_ratio", ["division"], current=True)
    assert p["project_ratio"] == 0.5 and c["common_ratio"] == 0.5    # 현재 2주: 8줄 중 프로젝트 4, 공통 4
    with pytest.raises(MetricError):
        metrics(conn, C, "lines", [], current=True, start="2026-12-01")
