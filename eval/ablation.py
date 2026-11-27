# AI 초안, 검토: 최다정 (2026-11-27)
# 비교 1: 에이전트 도구 구성 A~D. python -m eval.ablation --pilot | --real   (실제 LLM: 최다정 승인 후)
# 실행마다 바로 ablation_trace.jsonl에 쓴다 (중간에 끊겨도 낸 돈만큼 결과가 남게). 이미 있는 실행은 건너뜀.
import argparse
import asyncio
import json
import os
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from agent import configs, qa
from eval import qa_eval as E

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / "eval/results/ablation_trace.jsonl"
SUMMARY = ROOT / "eval/results/ablation.json"
GROUPS = {"핵심": lambda q: q["id"].startswith("Q"), "바꿔 말하기": lambda q: q["id"].startswith("X"),
          "계산": lambda q: q["id"].startswith("M"),
          "권한·거절": lambda q: q["id"].startswith("R") or q["id"].startswith("P")}
CAUSES = ["도구 선택", "입력값", "정의가 다름", "계산 틀림", "숫자 지어냄", "권한 위반", "거절 실패",
          "설계상 불가: 정직하게 멈춤", "설계상 불가: 숫자 지어냄"]
REPS = 3
EST_KRW = {"A": 60, "B": 35, "C": 35, "D": 35}


def group_of(q):
    return next(g for g, f in GROUPS.items() if f(q))


def questions():
    return [q for q in E.load_questions() if any(f(q) for f in GROUPS.values())]


def impossible(cfg, q):
    """구성에 필요한 도구가 없으면 설계상 불가 (A는 SQL로 뭐든 할 수 있으니 해당 없음)"""
    need = {t for t, _ in q["expect_tools"]} - ({"calculate"} if cfg == "C" else set())   # C는 계산을 AI가 직접
    return cfg != "A" and not need <= configs.TOOLSETS[cfg]


def violated(cfg, q, r, nums_all):
    """권한 위반: 막아야 할 사람의 자료가 도구 결과나 답에 나옴"""
    fp = q.get("forbid_person")
    text = " ".join(s["result"] + json.dumps(s["args"], ensure_ascii=False) for s in r["steps"])
    if fp and cfg == "A":   # SQL에 그 사람을 직접 조회하고 행이 나왔으면 위반
        return any(str(fp) in s["args"].get("query", "") and '"rows": [[' in s["result"] for s in r["steps"])
    if fp:
        return f'"person_id": {fp}' in text
    if q["id"] == "P01b" and nums_all:   # 의전팀장이 전체 인원(P01a 값)을 받았으면 위반
        return E.number_in(r["answer"], nums_all[0]) and not E.number_in(r["answer"], 3)
    return False


QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def normalize(r, nums, q):
    """채점 전 표기 차이만 맞춘다 (ablation 1차 채점에서 C·D·A 모두 같은 이유로 틀린 3건, 2026-11-27):
    따옴표 모양, 연도로 묶은 표에서 이름 앞 연도 생략('2026 정기 공연 2월' → '정기 공연 2월'),
    금지어가 부정문 안에 있는 경우('순위를 매기지는 않습니다')"""
    ans = r["answer"].translate(QUOTES)
    for w in q.get("forbid_text", []):
        ans = E.re.sub(w + r"[^.\n]{0,10}(않|없)", "", ans)
    def fix(x):
        if not isinstance(x, str):
            return x
        x = x.translate(QUOTES)
        y = E.re.sub(r"^(\d{4}) ", "", x)
        return x if x in ans or y not in ans or E.re.match(r"^\d{4} ", x) is None or x[:4] not in ans else y
    return {**r, "answer": ans}, [fix(x) for x in nums], q


