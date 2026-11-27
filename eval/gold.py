# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.gold [검수 결과 json 경로]
# 최다정이 검수한 줄만 정답으로 쓴다. 규칙·AI 1차 라벨·생성기 정답을 그 정답과 비교한다.
import csv
import difflib
import re
import json
import sys
from datetime import date
from pathlib import Path

from core.category import classify
from core.rules import Matcher
from data.generator.generate import generate
from eval.metrics import summary

LABELS = Path(__file__).resolve().parents[1] / "data/labels"


def ids(s, names=None):
    """정답 칸 → 프로젝트 ID 묶음. 목록 [9, 10], 옛 문자열 "9;10"·"none", 이름 "A / B"를 모두 받는다
    names: {프로젝트 이름: ID}. 이름 오타("포험")는 가장 비슷한 이름으로 (비슷한 게 없으면 오류)"""
    if isinstance(s, list):
        return frozenset(int(x) for x in s)
    s = (s or "").strip()
    if s in ("", "none"):
        return frozenset()
    parts = [x.strip() for x in re.split(r"[;/+·,]", s) if x.strip()]
    if all(x.isdigit() for x in parts):
        return frozenset(int(x) for x in parts)
    key = {n.replace(" ", ""): i for n, i in (names or {}).items()}
    out = set()
    for x in parts:
        hit = difflib.get_close_matches(x.replace(" ", ""), key, n=1, cutoff=0.85)
        if not hit:
            raise ValueError(f"프로젝트 이름을 못 찾음: {x}")
        out.add(key[hit[0]])
    return frozenset(out)


def multi_from_note(note):
    """메모 "다중: A + B" → "A + B" (없으면 None)"""
    m = re.search(r"다중\s*:\s*(.+)", note or "")
    return m.group(1).strip() if m else None


def _read(path):
    p = Path(path)
    if not p.exists():
        p = Path.home() / "Downloads" / p.name      # 내보내기 하면 다운로드 폴더에 저장됨
    return json.loads(p.read_text()) if p.exists() else []


def load_gold(path=LABELS / "review_v1_result.json"):
    """v1(19줄) + v1c + v1d(본문 바뀐 줄 재검수) + v1e(남은 54줄). 데이터 이상은 빼고"""
    review = {r["label_id"]: r for r in _read(path)}
    review |= {r["label_id"]: r for r in _read(LABELS / "review_v1c_result.json") if r.get("verdict")}
    # 진행 단계 키워드(ADR 008)로 본문이 바뀐 줄은 옛 검수를 버리고 v1d 재검수 결과를 쓴다
    cf = LABELS / "changed_v1d.json"
    changed = set(json.loads(cf.read_text())) if cf.exists() else set()
    review = {k: r for k, r in review.items() if k not in changed}
    review |= {r["label_id"]: r for r in _read(LABELS / "review_v1d_result.json") if r.get("verdict")}
    # v1e: 남은 54줄 검수 (11/27, 이미 검수한 줄과 겹치지 않음)
    review |= {r["label_id"]: r for r in _read(LABELS / "review_v1e_result.json") if r.get("verdict")}
    review = {k: r for k, r in review.items() if r.get("verdict") and r["verdict"] != "anomaly"}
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
    # 완전 일치(기본)·부분 일치(보조)를 정답 1개 이하 / 2개 이상 줄로 나눠서
    out["rules_by_gold_size"] = summary([(x.project_ids, g["gold"]) for x, g in zip(rule, gold)])
    out["ai_by_gold_size"] = summary([(ids(g["ai"]["ai_project_ids"]) if g["ai"]["ai_project_ids"] or g["ai"]["ai_category"] else None,
                                       g["gold"]) for g in gold])
    out = {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}
    (Path(__file__).parent / "results/gold_v1.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k, v in out.items():
        print(f"{k:<24} {v}")


if __name__ == "__main__":
    main()
