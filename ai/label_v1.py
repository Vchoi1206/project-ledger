# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m ai.label_v1   (LLM 100회, Batch)
# v1.csv 100줄에 AI 1차 라벨 → 생성기 정답과 다른 줄 + 같은 줄 중 무작위 30줄을 검수 화면으로
import csv
import json
import random
import sys
from datetime import date
from pathlib import Path

from ai.context import World
from ai.judge import build_messages, request_body, validate
from ai.llm import check_budget, log_cost, run_batch
from data.generator.generate import generate

MODEL = "gpt-6.1-terra"
LABELS = Path(__file__).resolve().parents[1] / "data/labels"


def write_html(review, out=LABELS / "review_v1.html", key="review_v1"):
    html = (Path(__file__).parent / "review_template.html").read_text(encoding="utf-8")
    html = html.replace('const KEY = "review_v1"', f'const KEY = "{key}"')
    from data.generator.world import build_projects
    projects = [{"id": p["id"], "name": p["name"]} for p in build_projects()]
    html = html.replace("/*PROJECTS*/[]", json.dumps(projects, ensure_ascii=False))
    out.write_text(html.replace("/*DATA*/[]", json.dumps(review, ensure_ascii=False)), encoding="utf-8")


def rebuild_html():
    """LLM을 다시 부르지 않고 저장해 둔 ai_v1.json으로 검수 화면만 다시 만든다"""
    rows = json.loads((LABELS / "ai_v1.json").read_text())
    differ = [r for r in rows if r["differs"]]
    same = [r for r in rows if not r["differs"]]
    write_html(differ + random.Random(42).sample(same, min(30, len(same))))


def main():
    if "--html-only" in sys.argv:
        return rebuild_html()
    rows = list(csv.DictReader(open(LABELS / "v1.csv", encoding="utf-8-sig")))
    w = World(generate(42))
    persons = {v: k for k, v in w.persons.items()}  # 이름 → ID (표에는 이름만 있음)
    logs = {lid: person for lid, person, _, _ in w.data["logs"]}
    cands = w.all_candidates()
    allowed = [c["id"] for c in cands]
    bodies = {}
    for r in rows:
        person = logs[int(r["log_id"])]
        bodies[r["label_id"]] = request_body(MODEL, build_messages(
            r["line_text"], r["work_date"], cands, w.member_of(person, date.fromisoformat(r["work_date"]))))
    print(f"예상 호출 {len(bodies)}회, 누적+예상 {check_budget(len(bodies) * 3):,.0f}원")
    out = run_batch(bodies, "label_v1")
    tin = sum(v[1] for v in out.values()); tout = sum(v[2] for v in out.values())
    print(f"실제 비용 {log_cost('label_v1', MODEL, 'batch', len(out), tin, tout):,.0f}원")

    for r in rows:
        res, err = validate(out.get(r["label_id"], (None,))[0], allowed)
        r["ai_project_ids"] = ";".join(map(str, sorted(res["project_ids"]))) if res else ""
        r["ai_category"] = res["category"] if res else ""
        r["ai_confidence"] = res["confidence"] if res else ""
        r["ai_reason"] = res["reason"] if res else f"검증 실패: {err}"
        gen = ";".join(sorted(r["suggested_project_ids"].split(";"))) if r["suggested_project_ids"] else ""
        r["differs"] = (not res) or r["ai_project_ids"] != gen or r["ai_category"] != r["suggested_category"]
    differ = [r for r in rows if r["differs"]]
    same = [r for r in rows if not r["differs"]]
    review = differ + random.Random(42).sample(same, min(30, len(same)))
    names = {p["id"]: p["name"] for p in w.projects}
    for r in review:
        for k in ("ai_project_ids", "suggested_project_ids"):
            r[k + "_names"] = " | ".join(names[int(i)] for i in r[k].split(";") if i) or "프로젝트 없음"
    (LABELS / "ai_v1.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    write_html(review)
    print(f"다름 {len(differ)}줄 + 무작위 {len(review) - len(differ)}줄 = 검수 {len(review)}줄")


if __name__ == "__main__":
    main()
