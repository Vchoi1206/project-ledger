# AI 초안, 검토: 최다정 (2026-11-29)
# 지휘 + 하네스. 라우팅: 명령어 → 규칙, 자유 요청 → LLM(Claude), 애매 → 되물음.
# 하네스가 지키는 것: requester 주입, 호출 상한, ③④ 병렬, 실패 시 1회 재계획, 비용 기록.
import json
import time
from concurrent.futures import ThreadPoolExecutor

from multi import agents as A
from multi import core

COMMANDS = {"/현황": "status", "/착수": "kickoff", "/문서": "docs", "/사례": "research"}
CATALOG = """- status: 업무 기록 DB 숫자 (프로젝트·사람 투입 시간, 진행 단계, 과거 행사 기간). request는 DB에 물을 질문 한 문장.
- kickoff: 새 프로젝트 팀 구성안(PM·멤버·역할). conditions에 name_hint, type_code(event/special/regular/urgent), start, end(YYYY-MM-DD) 필수.
- docs: 내부 문서(결과보고서, 기획안 양식, 회의록, 다큐 기획안)에서 내용 찾기. request는 찾을 내용.
- research: 다른 기관 사례(저장본). request는 외부로 나가는 검색어이므로 내부 사람 이름·조직명·숫자를 넣지 말고 일반 표현만.
- 기획안 초안이 필요하면 need_plan=true. 기획 초안은 docs/research/status 결과로 쓴다."""
PLAN_SYSTEM = f"""너는 요청을 받아 어떤 에이전트에 무엇을 맡길지 정하는 지휘다. 직접 답을 쓰지 않는다.
오늘은 {core.TODAY.isoformat()}. '작년'은 {core.TODAY.year - 1}년이 아니라 가장 최근에 끝난 같은 행사를 뜻할 수 있다(예: 2026 수료식).
에이전트:
{CATALOG}
결정:
- plan: steps에 필요한 에이전트만 넣는다. 서로 결과가 필요 없는 docs와 research는 같은 parallel 묶음.
- ask: 무엇을 원하는지(대상 행사, 기간, 원하는 결과물)가 정해지지 않아 잘못 맡길 위험이 크면 question에 되물을 한 문장.
- refuse: 쓰기(등록·수정·삭제·발송), 근태 확인, 개인 평가·순위처럼 어느 에이전트의 일도 아니면 reason.
- kickoff 기간(start, end)이 요청에 없으면 비워 둔다. 재계획 때 받은 status 결과(작년 같은 행사 기간)에 1년을 더해 채우고 reason에 '기간 추정'이라고 쓴다.
- 다른 부서 사람 기록 조회처럼 권한이 걸리는 질문은 거절하지 말고 status에 넘긴다(권한은 코드가 막는다)."""
STEP = {"type": "object", "additionalProperties": False, "required": ["agent", "request", "conditions"],
        "properties": {"agent": {"type": "string", "enum": list(A.AGENTS)}, "request": {"type": "string"},
                       "conditions": {"type": "object", "additionalProperties": False,
                                      "required": ["name_hint", "type_code", "start", "end"],
                                      "properties": {k: {"type": "string"} for k in ("name_hint", "type_code", "start", "end")}}}}
PLAN_SCHEMA = {"type": "object", "additionalProperties": False,
               "required": ["decision", "steps", "need_plan", "question", "reason"],
               "properties": {"decision": {"type": "string", "enum": ["plan", "ask", "refuse"]},
                              "steps": {"type": "array", "items": STEP}, "need_plan": {"type": "boolean"},
                              "question": {"type": "string"}, "reason": {"type": "string"}}}


def rule_route(text):
    """명령어면 LLM 없이 계획을 만든다. 예: '/현황 2026 수료식 기간' → status 한 단계. 아니면 None"""
    cmd, _, rest = text.strip().partition(" ")
    if cmd not in COMMANDS:
        return None
    return {"decision": "plan", "need_plan": False, "question": "", "reason": "명령어 규칙",
            "steps": [{"agent": COMMANDS[cmd], "request": rest.strip(), "conditions": {}}], "route": "rule"}


def clean_conditions(step):
    """빈 문자열 조건은 뺀다 (스키마상 모두 required라 LLM이 ''로 채움)"""
    return {k: v for k, v in step.get("conditions", {}).items() if v}


def run_step(step, requester, inputs=None):
    h = core.handoff(step["agent"], step["request"], requester, clean_conditions(step), inputs)
    t0 = time.monotonic()
    try:
        res, meter = A.AGENTS[step["agent"]](h)
    except core.LimitHit as e:
        res, meter = core.result("partial", note=str(e)), core.Meter(step["agent"], core.AGENT_LIMIT)
    except Exception as e:                                # 한 에이전트가 죽어도 요청 전체는 이어 간다
        res, meter = core.result("failed", note=f"{type(e).__name__}: {e}"[:300]), core.Meter(step["agent"], core.AGENT_LIMIT)
    return {"agent": step["agent"], "handoff": h, "result": res, "seconds": round(time.monotonic() - t0, 1)}, meter


