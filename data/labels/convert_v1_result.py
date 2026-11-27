# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m data.labels.convert_v1_result
# 검수 결과의 프로젝트 칸(이름·"A / B"·"3;7")을 ID 목록으로 바꿔 저장소에 둔다. 메모 "다중: A + B"는 다중 라벨로
# 남은(검수 안 한) 줄은 review_v1c.html로 다시 만든다
import json
from pathlib import Path

from ai.label_v1 import LABELS, write_html
from data.generator.world import build_projects
from eval.gold import ids, multi_from_note

SRC = Path.home() / "Downloads/review_v1_result.json"


def main():
    names = {p["name"]: p["id"] for p in build_projects()}
    out, todo = [], []
    for r in json.loads(SRC.read_text()):
        if not r.get("verdict"):
            todo.append(r["label_id"])
            continue
        raw = multi_from_note(r.get("note")) or r.get("final_project_ids", "")
        r["final_project_ids"] = sorted(ids(raw, names))
        out.append(r)
        print(f"#{r['label_id']:>3} {raw!s:<40} → {r['final_project_ids']}")
    (LABELS / "review_v1_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    ai = {r["label_id"]: r for r in json.loads((LABELS / "ai_v1.json").read_text())}
    write_html([ai[k] for k in todo], LABELS / "review_v1c.html", "review_v1c")
    print(f"검수 {len(out)}줄 저장, 남은 {len(todo)}줄 → review_v1c.html")


if __name__ == "__main__":
    main()
