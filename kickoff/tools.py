# AI 초안, 검토: 최다정 (2026-11-27)
# 과거 사례·부하 조회. ledger_mcp 서버에 MCP 클라이언트로 붙는다.
# Claude Desktop이 쓰던 그 서버를 이번엔 우리 그래프가 Host가 되어 쓴다 ("같은 서버, 다른 Host")
import asyncio
import os
import sys

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def stdio_server(db, person_id=3, role="manager"):
    """서버를 자식 프로세스로 띄우는 설정. 권한은 환경 변수로만 준다 (ADR 005)"""
    return StdioServerParameters(
        command=sys.executable, args=["-m", "ledger_mcp.server"], cwd=ROOT,
        env={"LEDGER_DB": db, "LEDGER_PERSON_ID": str(person_id), "LEDGER_ROLE": role})


def _rows(result):
    if result.is_error:
        raise RuntimeError(f"MCP 도구 오류: {result.content}")
    data = result.structured_content
    return data["result"] if isinstance(data, dict) and "result" in data else data


async def _lookup(server, type_code, start, end):
    async with Client(server) as c:
        projects = _rows(await c.call_tool("project_status", {}))
        load = _rows(await c.call_tool("workload", {"start": start, "end": end}))
    past = [p for p in projects if p["type_code"] == type_code]
    return past, load


def lookup(server, type_code, start, end):
    """server: StdioServerParameters(실제) 또는 MCPServer 객체(테스트, 같은 프로세스)"""
    return asyncio.run(_lookup(server, type_code, start, end))
