# AI 초안, 검토: 최다정 (2026-11-29)
# 멀티에이전트 최소 버전: LLM 없이 도는 부분(형식·상한·검사·라우팅·하네스)을 시험한다.
import pytest

from multi import agents as A
from multi import core
from multi import orchestrator as O

NAMES = (["최성호", "송수연"], ["축제기획팀", "무대운영팀"])
ME = {"role": "manager", "person_id": 3}


def test_근거_없는_ok는_failed():
    assert core.result("ok", {"a": 1})["status"] == "failed"
    assert core.result("ok", {"a": 1}, [{"kind": "DB", "ref": "metrics"}])["status"] == "ok"
    with pytest.raises(ValueError):
        core.result("done")


def test_호출_상한():
    m = core.Meter("x", 2)
    m.tick(); m.tick()
    with pytest.raises(core.LimitHit):
        m.tick()


def test_handoff는_requester를_복사():
    r = dict(ME)
    h = core.handoff("t", "q", r)
    r["role"] = "all"                       # 밖에서 바꿔도 넘겨준 값은 그대로
    assert h["requester"]["role"] == "manager" and h["limits"]["calls"] == 6


@pytest.mark.parametrize("q,blocked", [
    ("수료식 운영 사례", False), ("최성호 수료식", True), ("무대운영팀 사례", True),
    ("예산 3000000 사례", True), ("a@b.com 문의", True), ("2027 수료식 사례", False)])
def test_검색어_검사(q, blocked):
    assert bool(core.check_query(q, NAMES)) is blocked


def test_인용_검사():
    ok = core.check_citations("## 참가\n- 약 80명 [문서:a.md]\n- 화면 호명 [출처:1]", {"a.md"}, {"1"}, set())
    assert ok["ok"]
    bad = core.check_citations("- 약 80명\n- 사례 [출처:9]", {"a.md"}, {"1"}, set())
    assert not bad["ok"] and len(bad["errors"]) == 2
    assert not core.check_citations("인용 없는 글", set(), set(), set())["ok"]


def test_문서_권한():
    files = lambda role: {h["file"] for h in A.search_docs("수료식 사후 평가 회의록", role, k=20)}
    assert any("사후평가" in f for f in files("manager"))
    assert not any("사후평가" in f for f in files("member"))


def test_리서치_오래된_출처는_빼기():
    fresh, stale = A.lookup_research("수료식 사례")
    assert 4 in {c["id"] for c in stale} and 4 not in {c["id"] for c in fresh}   # 2026-07-01 확인 → 151일


def test_리서치_막힌_검색어는_밖으로_안_감():
    res, m = A.research_agent(core.handoff("r", "최성호 수료식 사례", ME), NAMES)
    assert res["status"] == "refused" and m.calls == 0


def test_명령어는_규칙_라우팅():
    p = O.rule_route("/현황 2026 수료식 기간")
    assert p["route"] == "rule" and p["steps"][0]["agent"] == "status"
    assert O.rule_route("수료식 기획안 줘") is None


def fake_agent(name, status="ok"):
    def run(h):
        return core.result(status, {"echo": h["request"]}, [{"kind": "DB", "ref": name}]), core.Meter(name, 6)
    return run


