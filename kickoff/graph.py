# AI 초안, 검토: 최다정 (2026-11-27)
# 착수 지원 그래프: 입력 → 과거 사례 조회 → 초안(LLM) → 검사(코드) → 사람 검토(interrupt) → 등록
import sqlite3
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from kickoff import drafter as dr
from kickoff.rules import REQUIRED_ROLES, check
from kickoff.tools import lookup

MAX_RETRY = 2   # 검사 실패 시 초안으로 돌아가는 최대 횟수


class State(TypedDict, total=False):
    request: dict        # name_hint, type_code, start, end, candidates(배정 가능한 person_id)
    past: list           # 같은 유형 과거 프로젝트 (MCP project_status)
    load: list           # 기간 중 사람별 부하 (MCP workload)
    draft: dict
    check: dict          # ok, errors, warnings
    retries: int
    feedback: list       # 초안이 고칠 점 (검사 실패 + 사람 의견)
    decision: str        # 사람 검토 결과: confirm / revise
    reviewer: int        # 확정한 사람 person_id → projects.created_by
    project_id: int


def build(server, register_db, draft_fn=dr.fake_drafter, checkpointer=None):
    def intake(s):
        r = s["request"]
        if r["type_code"] not in REQUIRED_ROLES or r["start"] > r["end"]:
            raise ValueError(f"잘못된 요청: {r}")
        return {"retries": 0, "feedback": []}

    def find_past(s):
        r = s["request"]
        past, load = lookup(server, r["type_code"], r["start"], r["end"])
        return {"past": past, "load": load}

    def draft(s):
        try:
            d = dr.validate(draft_fn(s), {r["person_id"] for r in s["load"]} | set(s["request"].get("candidates", [])))
        except (ValueError, KeyError) as e:      # 형식이 틀린 답도 "검사 실패"로 다룬다
            d = {"name": "", "members": [], "reason": f"형식 오류: {e}"}
        return {"draft": {**d, "type_code": s["request"]["type_code"]}}

    def inspect(s):
        c = check(s["draft"], s["load"])
        if c["ok"]:
            return {"check": c}
        return {"check": c, "retries": s["retries"] + 1, "feedback": s["feedback"] + c["errors"]}

    def after_check(s):
        if s["check"]["ok"] or s["retries"] > MAX_RETRY:
            return "review"            # 2번 다시 써도 안 되면 실패 내용을 들고 사람에게
        return "draft"

    def review(s):
        ans = interrupt({"draft": s["draft"], "check": s["check"]})   # 여기서 멈추고 저장
        if ans["decision"] == "confirm" and s["check"]["ok"]:
            if not isinstance(ans.get("reviewer"), int):
                raise ValueError("확정에는 reviewer(person_id)가 필요")   # 누가 확정했는지 없이 등록하지 않는다
            return {"decision": "confirm", "reviewer": ans["reviewer"]}
        note = ans.get("comment") or "검사 실패가 남아 확정할 수 없음"   # 실패 초안은 확정 불가
        return {"decision": "revise", "feedback": s["feedback"] + [f"검토 의견: {note}"], "retries": 0}

    def after_review(s):
        return "register" if s["decision"] == "confirm" else "draft"

    def register(s):
        d, r = s["draft"], s["request"]
        with sqlite3.connect(register_db) as c:
            pid = c.execute("INSERT INTO projects (official_name, type_code, start_date, end_date, created_by)"
                            " VALUES (?,?,?,?,?)", (d["name"], r["type_code"], r["start"], r["end"], s["reviewer"])).lastrowid
            c.executemany("INSERT INTO project_members VALUES (?,?,?,?,NULL)",
                          [(pid, m["person_id"], m["role"], r["start"]) for m in d["members"]])
        return {"project_id": pid}

    g = StateGraph(State)
    for name, fn in [("intake", intake), ("find_past", find_past), ("draft", draft),
                     ("inspect", inspect), ("review", review), ("register", register)]:
        g.add_node(name, fn)
    g.add_edge(START, "intake"); g.add_edge("intake", "find_past"); g.add_edge("find_past", "draft")
    g.add_edge("draft", "inspect")
    g.add_conditional_edges("inspect", after_check, ["draft", "review"])
    g.add_conditional_edges("review", after_review, ["draft", "register"])
    g.add_edge("register", END)
    return g.compile(checkpointer=checkpointer)
