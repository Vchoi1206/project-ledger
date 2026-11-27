# AI 초안, 검토: 최다정 (2026-11-27)
# 착수 초안 검사 (코드, LLM 아님). 실패(errors)면 초안을 다시 쓰고, 경고(warnings)는 사람에게 보여 준다.
import math
from collections import Counter

# 유형별 필수 역할과 최소 인원. 최다정 확정 (2026-11-27) (DB 역할은 pm/member 두 개뿐, ADR 010)
REQUIRED_ROLES = {
    "event":   {"pm": 1, "member": 2},
    "special": {"pm": 1, "member": 2},
    "regular": {"pm": 1, "member": 1},
    "urgent":  {"pm": 1},
}
BUSY_TOP = 0.10   # 기간 중 추정 투입 시간 상위 10%


def busy_people(load):
    """workload 결과 → {person_id: 시간}. 상위 10%(올림, 최소 1명). 0시간은 제외"""
    rows = sorted((r for r in load if r["est_hours"] > 0), key=lambda r: -r["est_hours"])
    n = math.ceil(len(rows) * BUSY_TOP)
    return {r["person_id"]: r["est_hours"] for r in rows[:n]}


def check(draft, load):
    errors, warnings = [], []
    roles = Counter(m["role"] for m in draft["members"])
    for role, need in REQUIRED_ROLES.get(draft["type_code"], {"pm": 1}).items():
        if roles[role] == 0:
            errors.append(f"필수 역할 누락: {role}")
        elif roles[role] < need:
            errors.append(f"필수 역할 부족: {role} {roles[role]}명 / 필요 {need}명")
    for pid, n in Counter(m["person_id"] for m in draft["members"]).items():
        if n > 1:
            errors.append(f"중복 인원: person {pid}")
    busy = busy_people(load)
    for m in draft["members"]:
        if m["person_id"] in busy:
            warnings.append(f"부하 상위 10% 포함: person {m['person_id']} ({busy[m['person_id']]:.1f}시간)")
    return {"ok": not errors, "errors": errors, "warnings": warnings}
