# AI 초안, 검토: 최다정 (2026-11-27)
# 데모 DB 만들기: python -m ledger_mcp.make_demo_db → data/generated/mcp_demo.db
import sqlite3
from pathlib import Path

from core.stages import seed

ROOT = Path(__file__).parent.parent
OUT = ROOT / "data" / "generated" / "mcp_demo.db"

if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.unlink(missing_ok=True)
    with sqlite3.connect(OUT) as c:
        for f in ("schema.sql", "sample.sql", "mcp_demo.sql"):
            c.executescript((ROOT / "db" / f).read_text(encoding="utf-8"))
        seed(c)   # 진행 단계·키워드 (ADR 008)
    print(OUT)
