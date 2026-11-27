# AI 초안, 검토: 최다정 (2026-11-27)
# metrics(지표 조회)와 calculate(계산기): 허용 밖 거부, 묶음 조합, 권한 차이, 계산기 안전성
import sqlite3
from pathlib import Path

import pytest

from core.stages import seed
from ledger_mcp.calc import CalcError, calculate, numbers_in
from ledger_mcp.metrics import MetricError, metrics
from ledger_mcp.queries import Viewer

DB_DIR = Path(__file__).parent.parent / "db"
A, B, C = Viewer(1, "member"), Viewer(2, "member"), Viewer(3, "manager")


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
        c.executescript((DB_DIR / f).read_text(encoding="utf-8"))
    seed(c)
    yield c


def val(rows, key):
    return {r.get("project") or r.get("person") or r.get("team"): r[key] for r in rows}


@pytest.mark.parametrize("args", [
    ("salary", []), ("lines", ["weekday"]), ("lines", ["team", "month", "person"]),
    ("lines", ["team", "team"]), ("planned_members", ["team"]), ("common_ratio", ["project"]),
])
def test_rejects_outside_allowlist(conn, args):
    with pytest.raises(MetricError):
        metrics(conn, C, *args)


def test_rejects_bad_filters(conn):
    with pytest.raises(MetricError):
        metrics(conn, C, "lines", [], sql="1=1")                      # 모르는 조건
    with pytest.raises(MetricError):
        metrics(conn, C, "lines", [], start="2026-12-01' OR '1'='1")  # 날짜 형식 아님


def test_name_contains_is_a_value_not_sql(conn):
    assert metrics(conn, C, "lines", ["project"], name_contains="' OR 1=1 --") == []


def test_project_hours_split_shared_line(conn):
    # 하반기: 2(명단 정리) + 2(설문) + 4/2(답사 줄은 두 워크숍 공통) = 6
    assert val(metrics(conn, C, "est_hours", ["project"]), "est_hours") == {
        "2026 전직원 하반기 워크숍": 6.0, "2027 전직원 상반기 워크숍": 4.0}


def test_name_and_year_filters(conn):
    rows = metrics(conn, C, "lines", ["project"], name_contains="하반기")
    assert [r["project"] for r in rows] == ["2026 전직원 하반기 워크숍"]
    assert [r["project"] for r in metrics(conn, C, "lines", ["project"], year=2027)] == ["2027 전직원 상반기 워크숍"]


def test_two_groups(conn):
    rows = metrics(conn, C, "lines", ["team", "category"])
    got = {(r["team"], r["category"]): r["lines"] for r in rows}
    assert sum(v for (t, _), v in got.items() if t == "정산팀") == 6
    assert got[("정산팀", "meeting")] == 1                              # '직원 미팅'


def test_role_changes_result(conn):
    assert set(val(metrics(conn, C, "common_ratio", ["person"]), "common_ratio")) == {"가상인물A", "가상인물B"}
    assert set(val(metrics(conn, A, "common_ratio", ["person"]), "common_ratio")) == {"가상인물A"}
    # 명단 인원도 보이는 사람만: B는 하반기 명단 2명 중 자기만 보인다
    assert val(metrics(conn, B, "planned_members", ["project"]), "planned_members") == {"2026 전직원 하반기 워크숍": 1}


def test_basis_label(conn):
    assert all("일지 기반 추정" in r["basis"] for r in metrics(conn, C, "work_days", ["month"]))


def test_calculate_ok():
    assert calculate("(6.0 + 4.0) / 2") == 5.0
    assert calculate("avg(29, 33, 19)") == 27.0
    assert calculate("(19 - 33) / 33 * 100") == -42.424
    assert sorted(numbers_in("avg(29, 33) - 1.5")) == [1.5, 29, 33]


@pytest.mark.parametrize("expr", [
    "__import__('os').system('ls')", "open('x')", "(1).real", "().__class__", "abs(-1)",
    "x + 1", "2 ** 100", "[1, 2]", "avg(*[1])", "max(1, key=1)", "True + 1", "1 / 0", "'a' * 3", "",
])
def test_calculate_rejects(expr):
    with pytest.raises(CalcError):
        calculate(expr)
