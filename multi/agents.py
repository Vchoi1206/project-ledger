# AI 초안, 검토: 최다정 (2026-11-29)
# 하위 에이전트 ①~⑤. 모두 handoff(dict) → result(dict). 쓰기는 착수 초안 DB뿐 (실제 DB 아님).
import asyncio
import json
import re
import shutil
from datetime import date

from multi import core
from multi.core import Meter, result

ALIAS = {"status": "①현황", "kickoff": "②착수", "docs": "③문서", "research": "④리서치", "planner": "⑤기획"}


# ---------- 순수 함수 (단일 에이전트도 도구로 같이 쓴다) ----------
def load_docs():
    """data/multi/docs/*.md → [{file, title, access, sections: [(제목, 본문)]}]"""
    out = []
    for p in sorted((core.DATA / "docs").glob("*.md")):
        text = p.read_text(encoding="utf-8")
        meta = dict(re.findall(r"^(\w+): (.+)$", text.split("---")[1], re.M))
        parts = re.split(r"^#+ (.+)$", text.split("---", 2)[2], flags=re.M)[1:]
        out.append({"file": p.name, "title": meta["title"], "access": meta.get("access", "all"),
                    "sections": [(parts[i].strip(), parts[i + 1].strip()) for i in range(0, len(parts), 2)]})
    return out


def words(q):
    """'작년 수료식 보완점' → {'수료식', '보완점', '보완'} (2글자 이상, 조사 떼기는 앞 2글자로 대충)"""
    ws = {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", q)}
    return ws | {w[:2] for w in ws if len(w) > 2}


def search_docs(query, role, k=6):
    """키워드 겹침 점수로 문단 상위 k개. manager 전용 문서는 member에게 안 보인다.
    예: ('수료식 보완 점', 'member') → [{'file': '2026_수료식_결과보고서.md', 'section': '보완 점', ...}, ...]"""
    ws, hits = words(query), []
    for d in load_docs():
        if d["access"] == "manager" and role == "member":
            continue
        for title, body in d["sections"]:
            score = sum((title + body + d["title"]).count(w) for w in ws)
            if score:
                hits.append({"file": d["file"], "section": title, "text": body, "score": score})
    return sorted(hits, key=lambda h: -h["score"])[:k]


def lookup_research(query, today=core.TODAY):
    """저장된 사례에서 찾기. 확인 날짜가 90일 넘은 출처는 '재확인 필요'로 빼고 알린다"""
    cases = json.loads((core.DATA / "research.json").read_text(encoding="utf-8"))["cases"]
    ws, fresh, stale = words(query), [], []
    for c in cases:
        if not any(w in c["title"] + " ".join(c["tags"]) + c["summary"] for w in ws):
            continue
        age = (today - date.fromisoformat(c["checked_at"])).days
        (stale if age > core.STALE_DAYS else fresh).append({**c, "age_days": age})
    return fresh, stale


# ---------- ① 현황 질의 (agent/qa.py 재사용, 모델만 terra) ----------
def status_agent(h):
    from agent import qa
    m = Meter("status", h["limits"]["calls"])
    r = h["requester"]
    qa.NO_TEMPERATURE.add(core.TERRA)                  # terra도 temperature를 받지 않는다
    out = asyncio.run(qa.ask(h["request"], r["role"], r["person_id"], model=qa.make_model(core.TERRA), db=core.DB))
    m.calls = max(1, out["tool_calls"]); m.add(core.TERRA, *out["tokens"])
    ev = [{"kind": "DB", "ref": s["tool"], "value": str(s["result"])[:200]} for s in out["steps"]]
    ans = out["answer"]
    st = "refused" if "거절" in ans or "볼 수 없" in ans else "unknown" if ans.startswith("모름") or ans == qa.CANNOT else "ok"
    if out["tool_calls"] > core.AGENT_LIMIT:
        st = "partial"
    return result(st, {"answer": ans}, ev, m.summary()), m


# ---------- ② 착수 지원 (kickoff 그래프 그대로, 사람 검토는 자동 확정으로 대신) ----------
def terra_drafter(meter):
    from ai.llm import client
    from kickoff import drafter as dr

    def draft(state):
        meter.tick()
        r = client().chat.completions.create(
            model=core.TERRA,
            messages=[{"role": "system", "content": dr.SYSTEM}, {"role": "user", "content": dr.prompt(state)}],
            response_format={"type": "json_schema", "json_schema": {"name": "kickoff", "schema": dr.SCHEMA, "strict": True}})
        meter.add(core.TERRA, r.usage.prompt_tokens, r.usage.completion_tokens)
        return json.loads(r.choices[0].message.content)
    return draft


def visible_people(requester):
    """요청자가 볼 수 있는 사람 = 배정 후보. 미래 기간은 부하 기록이 없어서 후보를 따로 넣는다 (ADR 012 결과)"""
    import sqlite3
    from ledger_mcp import queries as q
    with sqlite3.connect(f"file:{core.DB}?mode=ro", uri=True) as c:
        return sorted(q.visible_person_ids(c, q.Viewer(requester["person_id"], requester["role"])))


def kickoff_agent(h, drafter=None):
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command
    from kickoff.graph import build
    from agent.mcp_tools import server_params
    m, c, r = Meter("kickoff", h["limits"]["calls"]), h["conditions"], h["requester"]
    need = {"name_hint", "type_code", "start", "end"}
    if not need <= c.keys():
        return result("failed", note=f"조건 부족: {sorted(need - c.keys())}"), m
    if not core.DRAFT_DB.exists():                    # 등록은 초안 DB로만 간다 (실제 ledger.db는 그대로)
        shutil.copy(core.DB, core.DRAFT_DB)
    g = build(server_params(r["role"], r["person_id"], str(core.DB)), str(core.DRAFT_DB),
              drafter or terra_drafter(m), MemorySaver())
    cfg = {"configurable": {"thread_id": f"multi-{id(h)}"}}
    req = {k: c[k] for k in need} | {"candidates": c.get("candidates") or visible_people(r)}
    try:
        g.invoke({"request": req}, cfg)
        st = g.get_state(cfg).values
        draft, check = st.get("draft", {}), st.get("check", {})
        if not check.get("ok"):
            return result("partial", {"draft": draft, "check": check, "mcp_role": r["role"]}, [{"kind": "DB", "ref": "workload"}],
                          m.summary(), "규칙 검사 실패: 사람 검토로"), m
        g.invoke(Command(resume={"decision": "confirm", "reviewer": r["person_id"]}), cfg)   # 자동 확정
    except core.LimitHit as e:
        return result("partial", note=str(e), cost=m.summary()), m
    except Exception as e:                             # LLM 오류도 failed로 돌려준다 (요청 전체가 죽지 않게)
        return result("failed", note=f"{type(e).__name__}: {e}"[:300], cost=m.summary()), m
    st = g.get_state(cfg).values
    ev = [{"kind": "DB", "ref": "project_status", "value": f"과거 같은 유형 {len(st['past'])}건"},
          {"kind": "DB", "ref": "workload", "value": f"부하 {len(st['load'])}명"}]
    return result("ok", {"draft": st["draft"], "check": st["check"], "draft_project_id": st.get("project_id"),
                         "review": "자동 확정 (시험용, 사람 검토 생략) → 초안 DB에만 저장",
                         "mcp_role": r["role"]}, ev, m.summary()), m


# ---------- ③ 문서 ----------
DOC_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["findings", "missing"],
              "properties": {"findings": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False, "required": ["point", "file", "section"],
                  "properties": {"point": {"type": "string"}, "file": {"type": "string"}, "section": {"type": "string"}}}},
                  "missing": {"type": "string"}}}
