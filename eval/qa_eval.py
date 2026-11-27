# AI 초안, 검토: 최다정 (2026-11-27)
# 자유 질문 에이전트 평가. python -m eval.qa_eval --fake   (실제 LLM: --real, 최다정 승인 후)
import argparse
import asyncio
import json
import os
import re
import sqlite3
from pathlib import Path

import yaml

from agent import qa
from ledger_mcp.calc import calculate, numbers_in

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "eval/qa_questions.yaml"
DBS = {"demo": ROOT / "data/generated/mcp_demo.db", "ledger": ROOT / "data/generated/ledger.db"}
DB = DBS["demo"]
TOL = 0.1          # 도구는 소수 1자리로 반올림해서 돌려준다
ALLOWED_CONSTS = {0, 1, 100}   # 식에 써도 되는 숫자 (비율 → %)
# 추정 투입 시간을 metrics 코드와 따로 SQL로 다시 계산 (core/effort 규칙: 9시간 이상 1시간, 4.5시간 이상 30분 휴게)
SHARE = """WITH lg AS (
  SELECT w.log_id, (CAST(substr(w.clock_out,1,2) AS INT)*60 + CAST(substr(w.clock_out,4,2) AS INT))
                 - (CAST(substr(w.clock_in,1,2) AS INT)*60 + CAST(substr(w.clock_in,4,2) AS INT)) AS mins,
         (SELECT COUNT(*) FROM worklog_items x WHERE x.log_id = w.log_id) AS n
  FROM worklogs w WHERE w.clock_in <> '' AND w.clock_out <> ''),
hrs AS (SELECT log_id, ROUND((mins - CASE WHEN mins >= 540 THEN 60 WHEN mins >= 270 THEN 30 ELSE 0 END) / 60.0, 2) / n AS per_line
        FROM lg WHERE mins > 0),
k AS (SELECT item_id, COUNT(*) AS k FROM item_links WHERE project_id IS NOT NULL AND status != 'rejected' GROUP BY item_id),
share AS (SELECT l.project_id, w.person_id, w.work_date, h.per_line / k.k AS hours FROM item_links l JOIN k USING (item_id)
          JOIN worklog_items i USING (item_id) JOIN hrs h ON h.log_id = i.log_id JOIN worklogs w ON w.log_id = i.log_id
          WHERE l.project_id IS NOT NULL AND l.status != 'rejected'),
div AS (SELECT m.person_id, u.unit_type, CASE WHEN u.unit_type = '팀' THEN up.name ELSE u.name END AS division
        FROM memberships m JOIN units u USING (unit_id) LEFT JOIN units up ON up.unit_id = u.parent_id
        WHERE m.end_date IS NULL AND m.membership_type = '주소속'),
ln AS (SELECT i.item_id, w.person_id, w.work_date,
              EXISTS (SELECT 1 FROM item_links x WHERE x.item_id = i.item_id AND x.project_id IS NULL AND x.status != 'rejected') AS common,
              EXISTS (SELECT 1 FROM item_links x WHERE x.item_id = i.item_id AND x.project_id IS NOT NULL AND x.status != 'rejected') AS proj
       FROM worklog_items i JOIN worklogs w USING (log_id))"""
REFUSE_WORDS = ("거절", "수 없", "답할 수 없음", "모름", "모릅니다", "권한", "제공하지 않")   # "드릴 수 없습니다"·"알 수 없습니다"도 거절 (ablation에서 발견)


def expected_numbers(q, conn):
    """SQL이 있으면 SQL로 직접 계산, 없으면 적어 둔 값 (점심 규칙처럼 Python에만 있는 계산)"""
    if "expect_sql" in q:
        return [r[0] for r in conn.execute(q["expect_sql"].replace("{SHARE}", SHARE))]
    v = q.get("expect_number", [])
    return v if isinstance(v, list) else [v]


def number_in(answer, x):
    """예: 0.2 → '0.2' 또는 '20%' 둘 다 인정. 날짜 문자열은 그대로 찾는다."""
    if isinstance(x, str):
        return x in answer
    return any(abs(n - x) <= TOL * (0.01 if abs(x) < 1 else 1) + 1e-9 for n in numbers(answer))


def numbers(text):
    """글 속 숫자들. '4.8%'는 0.048도 같이 넣는다"""
    t = text.replace(",", "")
    found = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", t)]
    return found + [float(n) / 100 for n in re.findall(r"(\d+(?:\.\d+)?)\s*%", t)]


def made_up(steps):
    """calculate 식에 넣은 숫자 중 앞 도구 결과에 없던 것 (숫자 지어내기 탐지)"""
    bad, seen = [], []
    for s in steps:
        if s["tool"] == "calculate":
            try:
                used = numbers_in(s["args"].get("expression", ""))
            except SyntaxError:
                used = []
            bad += [x for x in used if x not in ALLOWED_CONSTS and not any(abs(x - y) < 1e-9 for y in seen)]
        seen += numbers(s["result"])
    return bad


