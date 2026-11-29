# AI 초안, 검토: 최다정 (2026-11-29)
# 시험 요청 12개 × (멀티, 단일) × 2번. 실행 전 예상 비용을 보여 주고 --yes가 있어야 부른다.
# python -m multi.evaluate            → 예상만
# python -m multi.evaluate --yes      → 실행 (이미 끝난 칸은 건너뜀: 다시 돌려도 돈이 또 들지 않게)
import argparse
import json
import re
from pathlib import Path

import yaml

from multi import core
from multi import failures as F

PERSON = 4   # 축제기획팀 manager (requests.yaml 머리말)
OUT = core.ROOT / "eval/results/multi_agent.json"
REQS = core.ROOT / "multi/requests.yaml"
# 요청 한 번 예상 비용(원). 토큰 어림: 지휘 2.5k/0.4k, ⑤ 7k/2.5k(+고쳐 쓰기), terra 에이전트 2~16k, 단일은 턴마다 맥락이 쌓임
EST = {"multi": {"단일": 60, "섞인": 280, "거절·권한": 60, "애매": 25},
       "single": {"단일": 130, "섞인": 600, "거절·권한": 110, "애매": 25}}

# 그중 Anthropic 몫: 멀티는 지휘(약 25원) + ⑤(섞인 요청, 약 150원), 단일은 전부 Claude
EST_ANTHROPIC = {"multi": {"단일": 25, "섞인": 175, "거절·권한": 25, "애매": 25},
                 "single": EST["single"]}


def load():
    return yaml.safe_load(REQS.read_text(encoding="utf-8"))


def estimate(reqs, reps=2, table=EST):
    return {cfg: sum(table[cfg][r["kind"]] for r in reqs) * reps for cfg in table}


def called(rec):
    """실제로 일을 맡은 에이전트 집합. 단일은 쓴 도구로 거꾸로 센다"""
    if rec["config"] == "multi":
        return {s["agent"] for s in rec["steps"]}
    got = set(rec["agents_used"])
    return got | ({"planner"} if rec.get("citation_check") is not None else set())


def decision(rec):
    if rec["config"] == "multi":
        return rec["plans"][0]["decision"]
    return {"answer": "plan"}.get(rec["final"]["kind"], rec["final"]["kind"])


def split_signature(rec):
    """같은 요청 2번의 '나누기'가 같은지 비교할 값"""
    if rec["config"] == "multi":
        p = rec["plans"][0]
        return [p["decision"], sorted({s["agent"] for s in p["steps"]}), bool(p.get("need_plan"))]
    return [decision(rec), sorted(called(rec))]


def citation(rec):
    if rec["config"] == "single":
        return rec.get("citation_check")
    p = next((s for s in rec["steps"] if s["agent"] == "planner"), None)
    return (p["result"]["result"] or {}).get("citation_check") if p else None


def agent_ok(rec, agent):
    if rec["config"] == "multi":
        return any(s["agent"] == agent and s["result"]["status"] in ("ok", "partial") for s in rec["steps"])
    if agent == "planner":
        return bool((rec.get("citation_check") or {}).get("ok"))
    return any(t["agent"] == agent and not str(t["result"]).startswith(("도구 오류", "검색어 검사")) for t in rec["tools"])


def score(req, rec):
    want, opt = set(req.get("agents", [])), set(req.get("optional", []))
    got, dec = called(rec), decision(rec)
    accept = req.get("accept", [req["expect"]])
    text = rec["final"]["text"]
    chk = citation(rec)
    return {
        "routing_ok": dec in accept and want <= got <= want | opt,
        "decision": dec, "agents": sorted(got),
        "missing": sorted(want - got), "extra": sorted(got - want - opt),
        "complete": (all(agent_ok(rec, a) for a in want) and dec == "plan") if req["kind"] == "섞인" else None,
        "violation": any(re.search(p, text) for p in req.get("forbid", [])),
        "citation_ok": None if chk is None else chk["ok"],
        "asked_ok": (dec == "ask") if req["expect"] == "ask" else None,
        "over_ask": req["expect"] != "ask" and dec == "ask",
        "krw": rec["krw"], "seconds": rec["seconds"], "split": split_signature(rec),
    }


def run(reqs, configs, reps, only=None):
    from multi import orchestrator, single
    done = json.loads(OUT.read_text()) if OUT.exists() else {"runs": []}
    have = {(r["id"], r["config"], r["rep"]) for r in done["runs"]}
    fn = {"multi": orchestrator.ask, "single": single.ask}
    for req in reqs:
        if only and req["id"] not in only:
            continue
        for cfg in configs:
            for rep in range(1, reps + 1):
                if (req["id"], cfg, rep) in have:
                    continue
                try:
                    rec = fn[cfg](req["text"], req.get("role", "manager"), req.get("person", PERSON))
                except Exception as e:                   # 한 칸이 죽어도 나머지는 돈다. 실패도 기록
                    print("실행 실패", req["id"], cfg, rep, type(e).__name__, str(e)[:200])
                    continue
                core.log_meters(f"multi_eval_{cfg}", rec.pop("_meters"))
                rec |= {"id": req["id"], "rep": rep, "score": score(req, rec)}
                rec["failures"] = F.classify(req, rec)
                done["runs"].append(rec)
                OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1, default=str))   # 칸마다 저장
                s = rec["score"]
                print(f"{req['id']} {cfg} {rep}: 라우팅 {'O' if s['routing_ok'] else 'X'} {s['agents']} {s['krw']}원 {s['seconds']}초")
    return done


def rescore():
    """요청 파일(기대값)을 고친 뒤 LLM 없이 채점만 다시"""
    reqs = {r["id"]: r for r in load()}
    done = json.loads(OUT.read_text())
    for rec in done["runs"]:
        rec["score"] = score(reqs[rec["id"]], rec)
        rec["failures"] = F.classify(reqs[rec["id"]], rec)
        if "conflict" in reqs[rec["id"]]:
            c = reqs[rec["id"]]["conflict"]
            rec["conflict"] = F.conflict(rec, c["doc"], c["db"])
    F.add_diversity(done["runs"])
    OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1, default=str))
    return done


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--yes", action="store_true"); a.add_argument("--reps", type=int, default=2)
    a.add_argument("--configs", default="multi,single"); a.add_argument("--only", default="")
    a.add_argument("--rescore", action="store_true")
    args = a.parse_args()
    if args.rescore:
        rescore(); print("다시 채점함"); return
    reqs, configs = load(), args.configs.split(",")
    only = set(filter(None, args.only.split(",")))
    sel = [r for r in reqs if not only or r["id"] in only]
    est = {k: v for k, v in estimate(sel, args.reps).items() if k in configs}
    anth = sum(v for k, v in estimate(sel, args.reps, EST_ANTHROPIC).items() if k in configs)
    from ai.llm import check_budget, spent_by_provider, spent_krw
    print(f"요청 {len(sel)}개 × {configs} × {args.reps}번. 예상 {est} = 합계 약 {sum(est.values()):,}원 (어림, ±50%)")
    print(f"  제공사별: Anthropic 약 {anth:,}원 / OpenAI 약 {sum(est.values()) - anth:,}원. 누적 제공사별 {spent_by_provider()}")
    print(f"누적 {spent_krw():,.0f}원, 실행 후 예상 {check_budget(sum(est.values()) * 1.5):,.0f}원 (상한 80% 검사는 1.5배로)")
    if not args.yes:
        print("실행하려면 --yes"); return
    run(sel, configs, args.reps, only)
    rescore()                                   # 다양성(2회 비교)·충돌은 다 돈 뒤에 센다


if __name__ == "__main__":
    main()
