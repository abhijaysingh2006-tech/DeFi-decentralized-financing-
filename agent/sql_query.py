"""Safe structured read-only SQL query layer for Risk Copilot (query_data tool)."""

import asyncio
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from agent.security import sanitize_untrusted_data
from risk_engine.db import get_async_session_factory

ALLOWED_TABLES = frozenset({"positions", "oracle_feeds", "protocol_metrics", "alerts"})
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|EXEC|EXECUTE|VACUUM|UNION|INTO\s+OUTFILE)\b",
    re.IGNORECASE,
)
_TABLE_REF_RE = re.compile(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.IGNORECASE)
_LIMIT_RE = re.compile(r"\bLIMIT\s+(\d+)\b", re.IGNORECASE)


def validate_and_rewrite_sql(sql: str, max_limit: int = 500) -> str:
    """Validate that SQL is a single read-only SELECT against allowlisted tables and wrap with data_source filter."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty SQL query.")
    if ";" in cleaned or "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        raise ValueError("Multi-statement queries and SQL comments are not allowed.")
    if not re.match(r"^SELECT\b", cleaned, re.IGNORECASE):
        raise ValueError("Only SELECT queries are allowed.")
    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise ValueError("Write or DDL keywords are not allowed in query_data.")

    tables = _TABLE_REF_RE.findall(cleaned)
    if not tables:
        raise ValueError("Query must specify a FROM table from the allowlist.")
    for tbl in tables:
        if tbl.lower() not in ALLOWED_TABLES:
            raise ValueError(f"Table '{tbl}' is not in the allowlist: {sorted(ALLOWED_TABLES)}.")

    # Determine capped LIMIT
    lim_match = _LIMIT_RE.search(cleaned)
    cap = min(max_limit, int(lim_match.group(1))) if lim_match else 50
    if lim_match:
        cleaned = _LIMIT_RE.sub("", cleaned).strip()

    # Enforce data_source = :data_source at the outer query level if single table, or via CTE/subquery filter
    # Because every allowlisted table has a `data_source` column, wrapping with outer WHERE is safe when data_source is selected,
    # or even cleaner: inject data_source = :data_source in the inner query if no WHERE exists, else AND.
    # For single-table SELECT without JOIN, wrap as:
    # SELECT * FROM (SELECT ... ) AS _q LIMIT :lim — wait: inner query might not project data_source!
    # So we inject `data_source = :data_source` right into the WHERE clause (or before GROUP BY / ORDER BY / end).
    clause_split = re.search(r"\b(GROUP\s+BY|HAVING|ORDER\s+BY)\b", cleaned, re.IGNORECASE)
    head = cleaned[: clause_split.start()].strip() if clause_split else cleaned
    tail = cleaned[clause_split.start() :].strip() if clause_split else ""

    if re.search(r"\bWHERE\b", head, re.IGNORECASE):
        head = re.sub(r"\bWHERE\b", "WHERE data_source = :data_source AND (", head, count=1, flags=re.IGNORECASE) + ")"
    else:
        head = f"{head} WHERE data_source = :data_source"

    return f"{head} {tail} LIMIT {cap}".strip()


async def run_safe_query(
    sql: str,
    data_source: str,
    session_factory: Any = None,
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Execute a validated read-only SELECT filtered by data_source with a 3s timeout."""
    rewritten = validate_and_rewrite_sql(sql)
    sf = session_factory or get_async_session_factory()
    now = datetime.now(UTC)

    async def _exec() -> list[dict[str, Any]]:
        async with sf() as session:
            result = await session.execute(text(rewritten), {"data_source": data_source})
            keys = list(result.keys())
            out_rows: list[dict[str, Any]] = []
            for row in result.fetchall():
                item: dict[str, Any] = {}
                for k, v in zip(keys, row, strict=False):
                    if isinstance(v, datetime):
                        item[k] = v.isoformat()
                    elif isinstance(v, str):
                        item[k] = sanitize_untrusted_data(v, max_len=200)
                    else:
                        item[k] = v
                out_rows.append(item)
            return out_rows

    rows = await asyncio.wait_for(_exec(), timeout=timeout_s)
    return {
        "data_source": data_source,
        "as_of": now.isoformat(),
        "row_count": len(rows),
        "rows": rows,
        "coverage": "Filtered strictly by active data_source",
    }
