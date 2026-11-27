# AI 초안, 검토: 최다정 (2026-11-27)
# 비교 2: 매칭 워크플로우. python -m eval.ablation_match --pilot | --real   (실제 LLM: 최다정 승인 후)
# a 규칙 → 후보 거르기 → LLM / b 후보 거르기 → LLM (규칙 없음) / c 에이전트가 도구로 후보를 찾아 판정
# 같은 표본: 검수 라벨 45줄(본문이 지금 생성기와 같은 줄만) + 무작위 15줄. a·b 3번, c 1번 반복 (최다정 결정)
import argparse
import json
import random
import time
from pathlib import Path

from ai import llm
from ai.context import World
from ai.judge import SCHEMA, SYSTEM, build_messages, request_body, validate
from core.rules import STAGES, Matcher
from eval.evaluate import load
from eval.gold import load_gold

OUT = Path(__file__).parent / "results"
TRACE = OUT / "ablation_match_trace.jsonl"
MODEL = "gpt-6.2-sol"
REPS = {"a": 3, "b": 3, "c": 1}
N_RANDOM = 15


def sample():
    """검수 줄 우선. 검수 줄은 (log_id, line_no)로 지금 생성기 줄을 찾고 본문이 같을 때만 쓴다 (정답 = 사람 라벨)"""
    data, rows = load()
    by_key = {(a["log_id"], a["line_no"]): a for a in data["answers"]}
    logs = {lid: (p, d) for lid, p, d, _ in data["logs"]}
    from datetime import date
    picked, dropped = [], 0
    for g in load_gold():
        a = by_key.get((int(g["log_id"]), int(g["line_no"])))
        if not a or a["line_text"] != g["line_text"]:
            dropped += 1
            continue
        p, d = logs[a["log_id"]]
        picked.append(a | {"person_id": p, "date": date.fromisoformat(d), "gold": g["gold"], "src": "검수"})
    keys = {(r["log_id"], r["line_no"]) for r in picked}
    rest = [r for r in rows if (r["log_id"], r["line_no"]) not in keys]
    picked += [r | {"src": "무작위"} for r in random.Random(7).sample(rest, N_RANDOM)]
    return data, picked, dropped


def llm_judge(w, r, model=MODEL):
    """한 줄 판정 (동기). 후보가 없으면 부르지 않고 빈 결과"""
    cands = w.candidates(r["date"], r["person_id"])
    if not cands:
        return frozenset(), (0, 0), 0
    body = request_body(model, build_messages(r["line_text"], r["date"].isoformat(), cands,
                                              w.member_of(r["person_id"], r["date"])))
    text, tin, tout = llm.run_sync({"0": body})["0"]
    if text is None:   # 호출 자체가 실패: 틀린 답으로 세지 않고 다음 실행에서 다시
        raise RuntimeError("LLM 호출 실패")
    res, _ = validate(text, [c["id"] for c in cands])
    return (frozenset(res["project_ids"]) if res else None), (tin, tout), 1


def way_a(w, m, r):
    x = m.match(r["line_text"], r["date"], r["person_id"])
    if x.project_ids is not None:   # 규칙이 정했으면 LLM 안 부름
        return frozenset(x.project_ids), (0, 0), 0
    return llm_judge(w, r)


def way_b(w, m, r):
    return llm_judge(w, r)


def way_c(w, m, r):
    """에이전트: 후보 찾기·이름 찾기 도구를 스스로 불러 판정, 마지막 답은 JSON (judge.validate로 검사)"""
    import asyncio
    from langchain_core.tools import tool
    from langgraph.prebuilt import create_react_agent
    from agent import qa

    @tool
    def find_candidates(work_date: str, person_id: int) -> str:
        """그날 진행 중(종료 후 3주 포함)이고 작성자가 명단에 있는 프로젝트 목록"""
        from datetime import date
        return json.dumps(w.candidates(date.fromisoformat(work_date), person_id), ensure_ascii=False)

    @tool
    def search_projects(text: str) -> str:
        """이름에 text가 들어간 프로젝트 (공백 무시, 최대 20개)"""
        t = text.replace(" ", "")
        hits = [c for c in w.all_candidates() if t in c["name"].replace(" ", "")][:20]
        return json.dumps(hits, ensure_ascii=False)

    prompt = (SYSTEM + "\n도구로 후보를 찾은 뒤 판정한다. 최종 답은 JSON 하나: "
              + json.dumps(SCHEMA["properties"], ensure_ascii=False))
    q = f"기록 날짜: {r['date'].isoformat()}\n작성자 person_id: {r['person_id']}\n기록: {r['line_text']}"
    agent = create_react_agent(qa.make_model(MODEL), [find_candidates, search_projects], prompt=prompt)
    out = asyncio.run(agent.ainvoke({"messages": [("user", q)]}, {"recursion_limit": 12}))
    steps, answer, tokens = qa.trace(out["messages"])
    text = answer.strip().removeprefix("```json").removesuffix("```").strip()
    allowed = [c["id"] for c in w.all_candidates()]
    res, _ = validate(text, allowed)
    return (frozenset(res["project_ids"]) if res else None), tokens, len(steps) + 1


