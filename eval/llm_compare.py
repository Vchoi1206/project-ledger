# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.llm_compare   (모델 3개 × 300줄, Batch)
# 규칙이 못 정한 줄에서 300줄을 뽑아 세 모델로 판정 → 정확도·검증 실패·비용·확신도 보정 비교
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ai.context import World
from ai.judge import build_messages, request_body, validate
from ai.llm import check_budget, log_cost, run_batch, run_sync
from core.rules import STAGES
from eval.evaluate import load, run

MODELS = ["gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol"]
N = 300
OUT = Path(__file__).parent / "results"


def unresolved_sample():
    data, rows = load()
    res = run(rows, data, STAGES)
    pool = [r for r, x in zip(rows, res) if x.project_ids is None]
    return data, rows, res, random.Random(42).sample(pool, N), len(pool)


def judge(model, items, w, cands, allowed):
    """Batch로 한 번, 검증 실패한 줄만 동기 호출로 한 번 더 (오류를 알려 주고). 그래도 실패면 사람에게"""
    def body(r, extra=""):
        msgs = build_messages(r["line_text"] + extra, r["date"].isoformat(), cands,
                              w.member_of(r["person_id"], r["date"]))
        return request_body(model, msgs)
    bodies = {str(i): body(r) for i, r in enumerate(items)}
    out = run_batch(bodies, f"compare_{model}")
    tin = sum(v[1] for v in out.values()); tout = sum(v[2] for v in out.values())
    krw = log_cost("llm_compare", model, "batch", len(out), tin, tout)
    preds, retry = {}, {}
    for k, (text, *_) in out.items():
        res, err = validate(text, allowed)
        preds[k] = res
        if err:
            retry[k] = err
    if retry:
        again = run_sync({k: body(items[int(k)], f"\n(이전 답 오류: {e}. 스키마대로 다시)")
                          for k, e in retry.items()})
        krw += log_cost("llm_compare_retry", model, "sync", len(again),
                        sum(v[1] for v in again.values()), sum(v[2] for v in again.values()))
        for k, (text, *_) in again.items():
            preds[k] = validate(text, allowed)[0]
    return preds, len(retry), sum(p is None for p in preds.values()), krw


def calibration(pairs, bins=10):
    """확신도 구간별 (평균 확신도, 실제 정답률, 개수)와 ECE(가중 평균 차이)"""
    table, ece = [], 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [(c, ok) for c, ok in pairs if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if sel:
            conf = sum(c for c, _ in sel) / len(sel)
            acc = sum(ok for _, ok in sel) / len(sel)
            table.append((round(lo, 1), round(conf, 3), round(acc, 3), len(sel)))
            ece += len(sel) / len(pairs) * abs(conf - acc)
    return table, round(ece, 4)


def main():
    data, rows, res, items, pool = unresolved_sample()
    w = World(data)
    cands = w.all_candidates()
    allowed = [c["id"] for c in cands]
    print(f"규칙 못 정함 {pool}줄 중 {N}줄, 모델 {len(MODELS)}개 → 예상 호출 {N * len(MODELS)}회, "
          f"누적+예상 {check_budget(N * len(MODELS) * 4):,.0f}원")
    with ThreadPoolExecutor(3) as ex:
        results = dict(zip(MODELS, ex.map(lambda m: judge(m, items, w, cands, allowed), MODELS)))
    OUT.mkdir(exist_ok=True)
    summary = {"pool": pool, "n": N, "models": {}}
    for m, (preds, retried, failed, krw) in results.items():
        recs = []
        for i, r in enumerate(items):
            p = preds[str(i)]
            recs.append(dict(i=i, line=r["line_text"], date=r["date"].isoformat(),
                             gold=sorted(r["gold"]), gold_cat=r["category_code"],
                             pred=sorted(p["project_ids"]) if p else None,
                             cat=p["category"] if p else None,
                             conf=p["confidence"] if p else 0.0,
                             ok=bool(p) and p["project_ids"] == r["gold"],
                             modifiers=r["modifiers"], kind=r["line_kind"]))
        (OUT / f"llm_{m}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in recs))
        table, ece = calibration([(x["conf"], x["ok"]) for x in recs if x["pred"] is not None])
        acc = sum(x["ok"] for x in recs) / N
        cat = sum(x["cat"] == x["gold_cat"] for x in recs) / N
        summary["models"][m] = dict(accuracy=round(acc, 4), category=round(cat, 4), retried=retried,
                                    failed=failed, cost_krw=round(krw), ece=ece, calibration=table)
        print(f"{m:<14} 정답 {acc:.1%}  분류 {cat:.1%}  재시도 {retried}  실패 {failed}  "
              f"ECE {ece:.3f}  비용 {krw:,.0f}원")
    (OUT / "llm_compare.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
