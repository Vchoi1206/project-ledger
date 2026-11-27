# AI 초안, 검토: 최다정 (2026-11-27)
# 읽기 전용 MCP 서버. 실행: python -m ledger_mcp.server
# 누가 보는지(권한)는 환경 변수로 정한다. 도구 인자로 받지 않아서 LLM이 권한을 바꿀 수 없다.
import os
import sqlite3
from datetime import date

from mcp.server.mcpserver import MCPServer

from ledger_mcp import queries as q

mcp = MCPServer("project-ledger", instructions="가상 업무 기록 조회(읽기 전용). 숫자는 도구 결과만 인용할 것.")


def _viewer():
    return q.Viewer(int(os.environ.get("LEDGER_PERSON_ID", "1")), os.environ.get("LEDGER_ROLE", "member"))


def _conn():
    path = os.environ.get("LEDGER_DB", "data/generated/mcp_demo.db")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)  # ro: 쓰기 시도는 DB가 거절


@mcp.tool()
def project_status() -> list[dict]:
    """프로젝트별 현황: 진행 상태, 연결된 업무 줄 수, 참여 인원, 미확정 줄 수, 마지막 기록일."""
    with _conn() as c:
        return q.project_status(c, _viewer(), today=date.today().isoformat())


@mcp.tool()
def workload(start: str, end: str) -> list[dict]:
    """기간(YYYY-MM-DD) 안의 사람별 부하: 기록 수, 업무 줄 수, 프로젝트 줄 수, 프로젝트 수."""
    with _conn() as c:
        return q.workload(c, _viewer(), start, end)


@mcp.tool()
def recent_logs(project_id: int, limit: int = 10) -> list[dict]:
    """프로젝트에 연결된 최근 업무 기록 원문 (최신순)."""
    with _conn() as c:
        return q.recent_logs(c, _viewer(), project_id, min(limit, 50))


@mcp.tool()
def evidence(project_id: int) -> list[dict]:
    """프로젝트 숫자의 근거 줄: 연결 방법, 확신도, 확정 상태."""
    with _conn() as c:
        return q.evidence(c, _viewer(), project_id)


if __name__ == "__main__":
    mcp.run()  # stdio