WAYS = {"a": way_a, "b": way_b, "c": way_c}


def done():
    return {(d["way"], d["key"], d["rep"]) for d in map(json.loads, TRACE.read_text().splitlines())} \
        if TRACE.exists() else set()


def run(items, data, ways, reps):
    w, m, skip = World(data), Matcher(data["projects"], data["members"], STAGES), done()
    for way in ways:
        for k in range(reps.get(way, 1)):
            for r in items:
                key = f"{r['log_id']}-{r['line_no']}"
                if (way, key, k) in skip:
                    continue
                t0 = time.monotonic()
                try:
                    pred, (tin, tout), calls = WAYS[way](w, m, r)
                except Exception as e:
                    print(way, key, k, "실행 오류", type(e).__name__, str(e)[:100], flush=True)
                    continue
                row = {"way": way, "key": key, "rep": k, "src": r["src"], "line": r["line_text"],
                       "gold": sorted(r["gold"]), "pred": sorted(pred) if pred is not None else None,
                       "ok": pred == r["gold"], "calls": calls, "tokens": [tin, tout],
                       "seconds": round(time.monotonic() - t0, 2)}
                with open(TRACE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(way, key, k, "맞음" if row["ok"] else "틀림", f"토큰 {tin}/{tout}", f"{row['seconds']}초", flush=True)


def summarize(rows):
    out = {}
    for way in sorted({r["way"] for r in rows}):
        rs = [r for r in rows if r["way"] == way]
        by = {}
        for r in rs:
            by.setdefault(r["key"], []).append(json.dumps(r["pred"]))
        multi = [v for v in by.values() if len(v) > 1]
        krw = llm.cost_usd(MODEL, sum(r["tokens"][0] for r in rs), sum(r["tokens"][1] for r in rs), False) * llm.USD_KRW
        out[way] = {"runs": len(rs), "lines": len(by), "accuracy": round(sum(r["ok"] for r in rs) / len(rs), 3),
                    "accuracy_reviewed": round(sum(r["ok"] for r in rs if r["src"] == "검수")
                                               / max(1, sum(r["src"] == "검수" for r in rs)), 3),
                    "krw_per_line": round(krw / len(rs), 2), "sec_per_line": round(sum(r["seconds"] for r in rs) / len(rs), 2),
                    "llm_share": round(sum(r["calls"] > 0 for r in rs) / len(rs), 3),
                    "same_result_rate": round(sum(len(set(v)) == 1 for v in multi) / len(multi), 3) if multi else None}
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pilot", action="store_true", help="3줄 × a·b·c × 1번으로 비용 확인")
    p.add_argument("--real", action="store_true")
    a = p.parse_args()
    data, items, dropped = sample()
    print(f"표본 {len(items)}줄 (검수 {sum(r['src'] == '검수' for r in items)}줄, 본문이 바뀌어 뺀 검수 줄 {dropped})", flush=True)
    reps = REPS
    if a.pilot:
        items, reps = items[:2] + items[-1:], {"a": 1, "b": 1, "c": 1}
    before = done()
    if a.pilot or a.real:
        llm.check_budget(len(items) * (2 * 3 * 2 + 60))
        run(items, data, "abc", reps)
        new = [r for r in map(json.loads, TRACE.read_text().splitlines()) if (r["way"], r["key"], r["rep"]) not in before]
        for way in "abc":
            rs = [r for r in new if r["way"] == way]
            if rs:
                llm.log_cost(f"ablation_match_{'pilot' if a.pilot else 'real'}_{way}", MODEL, "sync",
                             sum(r["calls"] for r in rs), sum(r["tokens"][0] for r in rs), sum(r["tokens"][1] for r in rs))
    rows = list(map(json.loads, TRACE.read_text().splitlines())) if TRACE.exists() else []
    s = {"model": MODEL, "reps": REPS, "n_lines": len(items), "dropped_reviewed": dropped, "ways": summarize(rows)}
    (OUT / "ablation_match.json").write_text(json.dumps(s, ensure_ascii=False, indent=1))
    print(json.dumps(s["ways"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
