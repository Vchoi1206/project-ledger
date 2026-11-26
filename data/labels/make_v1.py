# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m data.labels.make_v1
# 생성기 결과에서 100줄을 뽑아 검수용 표를 만든다. suggested_* 는 생성기 정답(1차 표시),
# final_* 는 최다정이 검수해서 채운다. 검수가 끝난 표가 정답 라벨이다.
import csv
import random
from collections import defaultdict
from datetime import date
from pathlib import Path

from data.generator.generate import generate
from data.generator.logs import active_projects

OUT = Path(__file__).parent / "v1.csv"
SEED = 42
# 사례별 뽑을 줄 수. 어려운 사례를 실제 비율보다 많이 뽑는다 → weight로 실제 비율 복원
QUOTA = {"common": 20, "official": 5, "alias": 20, "noname": 15,
         "multi": 10, "wrapup": 10, "relative": 10, "typo": 10}


def bucket(a):
    """어려운 사례(변형)가 있으면 그것으로, 없으면 줄 종류로 묶는다"""
    for m in ("multi", "relative", "wrapup", "typo"):
        if m in a["modifiers"]:
            return m
    return a["line_kind"]


def main():
    data = generate(SEED)
    projects = {p["id"]: p for p in data["projects"]}
    persons = {pid: name for pid, name, _ in data["persons"]}
    logs = {lid: (person, day, raw) for lid, person, day, raw in data["logs"]}
    by_person = defaultdict(list)
    for pid, person, s, e, _ in data["members"]:
        by_person[person].append((pid, s, e))

    groups = defaultdict(list)
    for a in data["answers"]:
        groups[bucket(a)].append(a)
    rng = random.Random(SEED)
    rows = []
    for b, n in QUOTA.items():
        weight = len(groups[b]) / n          # 이 표본 한 줄이 실제로 대표하는 줄 수
        for a in rng.sample(groups[b], n):
            person, day, raw = logs[a["log_id"]]
            active = active_projects(person, date.fromisoformat(day), by_person, projects)
            ids = [int(x) for x in a["project_ids"].split(";") if x]
            rows.append({
                "label_id": 0, "bucket": b, "weight": round(weight, 1),
                "log_id": a["log_id"], "line_no": a["line_no"], "work_date": day,
                "writer": persons[person], "line_text": a["line_text"], "raw_text": raw,
                "active_projects": " | ".join(f"{p['id']}:{p['name']}({ph})" for p, ph in active),
                "suggested_project_ids": a["project_ids"],
                "suggested_project_names": " | ".join(projects[i]["name"] for i in ids),
                "suggested_category": a["category_code"],
                "final_project_ids": "", "final_category": "", "note": "",
            })
    rng.shuffle(rows)                         # 사례별로 몰려 있으면 검수할 때 답을 짐작하게 된다
    for i, r in enumerate(rows, 1):
        r["label_id"] = i
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:   # -sig: 엑셀에서 한글 안 깨짐
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{OUT} {len(rows)}줄")


if __name__ == "__main__":
    main()
