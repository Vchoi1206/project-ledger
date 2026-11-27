# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.llm_compare [모델=batch_id ...]   (모델 2개 × 300줄, Batch)
# 인자로 batch_id를 주면 그 모델은 다시 보내지 않고 결과만 받는다. 결과는 모델마다 끝나는 즉시 저장
# 규칙이 못 정한 줄에서 300줄을 뽑아 세 모델로 판정 → 정확도·검증 실패·비용·확신도 보정 비교
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ai.context import World
from ai.judge import build_messages, request_body, validate
from ai.llm import check_budget, log_cost, run_batch, run_sync
from core.rules import STAGES
from eval.evaluate import load, run

MODELS = ["gpt-6.1-terra", "gpt-6.2-sol"]   # luna 제외 (ADR 007)
N = 300
OUT = Path(__file__).parent / "results"


def unresolved_sample():
    data, rows = load()
    res = run(rows, data, STAGES)
    pool = [r for r, x in zip(rows, res) if x.project_ids is None]
    return data, rows, res, random.Random(42).sample(pool, N), len(pool)


def judge(model, items, w, batch_id=None):
    """Batch로 한 번, 검증 실패한 줄만 동기 호출로 한 번 더 (오류를 알려 주고). 그래도 실패면 사람에게
    후보는 줄마다 SQL 조건으로 거른다 (ADR 011). 후보가 없으면 LLM을 부르지 않고 사람에게"""
    cands = {str(i): w.candidates(r["date"], r["person_id"]) for i, r in enumerate(items)}
    def body(r, k, extra=""):
        msgs = build_messages(r["line_text"] + extra, r["date"].isoformat(), cands[k],
                              w.member_of(r["person_id"], r["date"]))
        return request_body(model, msgs)
    bodies = {str(i): body(r, str(i)) for i, r in enumerate(items) if cands[str(i)]}
    out = run_batch(bodies, f"compare_{model}", batch_id=batch_id)
    tin = sum(v[1] for v in out.values()); tout = sum(v[2] for v in out.values())
    krw = log_cost("llm_compare", model, "batch", len(out), tin, tout, reused=bool(batch_id))
    preds, retry = {k: None for k in cands}, {}
    allowed = {k: [c["id"] for c in v] for k, v in cands.items()}
    for k, (text, *_) in out.items():
        res, err = validate(text, allowed[k])
        preds[k] = res
        if err:
            retry[k] = err
    if retry:
        again = run_sync({k: body(items[int(k)], k, f"\n(이전 답 오류: {e}. 스키마대로 다시)")
                          for k, e in retry.items()})
        krw += log_cost("llm_compare_retry", model, "sync", len(again),
                        sum(v[1] for v in again.values()), sum(v[2] for v in again.values()))
        for k, (text, *_) in again.items():
            preds[k] = validate(text, allowed[k])[0]
    no_cand = sum(not v for v in cands.values())
    return preds, len(retry), sum(p is None for p in preds.values()), krw, no_cand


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


def save(m, result, items, summary):
    """한 모델 결과를 바로 파일로. 다른 모델이 실패해도 이미 받은 결과는 남는다"""
    preds, retried, failed, krw, no_cand = result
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
                                failed=failed, no_candidates=no_cand, cost_krw=round(krw), ece=ece,
                                calibration=table)
    (OUT / "llm_compare.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"{m:<14} 정답 {acc:.1%}  분류 {cat:.1%}  재시도 {retried}  실패 {failed}  "
          f"ECE {ece:.3f}  비용 {krw:,.0f}원", flush=True)


def main():
    reuse = dict(a.split("=", 1) for a in sys.argv[1:])
    data, rows, res, items, pool = unresolved_sample()
    w = World(data)
    new = [m for m in MODELS if m not in reuse]
    print(f"규칙 못 정함 {pool}줄 중 {N}줄, 새로 보낼 모델 {len(new)}개 → 예상 호출 {N * len(new)}회, "
          f"누적+예상 {check_budget(N * len(new) * 4):,.0f}원", flush=True)
    OUT.mkdir(exist_ok=True)
    summary = {"pool": pool, "n": N, "models": {}}
    with ThreadPoolExecutor(len(MODELS)) as ex:
        futs = {ex.submit(judge, m, items, w, reuse.get(m)): m for m in MODELS}
        for f in as_completed(futs):
            m = futs[f]
            try:
                save(m, f.result(), items, summary)
            except Exception as e:   # 한 모델이 실패해도 나머지는 계속 받는다
                print(f"{m} 실패: {type(e).__name__} {e}", flush=True)


if __name__ == "__main__":
    main()
