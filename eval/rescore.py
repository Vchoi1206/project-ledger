# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.rescore  — 저장된 LLM 결과를 알려진 문제 줄을 빼고 다시 채점 (LLM 호출 없음)
import json
from pathlib import Path

from data.generator.world import build_projects
from eval.artifacts import same_series_pair
from eval.llm_compare import MODELS, calibration

RES = Path(__file__).parent / "results"


def main():
    projects = {p["id"]: p for p in build_projects()}
    out = json.loads((RES / "llm_compare.json").read_text())
    for m in MODELS:
        recs = [json.loads(x) for x in (RES / f"llm_{m}.jsonl").read_text().splitlines()]
        clean = [r for r in recs if not same_series_pair(r["gold"], projects)]
        acc = sum(r["ok"] for r in clean) / len(clean)
        cat = sum(r["cat"] == r["gold_cat"] for r in clean) / len(clean)
        _t, ece = calibration([(r["conf"], r["ok"]) for r in clean if r["pred"] is not None])
        out["models"][m] |= dict(clean_n=len(clean), clean_accuracy=round(acc, 4),
                                 clean_category=round(cat, 4), clean_ece=ece)
        print(f"{m:<14} 전체 {out['models'][m]['accuracy']:.1%} → 알려진 문제 뺀 {len(clean)}줄 {acc:.1%}  분류 {cat:.1%}  ECE {ece:.3f}")
    (RES / "llm_compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
