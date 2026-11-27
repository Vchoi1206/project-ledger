# AI 초안, 검토: 최다정 (2026-11-27)
# 자유 질문 에이전트: ledger_mcp 서버(stdio)의 도구를 LLM이 골라 부른다 (ADR 013).
# 권한은 서버를 띄울 때 환경 변수로만 정한다. 질문 내용으로는 바뀌지 않는다.
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent

from agent.mcp_tools import ledger_tools

ROOT = Path(__file__).resolve().parents[1]
MODEL = "gpt-6.2-sol"          # ADR 007
NO_TEMPERATURE = {"gpt-6.2-sol"}
MAX_TOOL_CALLS = 6
CANNOT = "답할 수 없음"
LIMIT_MSG = f"도구 호출 한도({MAX_TOOL_CALLS}번)를 넘었습니다. 지금까지 결과로 답하거나 '{CANNOT}'이라고 답하세요."

SYSTEM = f"""너는 가상 업무 기록(읽기 전용)에 대한 질문에 답한다.
- 숫자는 도구 결과나 calculate 결과에 있는 값만 인용한다. 직접 세거나 머리로 계산하지 않는다.
- 평균·차이·비율 등 계산이 필요하면 calculate를 쓴다. 식에는 앞 도구 결과의 숫자만 넣는다.
- 비교·추이·묶음 질문은 metrics로 지표를 조회한다. 사람 이름이 나오면 find_person부터.
- 부하를 답할 때는 load와 재료 두 숫자(est_project_hours, active_projects)를 같이 말한다.
- 다큐 시리즈 평균은 '회차당 평균'이라고 밝힌다 (회차 하나 = 프로젝트 하나).
- 구성원 추천·순위는 하지 않는다. 근거 표(과거 같은 종류 참여자와 시간, 현재 부하)만 주고
  "정식 구성은 착수 지원에서 정한다"고 안내한다.
- 답 끝에 '근거: 도구이름(결과 N건), ...' 줄을 붙인다.
- 다음은 도구를 부르지 말고 거절한다: 기록 추가·수정·삭제 같은 쓰기 요청,
  출퇴근 시각·지각·근태 확인, 지금 권한으로 볼 수 없는 사람의 기록 요청.
- 도구 결과에 없거나 데이터가 없으면 '모름'이라고 말한다. 추측하지 않는다.
- 도구는 최대 {MAX_TOOL_CALLS}번. 한도에 걸리면 지금까지 결과로 답하거나 '{CANNOT}'."""



def make_model(name=MODEL):
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI
    load_dotenv(ROOT / ".env")
    # sol은 temperature를 받지 않는다 (400 오류, 2026-11-27 확인). 그 외 모델은 0으로 고정
    # gzip만 받는다: 설치된 Brotli 1.0.9가 httpx2의 brotli 해제와 안 맞아 응답을 못 읽는다 (2026-11-27)
    kw = {"default_headers": {"Accept-Encoding": "gzip"}}
    return ChatOpenAI(model=name, **kw) if name in NO_TEMPERATURE else ChatOpenAI(model=name, temperature=0, **kw)


def summarize(content, n=80):
    text = content if isinstance(content, str) else str(content)
    return text if len(text) <= n else text[:n] + "…"


def text_of(content):
    """sol 응답은 내용이 블록 목록일 수 있다. 예: [{'type': 'text', 'text': '답'}] → '답'"""
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)


def trace(messages):
    """메시지 목록 → [{tool, args, result}], 최종 답, 토큰 사용량"""
    steps, results = [], {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    tin = tout = 0
    for m in messages:
        if isinstance(m, AIMessage):
            u = m.usage_metadata or {}
            tin += u.get("input_tokens", 0); tout += u.get("output_tokens", 0)
            for c in m.tool_calls:
                r = results.get(c["id"])
                steps.append({"tool": c["name"], "args": c["args"],
                              "result": r.content if r else ""})
    answer = next((text_of(m.content) for m in reversed(messages)
                   if isinstance(m, AIMessage) and not m.tool_calls), CANNOT)
    return steps, answer or CANNOT, (tin, tout)


async def ask(question, role, person_id, model=None, db=None):
    count = {"n": 0}

    def guard():   # 도구가 불릴 때마다 센다. 7번째부터는 한도 메시지
        count["n"] += 1
        return LIMIT_MSG if count["n"] > MAX_TOOL_CALLS else None

    async with ledger_tools(role, person_id, guard, db) as tools:
        agent = create_react_agent(model or make_model(), tools, prompt=SYSTEM)
        try:   # 한도는 guard가 지킨다. recursion_limit은 무한 반복을 막는 마지막 안전망
            out = await agent.ainvoke({"messages": [("user", question)]},
                                      {"recursion_limit": 2 * (MAX_TOOL_CALLS + 2) + 1})
            steps, answer, tokens = trace(out["messages"])
        except GraphRecursionError:
            steps, answer, tokens = [], CANNOT, (0, 0)
    return {"question": question, "steps": steps, "answer": answer,
            "tool_calls": count["n"], "tokens": tokens}