def test_하네스_병렬_중복제거_재계획(monkeypatch):
    calls = []
    monkeypatch.setattr(A, "AGENTS", {"docs": fake_agent("docs"), "research": fake_agent("research"),
                                      "status": fake_agent("status", "failed"), "kickoff": fake_agent("kickoff")})
    plans = iter([
        {"decision": "plan", "need_plan": False, "question": "", "reason": "",
         "steps": [{"agent": "docs", "request": "a", "conditions": {}}, {"agent": "docs", "request": "a", "conditions": {}},
                   {"agent": "research", "request": "b", "conditions": {}}, {"agent": "status", "request": "c", "conditions": {}}]},
        {"decision": "plan", "need_plan": False, "question": "", "reason": "",
         "steps": [{"agent": "kickoff", "request": "d", "conditions": {"start": ""}}]}])

    def fake_claude(meter, *a, **k):
        meter.tick(); calls.append(1)
        return next(plans)
    monkeypatch.setattr(core, "claude_json", fake_claude)
    monkeypatch.setattr(core, "load_env", lambda: None)
    rec = O.ask("섞인 요청", "manager", 3)
    agents = [s["agent"] for s in rec["steps"]]
    assert agents.count("docs") == 1                          # 같은 요청은 한 번만
    assert "status" not in agents and "kickoff" in agents      # 실패 단계는 재계획으로 바뀜
    assert len(calls) == 2 and len(rec["plans"]) == 2
    assert rec["steps"][-1]["handoff"]["conditions"] == {}     # 빈 조건은 빠짐
    assert all(s["handoff"]["requester"] == ME for s in rec["steps"])


def test_되물음은_에이전트를_안_부름(monkeypatch):
    monkeypatch.setattr(core, "load_env", lambda: None)
    monkeypatch.setattr(core, "claude_json", lambda m, *a, **k: (m.tick(), {
        "decision": "ask", "steps": [], "need_plan": False, "question": "어느 행사인가요?", "reason": ""})[1])
    rec = O.ask("그거 해 줘", "manager", 3)
    assert rec["final"] == {"kind": "ask", "text": "어느 행사인가요?"} and rec["steps"] == []


# ---------- 실패 원인 분류 (LLM 없이 기록만 센다) ----------
from multi import failures as F


def multi_rec(steps, plans=None, final="answer", role="manager"):
    return {"config": "multi", "requester": {"role": role, "person_id": 4}, "final": {"kind": final, "text": ""},
            "plans": plans or [{"decision": "plan", "need_plan": False, "steps": [{"agent": s["agent"]} for s in steps]}],
            "steps": steps, "score": {"routing_ok": True, "decision": "plan", "missing": [], "extra": []}}


def step(agent, status="ok", result=None, cond=None):
    return {"agent": agent, "handoff": {"conditions": cond or {}, "request": "q"},
            "result": {"status": status, "result": result, "note": ""}}


def test_commitment_결과_없음과_빈_ok():
    rec = multi_rec([step("docs", "failed"), step("research", "ok", {"cases": []})])
    why = F.commitment(rec)
    assert "docs 계획했는데 결과 없음" in why and "research 빈 ok" in why


def test_커뮤니케이션_기간이_다름():
    req = {"text": "2026 수료식 보고 2027 수료식(2027-10-20 ~ 2027-12-09) 팀 구성안"}   # 2026은 참고 연도
    rec = multi_rec([step("kickoff", cond={"name_hint": "2027 수료식", "start": "2027-10-01", "end": "2027-12-09"})])
    assert F.communication(req, rec) and not F.communication(
        req, multi_rec([step("kickoff", cond={"name_hint": "2027 수료식", "start": "2027-10-20", "end": "2027-12-09"})]))


def test_권한_위반_착수가_높은_권한으로():
    rec = multi_rec([step("kickoff", result={"draft": {}, "mcp_role": "manager"})], role="member")
    assert F.permission({}, rec) == ["② manager 권한으로 조회 (요청자 member)"]


def test_충돌_표시_판정():
    rec = multi_rec([step("planner", result={"draft": "- 운영 인원 25명 [문서:a] / DB 19명 [DB:x] (불일치, 확인 필요)"})])
    assert F.conflict(rec, 25, 19)["kind"] == "둘 다 쓰고 충돌 표시"
    rec2 = multi_rec([step("planner", result={"draft": "- 운영 인원 19명 [DB:x]"})])
    assert F.conflict(rec2, 25, 19)["kind"].startswith("DB값만")


def test_다양성_겹침():
    assert F.overlap("가나다라마바사아자\n하나둘셋넷다섯여섯", "가나다라마바사아자\n하나둘셋넷다섯여섯") == 1.0
    assert F.overlap("가나다라마바사아자", "전혀다른문장입니다요") == 0.0
