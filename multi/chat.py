# AI 초안, 검토: 최다정 (2026-11-29)
# 대화형 실행: python -m multi.chat --role manager --person 3 [--single]
# 요청을 치면 지휘 계획 → 넘겨준 내용 → 에이전트 결과·근거 → 최종 답 → 비용 순으로 보여 준다.
import argparse
import json

from multi import core


def short(x, n=400):
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


def show(kind, d):
    if kind in ("plan", "replan"):
        print(f"\n== 지휘 {'재계획' if kind == 'replan' else '계획'} ({d.get('route')}) : {d['decision']}")
        for s in d.get("steps", []):
            print(f"  - {s['agent']}: {s['request']}  {short({k: v for k, v in s.get('conditions', {}).items() if v}, 120)}")
        if d.get("question"): print("  되물음:", d["question"])
        if d.get("reason"): print("  이유:", d["reason"])
        if d.get("need_plan"): print("  → ⑤ 기획 초안 작성")
    elif kind == "step":
        h, r = d["handoff"], d["result"]
        print(f"\n-- {d['agent']}  넘겨줌: task={h['task']} request={short(h['request'], 120)} limits={h['limits']}")
        print(f"   돌려받음: status={r['status']} {r['note']}  ({d['seconds']}초, {r['cost'].get('krw', 0)}원)")
        print("   결과:", short(r["result"]))
        for e in r["evidence"][:8]:
            print("   근거:", short(e, 160))
    elif kind == "tool":
        print(f"-- 도구 {d['tool']} ({d['agent']}) {short(d['args'], 120)} → {short(d['result'], 160)}")
    elif kind == "final":
        print(f"\n== 최종 답 ({d['final']['kind']})\n{d['final']['text']}")
        chk = d.get("citation_check") or next((s["result"]["result"].get("citation_check") for s in d.get("steps", [])
                                               if s["agent"] == "planner" and s["result"]["result"]), None)
        if chk: print("\n인용 검사:", "통과" if chk["ok"] else "실패", short(chk["errors"], 300))
        print(f"\n비용 {d['krw']}원 · {d['seconds']}초 · " + ", ".join(f"{k} {v['calls']}회" for k, v in d["cost"].items()))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--role", default="manager"); a.add_argument("--person", type=int, default=3)
    a.add_argument("--single", action="store_true", help="단일 에이전트로 비교")
    args = a.parse_args()
    if args.single:
        from multi.single import ask
    else:
        from multi.orchestrator import ask
    print(f"{'단일' if args.single else '멀티'} 에이전트 · role={args.role} person={args.person} · 빈 줄이면 끝")
    while (text := input("\n요청> ").strip()):
        rec = ask(text, args.role, args.person, show)
        print(f"(기록: eval/cost_log.csv {core.log_meters('multi_chat', rec['_meters']):.0f}원)")


if __name__ == "__main__":
    main()
