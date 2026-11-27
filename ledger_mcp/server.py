# AI 초안, 검토: 최다정 (2026-11-27)
# 읽기 전용 MCP 서버. 실행: python -m ledger_mcp.server
# 누가 보는지(권한)는 환경 변수로 정한다. 도구 인자로 받지 않아서 LLM이 권한을 바꿀 수 없다.
import os
import sqlite3
from datetime import date

from mcp.server.mcpserver import MCPServer

from ledger_mcp import calc, prepare_db
from ledger_mcp import metrics as m
from ledger_mcp import queries as q

mcp = MCPServer("project-ledger", instructions="가상 업무 기록 조회(읽기 전용). 숫자는 도구 결과만 인용할 것.")


def _viewer():
    return q.Viewer(int(os.environ.get("LEDGER_PERSON_ID", "1")), os.environ.get("LEDGER_ROLE", "member"))


def _db():
    return os.environ.get("LEDGER_DB", "data/generated/mcp_demo.db")


def _conn():
    path = _db()
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)  # ro: 쓰기 시도는 DB가 거절


@mcp.tool()
def project_status() -> list[dict]:
    """프로젝트별 현황.
    돌려주는 것: 진행 상태, 연결된 줄 수, 명단 인원(planned_members)과 실제 기록한 인원(logged_people),
      PM, 미확정 줄 수, 마지막 기록일, 추정 진행 단계(stage, "(추정)" 표시)와 그 근거 줄 수.
    언제: "지금 진행 중인 프로젝트 뭐 있어?", "정기 공연 6월은 어느 단계야?"
    먼저 부를 도구: 없음. project_id를 찾는 출발점이다.
    쓰면 안 되는 경우: 사람별 부하나 시간 → workload. 원문 확인 → recent_logs / evidence."""
    with _conn() as c:
        return q.project_status(c, _viewer(), today=date.today().isoformat())


@mcp.tool()
def workload(start: str, end: str, unit: str = "person") -> list[dict]:
    """기간(YYYY-MM-DD) 안의 부하. unit="person"(사람별) 또는 "team"(현재 소속 팀별 합계).
    돌려주는 것: 기록 수, 업무 줄 수, 추정 투입 시간(est_hours, 그중 프로젝트 est_project_hours),
      프로젝트 투입 일수, 프로젝트 수, 공통 업무 비율, 출퇴근 미입력 비율. 전부 "일지 기반 추정".
    언제: "이번 달 우리 팀에서 누가 제일 바빴어?", "11월 팀별 프로젝트 투입 시간 비교해 줘"
    먼저 부를 도구: 없음 (기간만 있으면 된다).
    쓰면 안 되는 경우: 출퇴근 시각·지각 확인 등 근태 감시 (출퇴근 시각은 주지 않는다).
      프로젝트 하나의 현황 → project_status."""
    with _conn() as c:
        return q.workload(c, _viewer(), start, end, unit)


@mcp.tool()
def recent_logs(project_id: int, limit: int = 10) -> list[dict]:
    """프로젝트에 연결된 최근 업무 기록 원문 (최신순, 최대 50).
    언제: "AI 컨퍼런스 최근에 뭐 했어?", "다큐 4화 요즘 기록 보여 줘"
    먼저 부를 도구: project_id를 모르면 project_status부터.
    쓰면 안 되는 경우: 숫자 집계(줄 수, 인원, 시간) → project_status나 workload. 원문을 세서 숫자를 만들지 말 것."""
    with _conn() as c:
        return q.recent_logs(c, _viewer(), project_id, min(limit, 50))


@mcp.tool()
def evidence(project_id: int) -> list[dict]:
    """프로젝트 숫자와 추정 단계의 근거 줄: 날짜, 줄 원문, 연결 방법, 확신도, 확정 상태, 그 줄이 가리키는 단계.
    언제: "이 프로젝트가 왜 '제작' 단계로 나와?", "연결이 맞는지 확인할 줄 보여 줘"
    먼저 부를 도구: project_status (project_id와 숫자를 먼저 보고 근거를 확인).
    쓰면 안 되는 경우: 최근 활동 요약 → recent_logs. 집계 → project_status."""
    with _conn() as c:
        return q.evidence(c, _viewer(), project_id)


@mcp.tool()
def metrics(metric: str, group_by: list[str] = [], start: str | None = None, end: str | None = None,
            name_contains: str | None = None, type_code: str | None = None, year: int | None = None,
            team: str | None = None) -> list[dict]:
    """정의가 고정된 지표를 원하는 묶음으로 조회한다. 정의: docs/지표정의.md. 전부 "일지 기반 추정".
    metric: est_hours(추정 투입 시간) / logged_people(실제 기록 인원) / planned_members(명단 인원)
      / lines(업무 줄 수) / work_days(투입 일수: 사람×날짜) / common_ratio(공통 업무 비율)
    group_by: project / team / person / month / category / project_type 중 최대 2개. 비우면 전체 합계.
    조건: start·end(YYYY-MM-DD, 기록 날짜), name_contains(프로젝트 이름 일부), type_code, year(프로젝트 이름 앞 연도), team(팀 이름).
    언제: "수료식 해마다 인원 변동", "정기 공연 평균 시간", "팀별 월간 회의 줄 수" 같은 비교·추이·조합 질문.
      평균·차이·비율은 이 결과 숫자를 calculate에 넣어 계산한다.
    먼저 부를 도구: 없음. 프로젝트 이름을 모르면 project_status로 이름을 확인.
    쓰면 안 되는 경우: 출퇴근 시각·근태 확인. 원문 확인 → recent_logs / evidence.
      planned_members는 group_by가 project/project_type일 때만, common_ratio는 프로젝트 묶음·조건 없이만."""
    f = {k: v for k, v in dict(start=start, end=end, name_contains=name_contains, type_code=type_code,
                                year=year, team=team).items() if v is not None}
    with _conn() as c:
        return m.metrics(c, _viewer(), metric, group_by, **f)


@mcp.tool()
def calculate(expression: str) -> float:
    """식 하나를 계산한다: + - * / 괄호, avg(), sum(), min(), max()만.
    예: "avg(120.5, 98.0, 87.5)", "(33 - 29) / 29 * 100"
    숫자는 앞 도구 결과에 있는 값만 쓴다. 머리로 계산하지 말고 이 도구를 쓴다."""
    return calc.calculate(expression)


if __name__ == "__main__":
    if os.path.exists(_db()):
        prepare_db.ensure(_db())   # 3년치 ledger.db: 빠진 표·줄·연결을 규칙으로 채움 (이미 있으면 그대로)
    mcp.run()  # stdio
