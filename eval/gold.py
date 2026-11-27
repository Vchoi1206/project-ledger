# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.gold [검수 결과 json 경로]
# 최다정이 검수한 줄만 정답으로 쓴다. 규칙·AI 1차 라벨·생성기 정답을 그 정답과 비교한다.
import csv
import json
import sys
from datetime import date
from pathlib import Path

from core.category import classify
from core.rules import Matcher
from data.generator.generate import generate

LABELS = Path(__file__).resolve().parents[1] / "data/labels"
AUTO_ANOMALY: set[str] = set()   # 2026-11-27 표본을 새로 뽑아 옛 번호는 무효


def ids(s):
    return frozenset() if s in ("", "none") else frozenset(int(x) for x in s.split(";"))


def _read(path):
    p = Path(path)
    if not p.exists():
        p = Path.home() / "Downloads" / p.name      # 내보내기 하면 다운로드 폴더에 저장됨
    return json.loads(p.read_text()) if p.exists() else []


def load_gold(path=LABELS / "review_v1_result.json"):
    """v1 검수 결과(안 바뀐 줄) + v1b 재검수 결과(생성기 수정으로 바뀐 줄). 데이터 이상은 빼고"""
    changed = set(json.loads((LABELS / "changed_v1.json").read_text())) if (LABELS / "changed_v1.json").exists() else set()
    review = {r["label_id"]: r for r in _read(path) if r["label_id"] not in changed}
    review |= {r["label_id"]: r for r in _read(LABELS / "review_v1b_result.json") if r["label_id"] in changed}
    review = {k: r for k, r in review.items() if r.get("verdict") and r["verdict"] != "anomaly"}
    for k in AUTO_ANOMALY:                      # 알려진 문제 3 (같은 상시 업무 두 해 묶음)
        review.pop(k, None)
    rows = list(csv.DictReader(open(LABELS / "v1.csv", encoding="utf-8-sig")))
    ai = {r["label_id"]: r for r in json.loads((LABELS / "ai_v1.json").read_text())}
    gold = []
    for r in rows:
        if r["label_id"] in review:
            g = review[r["label_id"]]
            gold.append(r | {"gold": ids(g["final_project_ids"]), "gold_cat": g["final_category"],
                             "verdict": g["verdict"], "ai": ai[r["label_id"]]})
    return gold


def main():
    gold = load_gold(sys.argv[1] if len(sys.argv) > 1 else LABELS / "review_v1_result.json")
    data = generate(42)
    m = Matcher(data["projects"], data["members"])
    logs = {lid: person for lid, person, _, _ in data["logs"]}
    n = len(gold)
    rule = [m.match(g["line_text"], date.fromisoformat(g["work_date"]), logs[int(g["log_id"])]) for g in gold]
    out = {
        "n_reviewed": n,
        "ai_label_correct": sum(g["verdict"] == "correct" for g in gold) / n,
        "generator_matches_gold": sum(ids(g["suggested_project_ids"]) == g["gold"] for g in gold) / n,
        "rules_accuracy": sum(x.project_ids == g["gold"] for x, g in zip(rule, gold)) / n,
        "rules_coverage": sum(x.project_ids is not None for x in rule) / n,
        "category_rules": sum(classify(g["line_text"]) == g["gold_cat"] for g in gold) / n,
    }
    out = {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}
    (Path(__file__).parent / "results/gold_v1.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k, v in out.items():
        print(f"{k:<24} {v}")


if __name__ == "__main__":
    main()
