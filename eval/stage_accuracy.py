# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.stage_accuracy  → 진행 단계 추정(R-08) 정확도
# 프로젝트마다 기간 안 매주 금요일에, 그날까지 정답 연결된 줄로 단계를 추정해 생성기 정답 단계와 비교
import json
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

from core.stages import estimate
from data.generator.generate import generate
from data.generator.logs import stage_of


def main():
    data = generate(42)
    day_of = {lid: d for lid, _p, d, _t in data["logs"]}
    lines = defaultdict(list)
    for a in data["answers"]:
        ps = [x for x in a["project_ids"].split(";") if x]
        if len(ps) > 1:
            continue        # R-08 보충: 두 프로젝트 공통 줄은 한쪽 단계만 말하므로 근거에서 뺀다
        for pid in ps:
            lines[int(pid)].append((day_of[a["log_id"]], a["line_text"]))
    res, by_type = Counter(), defaultdict(Counter)
    for p in data["projects"]:
        d = p["start"] + timedelta(days=(4 - p["start"].weekday()) % 7)
        while d <= p["end"]:
            est = estimate([x for x in lines[p["id"]] if x[0] <= d.isoformat()], p["type"])
            true = stage_of(p, d)
            k = "없음" if est is None else "맞음" if est[0] == true else "늦게 봄" if est[0] > true else "이르게 봄"
            res[k] += 1; by_type[p["type"]][k] += 1
            d += timedelta(days=7)
    n = sum(res.values())
    out = {"n": n, **{k: round(v / n, 3) for k, v in res.items()},
           "by_type": {t: round(c["맞음"] / sum(c.values()), 3) for t, c in by_type.items()}}
    (Path(__file__).parent / "results/stage_accuracy.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(out)


if __name__ == "__main__":
    main()