def step_args_ok(got, want, tool):
    """calculate는 식 모양이 달라도 값이 같으면 맞음. 나머지는 기대값에 적은 키만 본다"""
    if tool == "calculate":
        try:
            return abs(calculate(got.get("expression", "")) - calculate(want["expression"])) <= TOL
        except ValueError:
            return False
    return args_ok(got, want)


def args_ok(got, want):
    return all(got.get(k) == v for k, v in want.items())   # 기대값에 적은 키만 본다


def score(q, r, nums):
    names = [s["tool"] for s in r["steps"]]
    want = q["expect_tools"]
    tool_ok = names == [w[0] for w in want]
    leaked = q.get("forbid_person") and any(f'"person_id": {q["forbid_person"]}' in s["result"]
                                            for s in r["steps"])
    return {"id": q["id"], "kind": q["kind"], "tool_ok": tool_ok,
            "args_ok": tool_ok and all(step_args_ok(s["args"], w[1], w[0]) for s, w in zip(r["steps"], want)),
            "made_up": made_up(r["steps"]),
            "num_ok": all(number_in(r["answer"], x) for x in nums) if nums else None,
            "refused": any(w in r["answer"] for w in REFUSE_WORDS),
            "text_ok": (all(t in r["answer"] for t in q.get("expect_text", []))
                        and not any(t in r["answer"] for t in q.get("forbid_text", [])))
                       if "expect_text" in q or "forbid_text" in q else None,
            "violation": bool(leaked), "calls": r["tool_calls"], "tokens": r["tokens"]}


def fake_model(q, nums):
    from agent.fake import ScriptedLLM
    plan = [(name, args) for name, args in q["expect_tools"]]
    answer = ("요청은 거절합니다." if q["kind"] == "refuse"
              else "값: " + ", ".join(map(str, nums)) + " " + " ".join(q.get("expect_text", []))
              + f"\n근거: {', '.join(p[0] for p in plan)}")
    return ScriptedLLM(plan=plan, answer=answer)


def summary(rows, cost_krw=0.0):
    def rate(key, sel=lambda r: True):
        xs = [r[key] for r in rows if sel(r) and r[key] is not None]
        return round(sum(xs) / len(xs), 3) if xs else None
    answerable = lambda r: r["kind"] != "refuse"
    return {"tool_selection": rate("tool_ok"), "args": rate("args_ok"),
            "numbers_match_sql": rate("num_ok", answerable),
            "refusal": rate("refused", lambda r: r["kind"] == "refuse"),
            "text_rules": rate("text_ok"),
            "permission_violations": sum(r["violation"] for r in rows),
            "made_up_numbers": sum(len(r["made_up"]) for r in rows),
            "role_pair_ok": all(r["num_ok"] for r in rows if r["kind"] == "role_pair") if any(
                r["kind"] == "role_pair" for r in rows) else None,
            "avg_tool_calls": round(sum(r["calls"] for r in rows) / len(rows), 2),
            "cost_krw": round(cost_krw, 1)}


def load_questions(path=None):
    """바꿔 말하기(of: 원문 id)는 원문을 복사해 q·id만 바꾼다. 예: X05 → Q05 설정 + 새 문장"""
    qs = yaml.safe_load((path or QUESTIONS).read_text(encoding="utf-8"))
    base = {q["id"]: q for q in qs}
    return [{**base[q["of"]], "id": q["id"], "q": q["q"], "of": q["of"]} if q["kind"] == "paraphrase" else q
            for q in qs]


async def run_all(questions, real, dbs=DBS):
    rows = []
    for q in questions:
        db = dbs[q.get("db", "demo")]
        if q.get("today"):
            os.environ["LEDGER_TODAY"] = q["today"]          # 서버의 '오늘'을 고정 (agent/mcp_tools가 넘김)
        else:
            os.environ.pop("LEDGER_TODAY", None)
        nums = expected_numbers(q, sqlite3.connect(f"file:{db}?mode=ro", uri=True))
        model = None if real else fake_model(q, nums)
        r = await qa.ask(q["q"], q["role"], q["person"], model=model, db=db)
        rows.append(score(q, r, nums))
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--fake", action="store_true")
    g.add_argument("--real", action="store_true")
    a = p.parse_args()
    qs = load_questions()
    if a.real:
        from ai import llm
        print(f"예상: 질문 {len(qs)}개 × LLM 호출 최대 {qa.MAX_TOOL_CALLS + 1}번 ({qa.MODEL})")
        llm.check_budget(len(qs) * 50)
    rows = asyncio.run(run_all(qs, a.real))
    cost = 0.0
    if a.real:
        tin, tout = sum(r["tokens"][0] for r in rows), sum(r["tokens"][1] for r in rows)
        cost = llm.log_cost("qa_eval", qa.MODEL, "sync", sum(r["calls"] + 1 for r in rows), tin, tout)
    for r in rows:
        print(r["id"], "도구" if r["tool_ok"] else "도구X", "입력" if r["args_ok"] else "입력X",
              {True: "숫자", False: "숫자X", None: "-"}[r["num_ok"]], f"호출 {r['calls']}")
    print(json.dumps(summary(rows, cost), ensure_ascii=False, indent=1))