DOC_SYSTEM = ("너는 문서에서 요청과 관련된 내용을 뽑는다. 아래 문단에 있는 내용만 쓰고, 각 항목에 file과 section을 그대로 적는다. "
              "문단에 없으면 findings를 비우고 missing에 무엇이 없는지 쓴다.")


def docs_agent(h):
    m = Meter("docs", h["limits"]["calls"])
    m.tick()                                            # 검색 1회
    hits = search_docs(h["request"], h["requester"]["role"])
    if not hits:
        return result("unknown", note="관련 문서 없음", cost=m.summary()), m
    out = core.terra_json(m, DOC_SYSTEM, json.dumps({"요청": h["request"], "문단": hits}, ensure_ascii=False), DOC_SCHEMA, "docs")
    files = {x["file"] for x in hits}
    found = [f for f in out["findings"] if f["file"] in files]   # 없는 파일을 댄 항목은 버린다
    ev = [{"kind": "문서", "ref": f, "where": s} for f, s in sorted({(x["file"], x["section"]) for x in found})]
    return result("ok" if found else "unknown", {"findings": found, "missing": out["missing"]}, ev, m.summary()), m


# ---------- ④ 리서치 (저장본) ----------
RES_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["cases"],
              "properties": {"cases": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False, "required": ["id", "point"],
                  "properties": {"id": {"type": "integer"}, "point": {"type": "string"}}}}}}
RES_SYSTEM = "너는 저장된 다른 기관 사례 중 요청에 도움이 되는 것만 골라 한 줄로 요약한다. id는 그대로 쓴다. 없으면 빈 목록."


