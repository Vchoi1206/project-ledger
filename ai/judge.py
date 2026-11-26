# AI 초안, 검토: 최다정 (2026-11-27)
# LLM 판정: 규칙이 못 정한 줄 하나 → 프롬프트 → JSON → 검증 → 결과 (README "LLM은 DB에 직접 쓰지 않음")
import json

CATEGORIES = ["meeting", "report", "study", "admin", "planning", "production",
              "event_ops", "promotion", "other"]

SCHEMA = {  # OpenAI 구조화 출력(strict)으로 강제하고, 받은 뒤에 validate()로 한 번 더 검사
    "type": "object", "additionalProperties": False,
    "required": ["project_ids", "category", "confidence", "reason"],
    "properties": {
        "project_ids": {"type": "array", "items": {"type": "integer"}},
        "category": {"type": "string", "enum": CATEGORIES},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
    },
}

SYSTEM = """너는 업무 기록 한 줄을 프로젝트에 연결하는 판정기다.
규칙:
- 후보 목록에 있는 프로젝트 ID만 고른다. 공통 업무(보고서 작성, 교육 수강, 메일 정리 등)면 빈 배열.
- 한 줄에 프로젝트가 둘 이상이면 모두 고른다.
- 연도 없는 이름은 기록 날짜에 진행 중인 프로젝트로 본다. 종료 뒤 3주 안의 결산·명단 정리·결과보고는 끝난 프로젝트다.
- "작년도"는 기록 날짜의 전년도 프로젝트다.
- 이름이 없으면 작성자가 그날 참여 중인 프로젝트 중에서 업무 내용에 맞는 것을 고른다.
- confidence는 네 답이 맞을 확률(0~1)이다. 애매하면 낮게 적는다.
- category는 업무 성격 하나: meeting 회의, report 보고, study 학습, admin 행정, planning 기획,
  production 제작, event_ops 행사 운영, promotion 홍보, other 기타.
JSON만 답한다."""


def build_messages(line, work_date, candidates, member_of):
    """candidates: [{id, name, start, end}], member_of: 작성자가 그날 참여 중인 프로젝트 ID"""
    cand = "\n".join(f"{c['id']}: {c['name']} ({c['start']}~{c['end']})"
                     + (" [작성자 참여 중]" if c["id"] in member_of else "") for c in candidates)
    user = f"기록 날짜: {work_date}\n기록: {line}\n\n후보 프로젝트:\n{cand}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def request_body(model, messages):
    return {"model": model, "messages": messages,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "link", "strict": True, "schema": SCHEMA}}}


def validate(text, allowed_ids):
    """LLM 답(문자열) → (결과 dict, 오류 문자열 또는 None). 오류면 결과는 None"""
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None, "JSON이 아님"
    if not isinstance(obj, dict) or set(obj) != set(SCHEMA["required"]):
        return None, "칸이 다름"
    ids = obj["project_ids"]
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return None, "project_ids 형식"
    if not set(ids) <= set(allowed_ids):
        return None, f"후보에 없는 ID {sorted(set(ids) - set(allowed_ids))}"
    if obj["category"] not in CATEGORIES:
        return None, "분류 코드"
    c = obj["confidence"]
    if not isinstance(c, (int, float)) or not 0 <= c <= 1:
        return None, "confidence 범위"
    return {"project_ids": frozenset(ids), "category": obj["category"],
            "confidence": float(c), "reason": str(obj["reason"])[:200]}, None