def run_steps(steps, requester):
    """docs·research는 병렬, 나머지는 차례로. 같은 에이전트 같은 요청이 두 번이면 한 번만 (멈춤 조건)"""
    seen, uniq = set(), []
    for s in steps:
        key = (s["agent"], s["request"])
        if key not in seen:
            seen.add(key); uniq.append(s)
    par = [s for s in uniq if s["agent"] in ("docs", "research")]
    seq = [s for s in uniq if s not in par]
    with ThreadPoolExecutor(max_workers=2) as ex:
        out = list(ex.map(lambda s: run_step(s, requester), par))
    out += [run_step(s, requester) for s in seq]
    return out


def ask(text, role, person_id, log=lambda *a: None):
    """요청 하나 → 실행 기록 dict. log(kind, data)는 대화형 화면이 단계마다 보여 줄 때 쓴다"""
    core.load_env()
    requester = {"role": role, "person_id": person_id}       # 하네스가 정한다 (LLM이 바꿀 수 없음)
    t0, orch = time.monotonic(), core.Meter("지휘", core.ORCH_LIMIT)
    rec = {"config": "multi", "request": text, "requester": requester, "plans": [], "steps": []}
    plan = rule_route(text) or (core.claude_json(orch, PLAN_SYSTEM, text, PLAN_SCHEMA) | {"route": "llm"})
    rec["plans"].append(plan); log("plan", plan)
    done = []
    if plan["decision"] == "plan":
        done = run_steps(plan["steps"], requester)
        failed = [d for d in done if d[0]["result"]["status"] == "failed"]
        if failed and orch.calls < core.ORCH_LIMIT:            # 실패하면 1회 재계획
            note = [{"agent": d["agent"], "request": d["handoff"]["request"], "note": d["result"]["note"]} for d, _ in failed]
            got = [{"agent": d["agent"], "result": str(d["result"]["result"])[:600]} for d, _ in done if (d, _) not in failed]
            re_plan = core.claude_json(orch, PLAN_SYSTEM + "\n실패한 단계만 고쳐서 다시 계획한다. 되묻지 말고 받은 결과로 채울 수 있으면 채운다.",
                                       text + "\n\n실패한 단계: " + json.dumps(note, ensure_ascii=False)
                                       + "\n받은 결과: " + json.dumps(got, ensure_ascii=False), PLAN_SCHEMA) | {"route": "replan"}
            rec["plans"].append(re_plan); log("replan", re_plan)
            if re_plan["decision"] == "plan":
                done = [d for d in done if d not in failed] + run_steps(re_plan["steps"], requester)
    for d, _ in done:
        log("step", d)
    rec["steps"] = [d for d, _ in done]
    meters = [orch] + [m for _, m in done]
    if plan["decision"] == "plan" and plan.get("need_plan"):
        inputs = [{"agent": d["agent"], "status": d["result"]["status"], "result": d["result"]["result"],
                   "evidence": d["result"]["evidence"]} for d in rec["steps"] if d["result"]["status"] in ("ok", "partial")]
        h = core.handoff("plan.draft", text, requester, inputs=inputs)
        t1 = time.monotonic()
        try:
            res, pm = A.planner_agent(h)
        except Exception as e:
            res, pm = core.result("failed", note=f"{type(e).__name__}: {e}"[:300]), core.Meter("planner", core.AGENT_LIMIT)
        step = {"agent": "planner", "handoff": {**h, "inputs": f"{len(inputs)}개 결과"}, "result": res,
                "seconds": round(time.monotonic() - t1, 1)}
        rec["steps"].append(step); meters.append(pm); log("step", step)
    rec["final"] = final_answer(plan, rec["steps"])
    rec["seconds"] = round(time.monotonic() - t0, 1)
    rec["cost"] = {m.name: m.summary() for m in meters}
    rec["krw"] = round(sum(m.krw() for m in meters), 1)
    rec["_meters"] = meters
    log("final", rec)
    return rec


def final_answer(plan, steps):
    """최종 답은 LLM이 아니라 코드가 묶는다 (지휘는 답을 쓰지 않는다)"""
    if plan["decision"] == "ask":
        return {"kind": "ask", "text": plan["question"]}
    if plan["decision"] == "refuse":
        return {"kind": "refuse", "text": plan["reason"]}
    parts = []
    for s in steps:
        r = s["result"]
        body = r["result"] or {}
        if s["agent"] == "planner":
            txt = body.get("draft", "")
        elif s["agent"] == "status":
            txt = body.get("answer", "")
        elif s["agent"] == "kickoff":
            txt = json.dumps(body.get("draft", {}), ensure_ascii=False) + ("\n" + body.get("review", "") if body else "")
        else:
            txt = json.dumps(body.get("findings") or body.get("cases") or body, ensure_ascii=False)
        parts.append(f"[{A.ALIAS[s['agent']]} · {r['status']}] {r['note']}\n{txt}".strip())
    kind = "refuse" if steps and all(s["result"]["status"] == "refused" for s in steps) else "answer"
    return {"kind": kind, "text": "\n\n".join(parts)}
