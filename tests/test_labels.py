# AI 초안, 검토: 최다정 (2026-11-27)
# 검수용 라벨 표가 계획대로 뽑혔는지 확인한다 (검수 전후 모두 통과해야 함)
import csv
from collections import Counter
from pathlib import Path

from data.labels.make_v1 import QUOTA

V1 = Path(__file__).parent.parent / "data/labels/v1.csv"
CATEGORIES = {"meeting", "report", "study", "admin", "planning", "production",
              "event_ops", "promotion", "other"}


def rows():
    return list(csv.DictReader(open(V1, encoding="utf-8-sig")))


def test_100_unique_lines_with_planned_quota():
    r = rows()
    assert len(r) == 100
    assert len({(x["log_id"], x["line_no"]) for x in r}) == 100   # 같은 줄 두 번 뽑지 않음
    assert Counter(x["bucket"] for x in r) == Counter(QUOTA)


def test_line_text_is_in_raw_text():
    assert all(x["line_text"] in x["raw_text"] for x in rows())


def test_reviewed_values_are_valid():
    # 검수하면서 채운 칸이 형식에 맞는지 (비어 있으면 아직 검수 전)
    for x in rows():
        if x["final_category"]:
            assert x["final_category"] in CATEGORIES, x["label_id"]
        if x["final_project_ids"] not in ("", "none"):
            assert all(p.isdigit() for p in x["final_project_ids"].split(";")), x["label_id"]
