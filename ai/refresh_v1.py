# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m ai.refresh_v1   (생성기 수정 뒤, 바뀐 줄만 LLM 재라벨 + 재검수 화면)
# - v1.csv의 줄 본문·원문·생성기 정답을 새 데이터로 갱신 (label_id, 사례, weight는 그대로)
# - 바뀐 줄 중 이미 검수한 줄 → review_v1d.html (2026-11-27 진행 단계 키워드로 업무 표현이 바뀜, ADR 008)
# - 안 바뀐 줄의 기존 검수 결과는 그대로 쓴다 (eval/gold.py가 v1 + v1b를 합침)
import csv
import json
import random
from datetime import date

from ai.context import World
from ai.judge import build_messages, request_body, validate
from ai.label_v1 import LABELS, MODEL, write_html
from ai.llm import check_budget, log_cost, run_batch
from data.generator.generate import generate


def main():
    path = LABELS / "v1.csv"
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    w = World(generate(42))
    ans = {(a["log_id"], a["line_no"]): a for a in w.data["answers"]}
    raw = {lid: (person, text) for lid, person, _, text in w.data["logs"]}
    changed = []
    for r in rows:
        a = ans[(int(r["log_id"]), int(r["line_no"]))]
        r["raw_text"] = raw[int(r["log_id"])][1]
        if a["line_text"] != r["line_text"]:
            ids = [int(x) for x in a["project_ids"].split(";") if x]
            r.update(line_text=a["line_text"], suggested_project_ids=a["project_ids"],
                     suggested_category=a["category_code"],
                     suggested_project_names=" | ".join(w.by_id[i]["name"] for i in ids))
            changed.append(r)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader(); wr.writerows(rows)

    cands = w.all_candidates(); allowed = [c["id"] for c in cands]
    bodies = {r["label_id"]: request_body(MODEL, build_messages(
        r["line_text"], r["work_date"], cands,
        w.member_of(raw[int(r["log_id"])][0], date.fromisoformat(r["work_date"])))) for r in changed}
    print(f"바뀐 줄 {len(changed)}개 → 예상 호출 {len(bodies)}회, 누적+예상 {check_budget(len(bodies) * 3):,.0f}원")
    out = run_batch(bodies, "refresh_v1")
    print(f"실제 비용 {log_cost('refresh_v1', MODEL, 'batch', len(out), sum(v[1] for v in out.values()), sum(v[2] for v in out.values())):,.0f}원")

    ai = {r["label_id"]: r for r in json.loads((LABELS / "ai_v1.json").read_text())}
    # 이미 검수한 줄 중 바뀐 줄만 다시 검수 (검수 안 한 줄은 정답에 안 쓰므로 AI 라벨만 갱신)
    was_review = {r["label_id"] for f in ("review_v1_result.json", "review_v1c_result.json")
                  for r in json.loads((LABELS / f).read_text()) if r.get("verdict")}
    names = {p["id"]: p["name"] for p in w.projects}
    review = []
    for r in changed:
        res, err = validate(out.get(r["label_id"], (None,))[0], allowed)
        x = dict(r)
        x["ai_project_ids"] = ";".join(map(str, sorted(res["project_ids"]))) if res else ""
        x["ai_category"] = res["category"] if res else ""
        x["ai_confidence"] = res["confidence"] if res else ""
        x["ai_reason"] = res["reason"] if res else f"검증 실패: {err}"
        gen = ";".join(sorted(x["suggested_project_ids"].split(";"))) if x["suggested_project_ids"] else ""
        x["differs"] = (not res) or x["ai_project_ids"] != gen or x["ai_category"] != x["suggested_category"]
        x["changed"] = True
        for k in ("ai_project_ids", "suggested_project_ids"):
            x[k + "_names"] = " | ".join(names[int(i)] for i in x[k].split(";") if i) or "프로젝트 없음"
        ai[r["label_id"]] = x
        if r["label_id"] in was_review:
            review.append(x)
    (LABELS / "ai_v1.json").write_text(json.dumps(list(ai.values()), ensure_ascii=False, indent=1))
    (LABELS / "changed_v1d.json").write_text(json.dumps(sorted(r["label_id"] for r in changed)))
    write_html(review, LABELS / "review_v1d.html", "review_v1d")
    print(f"재검수 {len(review)}줄 → review_v1d.html")


if __name__ == "__main__":
    main()
