# AI 초안, 검토: 최다정 (2026-11-27)
# 초안 노드가 부르는 "초안 작성기". LLM 버전과 가짜(테스트·시연용) 버전이 같은 모양을 돌려준다.
import json

ROLES = ("pm", "member")
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["name", "members", "reason"],
    "properties": {
        "name": {"type": "string"},
        "members": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["person_id", "role"],
            "properties": {"person_id": {"type": "integer"}, "role": {"type": "string", "enum": list(ROLES)}}}},
        "reason": {"type": "string"},
    },
}
SYSTEM = """너는 새 프로젝트 착수 초안을 쓰는 도우미다.
- 과거 같은 유형 사례와 사람별 부하를 보고 명칭과 참여 명단(pm 1명 + member)을 제안한다.
- person_id는 요청의 candidates나 부하 목록에 있는 사람만 쓴다. 부하 목록에 없으면 기간 중 기록이 없는 사람이다. 숫자는 도구 결과만 인용한다.
- 검사 실패나 검토 의견이 있으면 그것을 먼저 고친다. JSON만 답한다."""


def validate(d, known_ids):
    """LLM 답 검사. 문제가 있으면 ValueError → 초안 노드가 검사 실패로 처리"""
    if not isinstance(d.get("name"), str) or not d["name"].strip():
        raise ValueError("name 없음")
    for m in d.get("members", []):
        if m.get("role") not in ROLES or m.get("person_id") not in known_ids:
            raise ValueError(f"잘못된 인원: {m}")
    return d


def prompt(state):
    return json.dumps({"요청": state["request"], "과거 사례": state["past"], "부하": state["load"],
                       "고칠 점": state.get("feedback", [])}, ensure_ascii=False)


def llm_drafter(model="gpt-6.2-sol"):   # ADR 007
    """실제 LLM 버전. 비용이 들어서 모델 비교가 끝난 뒤, 확인 받고 실행한다"""
    from ai.llm import client, log_cost

    def draft(state):
        r = client().chat.completions.create(
            model=model, messages=[{"role": "system", "content": SYSTEM},
                                   {"role": "user", "content": prompt(state)}],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "kickoff", "schema": SCHEMA, "strict": True}})
        log_cost("kickoff", model, "sync", 1, r.usage.prompt_tokens, r.usage.completion_tokens)
        return json.loads(r.choices[0].message.content)
    return draft


def fake_drafter(state):
    """가짜: 첫 초안은 일부러 member를 빠뜨리고, '고칠 점'이 있으면 채운다 (재시도 흐름 시연)"""
    ids = state["request"].get("candidates") or [r["person_id"] for r in state["load"]]
    members = [{"person_id": ids[0], "role": "pm"}]
    if state.get("feedback"):
        members += [{"person_id": p, "role": "member"} for p in ids[1:]]
    return {"name": state["request"]["name_hint"], "members": members, "reason": "가짜 초안"}
