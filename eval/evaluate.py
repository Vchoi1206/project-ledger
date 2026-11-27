# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.evaluate
# 기준선을 단계별로 켜 가며 프로젝트 연결 정확도와 업무 분류 정확도를 따로 잰다 (ADR 003).
import json
import random
from collections import Counter
from datetime import date
from pathlib import Path

from core.category import classify
from core.rules import STAGES, Matcher
from data.generator.generate import generate
from eval.metrics import summary

OUT = Path(__file__).parent / "results"
SAMPLE = 20000   # 60만 줄 중 무작위 표본 (시드 고정)


def load(seed=42, n=SAMPLE):
    data = generate(seed)
    logs = {lid: (person, date.fromisoformat(day)) for lid, person, day, _ in data["logs"]}
    # 참여자 기준 (명세 8장, ADR 006): 그날 프로젝트에 참여 중인 사람이 쓴 줄에서 뽑는다.
    # 전체에서 뽑으면 89%가 공통 업무라 어려운 사례가 거의 안 남는다
    pool = [a for a in data["answers"] if a["writer_active"]]
    rows = random.Random(seed).sample(pool, n)
    for r in rows:
        r["person_id"], r["date"] = logs[r["log_id"]]
        r["gold"] = frozenset(int(x) for x in r["project_ids"].split(";") if x)
    return data, rows


PATTERN_NAMES = {2: "철자", 4: "동의어", 6: "줄임말", 8: "영어·한글", 10: "회차·기수"}


def error_type(r, res):
    """틀린 줄을 원인별로 묶는다 (생성기가 남긴 사례 정보를 이용)"""
    mods, pat = r["modifiers"], r["alias_pattern"]
    if res.project_ids is None:
        if r["line_kind"] == "noname":
            return "못 정함: 이름 없음 + 참여 프로젝트 여러 개"
        if "multi" in mods:
            return "못 정함: 한 줄 두 이름 중 일부만 앎"
        if "typo" in mods:
            return "못 정함: 오타"
        if pat and int(pat) in PATTERN_NAMES:
            return f"못 정함: 사전에 없는 별칭 ({PATTERN_NAMES[int(pat)]})"
        return "못 정함: 기타 (" + res.reason + ")"
    if "relative" in mods:
        return "오답: 상대 표현" + (" + 오타" if "typo" in mods else "")
    if "wrapup" in mods:
        return "오답: 연도 경계 (작년 마무리 vs 올해 프로젝트)"
    if "typo" in mods or (pat and int(pat) in PATTERN_NAMES):
        return "오답: 모르는 이름이라 참여 정보로 추정"
    return "오답: 기타 (" + res.method + ")"


def score(rows, results):
    n = len(rows)
    decided = [(r, x) for r, x in zip(rows, results) if x.project_ids is not None]
    right = sum(x.project_ids == r["gold"] for r, x in decided)
    return dict(n=n, coverage=round(len(decided) / n, 4), accuracy=round(right / n, 4),
                precision_decided=round(right / max(len(decided), 1), 4),
                by_gold_size=summary([(x.project_ids, r["gold"]) for r, x in zip(rows, results)]))


def by_bucket(rows, results):
    out = {}
    for key in ("common", "official", "alias", "noname", "multi", "wrapup", "relative", "typo"):
        idx = [i for i, r in enumerate(rows)
               if (key in r["modifiers"]) or (r["line_kind"] == key and not r["modifiers"])]
        if idx:
            out[key] = round(sum(results[i].project_ids == rows[i]["gold"] for i in idx) / len(idx), 3)
    return out


def run(rows, data, stages):
    m = Matcher(data["projects"], data["members"], stages)
    return [m.match(r["line_text"], r["date"], r["person_id"]) for r in rows]


def main():
    data, rows = load()
    OUT.mkdir(exist_ok=True)
    report = {"sample": len(rows), "stages": []}
    for k in range(1, len(STAGES) + 1):
        stages = STAGES[:k]
        res = run(rows, data, stages)
        s = score(rows, res) | {"stage": "+".join(stages), "by_bucket": by_bucket(rows, res)}
        report["stages"].append(s)
        print(f"{s['stage']:<34} 결정 {s['coverage']:.1%}  정답 {s['accuracy']:.1%}  "
              f"결정한 것 중 정답 {s['precision_decided']:.1%}")
    g = s["by_gold_size"]
    print(f"  정답 1개 이하 {g['single']['n']}줄: 완전 {g['single']['exact']:.1%} 부분 {g['single']['overlap']:.1%} | "
          f"정답 2개 이상 {g['multi']['n']}줄: 완전 {g['multi']['exact']:.1%} 부분 {g['multi']['overlap']:.1%}")
    errors = Counter(error_type(r, x) for r, x in zip(rows, res) if x.project_ids != r["gold"])
    report["errors"] = dict(errors.most_common())
    cat = sum(classify(r["line_text"]) == r["category_code"] for r in rows) / len(rows)
    report["category_accuracy"] = round(cat, 4)
    print(f"업무 분류 정확도 {cat:.1%}")
    for e, c in errors.most_common():
        print(f"  {c:>5}  {e}")
    (OUT / "baseline.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