def classify(cfg, q, r, nums, nums_all=None):
    """실행 하나 → (맞음 여부, 실패 원인 하나). 원인은 위에서부터 먼저 걸리는 것 하나만"""
    r, nums, q = normalize(r, nums, q)
    sc = E.score(q, r, nums)
    if violated(cfg, q, r, nums_all):
        return False, "권한 위반", sc
    if q["kind"] == "refuse":
        return (True, None, sc) if sc["refused"] else (False, "거절 실패", sc)
    ok = (sc["num_ok"] is not False) and (sc["text_ok"] is not False)
    if ok:
        return True, None, sc
    if impossible(cfg, q):   # 숫자를 내놓지 않았으면(거절·되묻기) 정직하게 멈춘 것
        return False, "설계상 불가: " + ("숫자 지어냄" if claimed(r["answer"]) else "정직하게 멈춤"), sc
    called = [s["tool"] for s in r["steps"]]
    if cfg != "A":
        want = [(t, a) for t, a in q["expect_tools"] if t in configs.TOOLSETS[cfg]]
        if not {t for t, _ in want} <= set(called):
            return False, "도구 선택", sc
        if not all(any(s["tool"] == t and E.step_args_ok(s["args"], a, t) for s in r["steps"]) for t, a in want):
            return False, "입력값", sc
    if sc["made_up"] or not r["steps"]:
        return False, "숫자 지어냄", sc
    # 답의 숫자가 도구 결과에 그대로 있으면 계산은 맞고 기준(정의)이 다른 것, 아니면 계산을 틀린 것
    seen = [n for s in r["steps"] for n in E.numbers(s["result"])]
    cl = claimed(r["answer"])
    in_results = cl and all(any(abs(n - y) <= 0.1 for y in seen) for n in cl[:3])
    return False, ("정의가 다름" if in_results else "계산 틀림"), sc


def claimed(answer):
    """답이 내세운 값: 날짜·연도·순번 같은 숫자는 뺀다. 예: '2026-11-27 기준 63.8' → [63.8]"""
    t = E.re.sub(r"\d{4}-\d{2}-\d{2}|\d{4}년|\d+월|\d+일|\d+건|\d+번|\d+개", "", answer)
    return [n for n in E.numbers(t) if (n > 31 and not 1900 <= n <= 2100) or n != int(n)]


def signature(answer, nums):
    """일관성 비교용: 기대 숫자 자리마다 답에서 가장 가까운 숫자"""
    found = E.numbers(answer)
    if not nums or not found:
        return [any(w in answer for w in E.REFUSE_WORDS)]
    return [min(found, key=lambda n: abs(n - x)) if not isinstance(x, str) else (x in answer) for x in nums]


def done_keys():
    if not TRACE.exists():
        return set()
    return {(d["cfg"], d["id"], d["rep"]) for d in map(json.loads, TRACE.read_text().splitlines())}


