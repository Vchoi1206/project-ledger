# AI 초안, 검토: 최다정 (2026-11-27)
# 착수 그래프: 재시도 횟수, 사람 검토에서 멈춤, 껐다 켜도 이어지기, 등록. LLM은 가짜로 바꿔 끼운다
import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from core.stages import seed
from kickoff import drafter as dr
from kickoff.graph import build

REQ = {"name_hint": "가상 연말 행사", "type_code": "event", "start": "2026-11-15",
       "end": "2026-12-31", "candidates": [1, 2, 3]}


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "ledger.db"
    with sqlite3.connect(path) as c:
        for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
            c.executescript(open(f"db/{f}", encoding="utf-8").read())
        seed(c)
    monkeypatch.setenv("LEDGER_DB", str(path))       # 같은 프로세스 MCP 서버가 이 DB를 읽는다
    monkeypatch.setenv("LEDGER_ROLE", "manager"); monkeypatch.setenv("LEDGER_PERSON_ID", "3")
    return str(path)


def app(db, draft_fn=dr.fake_drafter, saver_path=":memory:"):
    from ledger_mcp.server import mcp
    saver = SqliteSaver(sqlite3.connect(saver_path, check_same_thread=False))
    return build(mcp, db, draft_fn, saver)


CFG = {"configurable": {"thread_id": "t1"}}


def test_retry_then_stops_at_review(db):
    g = app(db)
    out = g.invoke({"request": REQ}, CFG)
    assert "__interrupt__" in out                   # 사람 검토에서 멈춤
    s = g.get_state(CFG).values
    assert s["retries"] == 1 and s["check"]["ok"]   # 첫 초안 실패 → 한 번 다시 써서 통과
    assert s["feedback"][0].startswith("필수 역할 누락")


def test_gives_up_after_two_retries(db):
    calls = []
    def bad(s):
        calls.append(1)
        return {"name": "x", "members": [], "reason": ""}
    g = app(db, bad)
    g.invoke({"request": REQ}, CFG)
    assert len(calls) == 3                          # 처음 1번 + 재시도 2번
    assert not g.get_state(CFG).values["check"]["ok"]   # 실패를 들고 사람에게 간다


def test_bad_json_counts_as_failure(db):
    g = app(db, lambda s: {"members": [{"person_id": 99, "role": "boss"}]})
    g.invoke({"request": REQ}, CFG)
    assert g.get_state(CFG).values["draft"]["reason"].startswith("형식 오류")


def test_resume_after_restart_and_register(db, tmp_path):
    ck = str(tmp_path / "ck.sqlite")
    app(db, saver_path=ck).invoke({"request": REQ}, CFG)    # 1번 프로세스: 검토에서 멈춤
    g2 = app(db, saver_path=ck)                             # "껐다 켬": 새 그래프, 같은 저장소
    assert g2.get_state(CFG).next == ("review",)
    g2.invoke(Command(resume={"decision": "revise", "comment": "pm은 2번으로"}), CFG)
    assert g2.get_state(CFG).next == ("review",)            # 의견 반영 초안 → 다시 검토
    out = g2.invoke(Command(resume={"decision": "confirm", "reviewer": 1}), CFG)
    with sqlite3.connect(db) as c:
        by, = c.execute("SELECT created_by FROM projects WHERE project_id = ?", (out["project_id"],)).fetchone()
        assert by == 1                                       # 3 고정이 아니라 확정한 사람
        name, = c.execute("SELECT official_name FROM projects WHERE project_id = ?",
                          (out["project_id"],)).fetchone()
        n, = c.execute("SELECT COUNT(*) FROM project_members WHERE project_id = ?", (out["project_id"],)).fetchone()
    assert name == "가상 연말 행사" and n == 3


def test_cannot_confirm_failed_draft(db):
    g = app(db, lambda s: {"name": "x", "members": [], "reason": ""})
    g.invoke({"request": REQ}, CFG)
    g.invoke(Command(resume={"decision": "confirm"}), CFG)    # 실패한 초안을 확정하려 해도
    s = g.get_state(CFG)
    assert s.next == ("review",) and "project_id" not in s.values   # 등록 안 되고 다시 검토로


def test_confirm_without_reviewer_is_refused(db):
    g = app(db)
    g.invoke({"request": REQ}, CFG)
    with pytest.raises(ValueError):
        g.invoke(Command(resume={"decision": "confirm"}), CFG)
    assert g.get_state(CFG).next == ("review",)             # 등록 안 되고 검토에 그대로 남는다