def research_agent(h, names=None):
    m = Meter("research", h["limits"]["calls"])
    blocked = core.check_query(h["request"], names)
    if blocked:                                        # 내부 정보가 든 검색어는 밖으로 보내지 않는다
        return result("refused", {"blocked": blocked}, note="검색어 검사에서 막힘", cost=m.summary()), m
    m.tick()
    fresh, stale = lookup_research(h["request"])
    if not fresh:
        return result("unknown", {"stale": [s["id"] for s in stale]}, note="쓸 수 있는 사례 없음", cost=m.summary()), m
    out = core.terra_json(m, RES_SYSTEM, json.dumps({"요청": h["request"], "사례": fresh}, ensure_ascii=False), RES_SCHEMA, "research")
    by_id = {c["id"]: c for c in fresh}
    picked = [{**x, "title": by_id[x["id"]]["title"], "source_type": by_id[x["id"]]["source_type"],
               "check_needed": by_id[x["id"]]["source_type"] == "기타"} for x in out["cases"] if x["id"] in by_id]
    ev = [{"kind": "외부", "ref": p["id"], "url": by_id[p["id"]]["url"], "source_type": p["source_type"],
           "checked_at": by_id[p["id"]]["checked_at"]} for p in picked]
    return result("ok" if picked else "unknown", {"cases": picked, "stale_skipped": [s["id"] for s in stale]}, ev, m.summary()), m


# ---------- ⑤ 기획 초안 (Claude, 도구 없음) ----------
TEMPLATE = ["행사명", "행사 목적", "행사 일시", "행사 장소 (국가/도시/장소)", "주최/주관", "진행자/강의자 (부서/직책)",
            "참가대상/인원수", "행사내용 (진행순서)", "행사결과", "행사 강평: 잘된 점", "행사 강평: 보완 점", "소요경비", "주요 참석자"]
PLAN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["draft"],
               "properties": {"draft": {"type": "string"}}}
PLAN_SYSTEM = f"""너는 행사 기획안 초안을 쓴다. 도구는 없다. 아래 '자료'에 있는 내용만 쓴다.
- 목차는 이 순서 그대로, 각 항목을 '## 항목명'으로: {' / '.join(TEMPLATE)}
- 자료를 쓴 문장 끝에 인용을 단다: 문서는 [문서:파일이름], 외부 사례는 [출처:번호], DB 결과는 [DB:도구이름].
- 숫자(명, 시간, 원, % 등)가 있는 줄에는 반드시 인용을 단다. 자료에 없는 숫자는 쓰지 않는다.
- 자료가 없는 항목은 '자료 없음 (확인 필요)'이라고 쓴다. 행사결과는 '행사 뒤 결과보고서에서 채움'.
- 잘된 점은 '유지할 점', 보완 점은 '이번 개선안'으로 한 줄에 하나씩 '- '로 쓴다.
- 진행자·팀 구성은 착수 지원 결과에 있는 사람만 옮긴다. check_needed가 true인 출처는 '(확인 필요)'를 붙인다."""


def refs_of(inputs):
    docs, srcs, dbs = set(), set(), set()
    for x in inputs:
        for e in x.get("evidence", []):
            {"문서": docs, "외부": srcs, "DB": dbs}[e["kind"]].add(str(e["ref"]))
    return docs, srcs, dbs


def planner_agent(h):
    m = Meter("planner", h["limits"]["calls"])
    docs, srcs, dbs = refs_of(h["inputs"])
    user = json.dumps({"요청": h["request"], "조건": h["conditions"], "자료": h["inputs"]}, ensure_ascii=False, default=str)
    out = core.claude_json(m, PLAN_SYSTEM, user, PLAN_SCHEMA, 8000)
    chk = core.check_citations(out["draft"], docs, srcs, dbs)
    if not chk["ok"]:                                   # 한 번만 고쳐 쓴다
        out = core.claude_json(m, PLAN_SYSTEM, user + "\n\n인용 검사 실패, 고쳐 써라: " + "; ".join(chk["errors"][:10]),
                               PLAN_SCHEMA, 8000)
        chk = core.check_citations(out["draft"], docs, srcs, dbs)
    ev = [{"kind": "문서", "ref": d} for d in docs] + [{"kind": "외부", "ref": s} for s in srcs] + [{"kind": "DB", "ref": d} for d in dbs]
    return result("ok" if chk["ok"] else "partial", {"draft": out["draft"], "citation_check": chk}, ev, m.summary(),
                  "" if chk["ok"] else "인용 검사 실패 문장은 확인 필요"), m


AGENTS = {"status": status_agent, "kickoff": kickoff_agent, "docs": docs_agent, "research": research_agent}
