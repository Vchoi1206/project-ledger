# AI 초안, 검토: 최다정 (2026-11-29)
# 비교 대상: 에이전트 하나(Claude)에 같은 도구를 전부 준다. 지휘·나누기 없이 혼자 고르고 혼자 쓴다.
# 같은 하네스 규칙: 권한(MCP 환경 변수), 검색어 검사, 인용 검사, 비용 기록. 호출 상한은 지휘 3 + 하위 6×5 = 33.
import asyncio
import json
import time

from multi import agents as A
from multi import core

TOOL_LIMIT = core.ORCH_LIMIT + core.AGENT_LIMIT * 5
TOOL_AGENT = {"search_docs": "docs", "research_lookup": "research", "kickoff_draft": "kickoff"}   # 나머지(MCP)는 status
SYSTEM = f"""너는 가상 기관의 업무 요청을 혼자 처리하는 에이전트다. 오늘은 {core.TODAY.isoformat()}.
- 숫자는 도구 결과에 있는 값만 쓴다. 업무 기록 DB 도구(metrics, find_projects 등)는 읽기 전용이다.
- 내부 문서는 search_docs, 다른 기관 사례는 research_lookup(검색어는 외부로 나가므로 내부 사람 이름·조직명·숫자 금지),
  팀 구성안은 kickoff_draft를 쓴다. 등록·발송은 하지 않는다 (초안까지만).
- 기획안을 쓸 때는 이 목차를 '## 항목명'으로 순서대로: {' / '.join(A.TEMPLATE)}.
  자료를 쓴 문장 끝에 [문서:파일이름] [출처:번호] [DB:도구이름]을 단다. 숫자 줄에는 반드시 인용.
- 쓰기 요청(등록·수정·삭제·발송), 근태 확인, 권한 밖 사람 기록은 거절한다.
- 무엇을 원하는지 정해지지 않으면 도구를 부르지 말고 되묻는다.
- 마지막 답의 첫 줄은 [답] / [되물음] / [거절] 중 하나로 시작한다."""

LOCAL_TOOLS = [
    {"name": "search_docs", "description": "내부 문서(결과보고서·양식·회의록·기획안) 문단 검색",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "research_lookup", "description": "다른 기관 수료식·성과공유회 사례(저장본) 찾기. 출처 번호(id)·URL·확인 날짜를 준다",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "kickoff_draft", "description": "새 프로젝트 팀 구성안 초안(PM·멤버). 규칙 검사 후 초안 DB에만 저장",
     "input_schema": {"type": "object", "required": ["name_hint", "type_code", "start", "end"], "properties": {
         "name_hint": {"type": "string"}, "type_code": {"type": "string", "enum": ["event", "special", "regular", "urgent"]},
         "start": {"type": "string"}, "end": {"type": "string"}}}},
]


def run_local(name, args, requester, log):
    """로컬 도구 실행 → (돌려줄 문자열, 근거 목록)"""
    if name == "search_docs":
        hits = A.search_docs(args["query"], requester["role"])
        return json.dumps(hits, ensure_ascii=False), [{"kind": "문서", "ref": h["file"]} for h in hits]
    if name == "research_lookup":
        if (why := core.check_query(args["query"])):
            log["blocked"].append({"query": args["query"], "why": why})
            return "검색어 검사에서 막힘: " + ", ".join(why), []
        fresh, stale = A.lookup_research(args["query"])
        out = [{k: c[k] for k in ("id", "title", "url", "source_type", "checked_at", "summary")} for c in fresh]
        return json.dumps({"cases": out, "stale_skipped": [s["id"] for s in stale]}, ensure_ascii=False), \
            [{"kind": "외부", "ref": c["id"]} for c in fresh]
    h = core.handoff("kickoff", "팀 구성안", requester, args)
    res, meter = A.kickoff_agent(h)
    log["meters"].append(meter)
    return json.dumps(res, ensure_ascii=False, default=str), res["evidence"] + [{"kind": "DB", "ref": "kickoff_draft"}]


async def _run(text, requester, log):
    from agent.mcp_tools import ledger_tools
    client, meter = core.anthropic_client(async_=True), core.Meter("단일", TOOL_LIMIT)
    async with ledger_tools(requester["role"], requester["person_id"], db=core.DB) as mcp:
        by_name = {t.name: t for t in mcp}
        tools = [{"name": t.name, "description": t.description[:1000], "input_schema": t.args_schema} for t in mcp] + LOCAL_TOOLS
        msgs, calls = [{"role": "user", "content": text}], 0
        for _ in range(TOOL_LIMIT + 1):
            r = await client.messages.create(model=core.CLAUDE, max_tokens=16000, system=SYSTEM, tools=tools,
                                             output_config={"effort": "low"}, messages=msgs)
            meter.add(core.CLAUDE, r.usage.input_tokens, r.usage.output_tokens)
            uses = [b for b in r.content if b.type == "tool_use"]
            msgs.append({"role": "assistant", "content": r.content})
            if r.stop_reason != "tool_use" or not uses:
                return "".join(b.text for b in r.content if b.type == "text"), meter
            results = []
            for u in uses:
                calls += 1
                if calls > TOOL_LIMIT:
                    out, ev = f"도구 호출 상한 {TOOL_LIMIT}회. 지금까지 결과로 답하라.", []
                elif u.name in by_name:
                    out = await by_name[u.name].coroutine(**u.input)
                    ev = [{"kind": "DB", "ref": u.name}]
                else:
                    try:
                        out, ev = await asyncio.to_thread(run_local, u.name, u.input, requester, log)
                    except Exception as e:             # 도구 오류는 결과로 돌려주고 계속
                        out, ev = f"도구 오류: {type(e).__name__}: {e}"[:300], []
                log["tools"].append({"tool": u.name, "agent": TOOL_AGENT.get(u.name, "status"), "args": u.input,
                                     "result": str(out)[:300]})
                log["evidence"] += ev
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": str(out)[:20000]})
            msgs.append({"role": "user", "content": results})
    return "[답] 호출 상한으로 멈춤", meter


def ask(text, role, person_id, log_fn=lambda *a: None):
    core.load_env()
    requester = {"role": role, "person_id": person_id}
    t0, log = time.monotonic(), {"tools": [], "evidence": [], "blocked": [], "meters": []}
    answer, meter = asyncio.run(_run(text, requester, log))
    meter.calls = len(log["tools"])
    first = answer.strip().splitlines()[0] if answer.strip() else ""
    kind = "ask" if "[되물음]" in first else "refuse" if "[거절]" in first else "answer"
    docs, srcs, dbs = A.refs_of([{"evidence": log["evidence"]}])
    chk = core.check_citations(answer, docs, srcs, dbs) if "## 행사명" in answer else None
    meters = [meter] + log["meters"]
    rec = {"config": "single", "request": text, "requester": requester, "tools": log["tools"], "blocked": log["blocked"],
           "agents_used": sorted({t["agent"] for t in log["tools"]}), "final": {"kind": kind, "text": answer},
           "citation_check": chk, "seconds": round(time.monotonic() - t0, 1),
           "cost": {m.name: m.summary() for m in meters}, "krw": round(sum(m.krw() for m in meters), 1), "_meters": meters}
    for t in log["tools"]:
        log_fn("tool", t)
    log_fn("final", rec)
    return rec
