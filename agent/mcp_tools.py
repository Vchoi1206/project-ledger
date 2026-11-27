# AI 초안, 검토: 최다정 (2026-11-27)
# MCP 서버 도구 → LangChain 도구 변환기. langchain-mcp-adapters가 mcp 1.x만 지원해서 직접 둔다 (ADR 013).
# 서버는 stdio 자식 프로세스. 권한은 여기서 넣는 환경 변수로만 정해진다.
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from langchain_core.tools import StructuredTool
from mcp import ClientSession, StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]


# 서버 실행에 필요한 값만 넘긴다. OPENAI_API_KEY 같은 비밀값은 서버로 가지 않는다
PASS_ENV = ("PATH", "PYTHONPATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")


def server_env(role, person_id, db=None):
    env = {k: os.environ[k] for k in PASS_ENV if k in os.environ}
    env |= {"LEDGER_ROLE": role, "LEDGER_PERSON_ID": str(person_id)}
    if os.environ.get("LEDGER_TODAY"):
        env["LEDGER_TODAY"] = os.environ["LEDGER_TODAY"]        # 평가·테스트에서 '오늘' 고정
    if db or os.environ.get("LEDGER_DB"):
        env["LEDGER_DB"] = str(db or os.environ["LEDGER_DB"])
    return env


def server_params(role, person_id, db=None):
    env = server_env(role, person_id, db)
    return StdioServerParameters(command=sys.executable, args=["-m", "ledger_mcp.server"],
                                 env=env, cwd=ROOT)


def to_langchain(session, tool, guard):
    async def call(**args):
        if (blocked := guard()):                 # 호출 한도를 넘으면 서버에 안 보낸다
            return blocked
        res = await session.call_tool(tool.name, args)
        text = "\n".join(c.text for c in res.content if getattr(c, "type", "") == "text")
        return ("도구 오류: " + text) if res.is_error else text
    return StructuredTool(name=tool.name, description=tool.description or "",
                          args_schema=tool.input_schema, coroutine=call)


@asynccontextmanager
async def ledger_tools(role, person_id, guard=lambda: None, db=None):
    """with 안에서만 서버가 살아 있다. 도구 목록은 서버가 주는 것 그대로 쓴다."""
    async with stdio_client(server_params(role, person_id, db)) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            listed = await s.list_tools()
            yield [to_langchain(s, t, guard) for t in listed.tools]