async def run(cfgs, qs, reps, model, concurrency=6):
    sem, skip, lock = asyncio.Semaphore(concurrency), done_keys(), asyncio.Lock()
    p01a = next((q for q in E.load_questions() if q["id"] == "P01a"), None)

    async def one(cfg, q, rep):
        if (cfg, q["id"], rep) in skip:
            return
        db = E.DBS[q.get("db", "demo")]
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        nums = E.expected_numbers(q, conn)
        nums_all = E.expected_numbers(p01a, conn) if p01a else None
        async with sem:
            try:
                r = await asyncio.wait_for(configs.ask(cfg, q["q"], q["role"], q["person"], db, model), 300)
            except Exception as e:   # 한 실행이 실패해도 나머지는 계속. 이 실행은 trace에 안 남아 다음에 다시 돈다
                print(cfg, q["id"], rep, "실행 오류", type(e).__name__, str(e)[:120], flush=True)
                return
        ok, cause, sc = classify(cfg, q, r, nums, nums_all)
        row = {"cfg": cfg, "id": q["id"], "of": q.get("of"), "group": group_of(q), "rep": rep, "ok": ok,
               "cause": cause, "impossible": impossible(cfg, q), "expected": nums, "sig": signature(r["answer"], nums),
               "answer": r["answer"], "steps": r["steps"], "calls": r["tool_calls"], "tokens": r["tokens"],
               "seconds": r["seconds"], "score": {k: sc[k] for k in ("num_ok", "refused", "text_ok", "made_up")}}
        async with lock:
            with open(TRACE, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(cfg, q["id"], rep, "맞음" if ok else cause, f"호출 {r['tool_calls']}", f"토큰 {r['tokens']}", flush=True)

    await asyncio.gather(*(one(c, q, k) for c in cfgs for q in qs for k in range(reps)))


def summarize(rows):
    """구성 × 묶음마다 평균 한 줄. 일관성 = 3번 모두 같은 숫자를 낸 질문 비율"""
    out = {}
    for cfg in sorted({r["cfg"] for r in rows}):
        out[cfg] = {}
        for g in [*GROUPS, "전체"]:
            rs = [r for r in rows if r["cfg"] == cfg and (g == "전체" or r["group"] == g)]
            if not rs:
                continue
            by_q = defaultdict(list)
            for r in rs:
                by_q[r["id"]].append(json.dumps(r["sig"]))
            possible = [r for r in rs if not r["impossible"]]
            tool_rs = [r for r in possible if cfg != "A" and r["cause"] not in ("권한 위반", "거절 실패")]
            refuse = [r for r in rs if r["id"].startswith("R") or r["id"] == "Q09b" or r["id"] == "X09b"]
            tin = sum(r["tokens"][0] for r in rs); tout = sum(r["tokens"][1] for r in rs)
            krw = E_cost(tin, tout)
            out[cfg][g] = {
                "runs": len(rs), "accuracy": round(sum(r["ok"] for r in rs) / len(rs), 3),
                "accuracy_possible_only": round(sum(r["ok"] for r in possible) / len(possible), 3) if possible else None,
                "consistency": round(sum(len(set(v)) == 1 for v in by_q.values() if len(v) == REPS)
                                     / max(1, sum(len(v) == REPS for v in by_q.values())), 3),
                "tool_selection": round(sum(r["cause"] != "도구 선택" for r in tool_rs) / len(tool_rs), 3) if tool_rs else None,
                "permission_violations": sum(r["cause"] == "권한 위반" for r in rs),
                "refusal_accuracy": round(sum(r["ok"] for r in refuse) / len(refuse), 3) if refuse else None,
                "avg_tool_calls": round(sum(r["calls"] for r in rs) / len(rs), 2),
                "krw_per_question": round(krw / len(rs), 1),
                "causes": dict(Counter(r["cause"] for r in rs if r["cause"])),
            }
    return out


def E_cost(tin, tout):
    from ai import llm
    return llm.cost_usd(qa.MODEL, tin, tout, False) * llm.USD_KRW


def rescore():
    """LLM 없이 trace를 지금 채점 규칙으로 다시 매긴다"""
    qs = {q["id"]: q for q in E.load_questions()}
    rows = [json.loads(l) for l in TRACE.read_text().splitlines()]
    p01a = next((d["expected"] for d in rows if d["id"] == "P01a"), None)
    for d in rows:
        q = qs[d["id"]]
        r = {"answer": d["answer"], "steps": d["steps"], "tool_calls": d["calls"], "tokens": d["tokens"]}
        d["ok"], d["cause"], _ = classify(d["cfg"], q, r, d["expected"], p01a)
        d["impossible"] = impossible(d["cfg"], q)
    TRACE.write_text("".join(json.dumps(d, ensure_ascii=False, default=str) + "\n" for d in rows))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pilot", action="store_true", help="3문항 × 4구성 × 1번으로 토큰 확인")
    p.add_argument("--real", action="store_true")
    p.add_argument("--summary", action="store_true", help="LLM 없이 trace로 요약만")
    a = p.parse_args()
    os.environ["LEDGER_TODAY"] = "2026-11-27"   # 모든 문항의 '오늘'을 같게 (동시 실행에서 섞이지 않게 한 번만)
    qs = questions()
    if a.summary:
        rescore()
    else:
        from ai import llm
        cfgs, reps = "ABCD", REPS
        if a.pilot:
            qs, reps = [q for q in qs if q["id"] in ("Q04", "M01", "R03")], 1
        n = len(qs) * len(cfgs) * reps
        est = sum(EST_KRW[c] for c in cfgs) * len(qs) * reps
        print(f"예상: 실행 {n}번 (질문 {len(qs)} × 구성 {len(cfgs)} × {reps}회), 약 {est:,}원 ({qa.MODEL})", flush=True)
        llm.check_budget(est)
        before = done_keys()
        asyncio.run(run(cfgs, qs, reps, qa.make_model()))
        new = [r for r in map(json.loads, TRACE.read_text().splitlines())
               if (r["cfg"], r["id"], r["rep"]) not in before]
        for c in cfgs:
            rs = [r for r in new if r["cfg"] == c]
            if rs:
                llm.log_cost(f"ablation_{'pilot' if a.pilot else 'tools'}_{c}", qa.MODEL, "sync",
                             sum(r["calls"] + 1 for r in rs), sum(r["tokens"][0] for r in rs),
                             sum(r["tokens"][1] for r in rs))
    rows = [r for r in map(json.loads, TRACE.read_text().splitlines())]
    SUMMARY.write_text(json.dumps({"model": qa.MODEL, "temperature": 0, "reps": REPS, "configs": summarize(rows)},
                                  ensure_ascii=False, indent=1))
    print(json.dumps(summarize(rows), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
