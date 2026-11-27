# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.bands --model gpt-6.1-terra
# 1) LLM 확신도 보정 (구간 평균으로 바꾸기, 2겹 교차로 자기 답 엿보기 방지)
# 2) 규칙 + LLM 전체에서 경계값에 따른 자동 처리율·자동 확정 오답률 곡선 → 추천 경계값
import argparse
import json
import random
from pathlib import Path

from core.rules import STAGES
from eval.evaluate import load, run
from data.generator.world import build_projects
from eval.artifacts import same_series_pair
from eval.llm_compare import calibration

RES = Path(__file__).parent / "results"
BINS = 10


def fit_bins(pairs):
    """[(확신도, 맞음)] → 구간별 실제 정답률 표. 비어 있는 구간은 원래 값 사용"""
    table = {}
    for b in range(BINS):
        sel = [ok for c, ok in pairs if min(int(c * BINS), BINS - 1) == b]
        if sel:
            table[b] = (sum(sel) + 1) / (len(sel) + 2)   # 개수가 적을 때 0·1로 튀지 않게
    return table


def calibrate(recs):
    """2겹 교차: 반으로 나눠 한쪽으로 표를 만들고 다른 쪽에 적용"""
    idx = list(range(len(recs)))
    random.Random(42).shuffle(idx)
    half = [idx[::2], idx[1::2]]
    out = [None] * len(recs)
    for a, b in ((0, 1), (1, 0)):
        table = fit_bins([(recs[i]["conf"], recs[i]["ok"]) for i in half[a]])
        for i in half[b]:
            bucket = min(int(recs[i]["conf"] * BINS), BINS - 1)
            out[i] = table.get(bucket, recs[i]["conf"])
    return out


def curve(points):
    """points: [(확신도, 맞음, 가중치)] → 경계값별 (자동 처리율, 자동 확정 오답률)"""
    total = sum(w for *_, w in points)
    rows = []
    for t in [x / 100 for x in range(50, 100)]:
        auto = [(ok, w) for c, ok, w in points if c >= t]
        aw = sum(w for _, w in auto)
        err = sum(w for ok, w in auto if not ok) / aw if aw else 0.0
        rows.append((t, round(aw / total, 4), round(err, 4)))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-6.1-terra")
    ap.add_argument("--max-error", type=float, default=0.01)   # 자동 확정 오답률 기준 (전체)
    ap.add_argument("--llm-max-error", type=float, default=0.03)  # LLM 줄 자동 확정 오답률 기준
    args = ap.parse_args()
    recs = [json.loads(x) for x in (RES / f"llm_{args.model}.jsonl").read_text().splitlines()]
    projects = {p["id"]: p for p in build_projects()}
    recs = [r for r in recs if not same_series_pair(r["gold"], projects)]   # 알려진 문제 3 제외
    cal = calibrate(recs)
    _t, ece_raw = calibration([(r["conf"], r["ok"]) for r in recs])
    _t, ece_cal = calibration(list(zip(cal, [r["ok"] for r in recs])))

    data, rows = load()
    res = run(rows, data, STAGES)
    pool = sum(x.project_ids is None for x in res)
    w_llm = pool / len(recs)                  # LLM 표본 한 줄이 대표하는 줄 수
    points = [(x.confidence, x.project_ids == r["gold"], 1.0) for r, x in zip(rows, res)
              if x.project_ids is not None and not same_series_pair(r["gold"], projects)]
    points += [(c, r["ok"], w_llm) for c, r in zip(cal, recs)]
    cur = curve(points)
    high = next((t for t, _a, e in cur if e <= args.max_error), 0.99)
    llm_points = sorted(zip(cal, [r["ok"] for r in recs]))
    # 낮은 경계: 중간 구간(자동 확정 + 주간 검토)에 남는 LLM 답의 정답률이 90% 이상이 되는 가장 낮은 값.
    # 그 아래는 작성자에게 묻는다
    low = high
    for t in [x / 100 for x in range(int(high * 100) - 1, 29, -1)]:
        mid = [ok for c, ok in llm_points if t <= c < high]
        if mid and sum(mid) / len(mid) >= 0.9:
            low = t
        elif mid:
            break
    # LLM 줄만의 곡선: 규칙 줄은 확신도가 몇 단계(0.8~0.99)로 고정이라, 경계값 결정은 사실상 LLM 줄에서 일어난다
    llm_cur = curve([(c, ok, 1.0) for c, ok in llm_points])
    llm_high = next((t for t, _a, e in llm_cur if e <= args.llm_max_error), 0.99)
    llm_auto, llm_err = next((a, e) for t, a, e in llm_cur if t == llm_high)
    auto, err = next((a, e) for t, a, e in cur if t == high)
    ask = sum(w for c, _ok, w in points if c < low) / sum(w for *_, w in points)
    out = dict(model=args.model, ece_raw=ece_raw, ece_calibrated=ece_cal, curve=cur,
               recommend=dict(high=high, low=low, auto_rate=auto, auto_error=err, ask_rate=round(ask, 4)),
               llm_curve=llm_cur, llm_recommend=dict(high=llm_high, auto_rate=llm_auto, auto_error=llm_err,
                                                      max_error=args.llm_max_error))
    (RES / "bands.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"ECE 보정 전 {ece_raw:.3f} → 후 {ece_cal:.3f}")
    print(f"LLM 줄: 높음 ≥ {llm_high} → LLM 줄 자동 {llm_auto:.1%} (오답 {llm_err:.1%}), 나머지 {1 - llm_auto:.1%}는 확인")
    print(f"전체 추천: 높음 ≥ {high}, 낮음 < {low} → 자동 {auto:.1%} (오답 {err:.2%}), 확인 요청 {ask:.1%}")


if __name__ == "__main__":
    main()
