"""Official MCP SDK stdio client. Processes inherit a trusted session binding."""
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from .domain import audit
from .store import Conflict

TOOLS = {
    "assessment": {"get_assessment_context", "get_performance_summary", "search_questions", "get_question"},
    "hint": {"get_hint_context", "record_hint"},
}


class ToolsClient:
    def __init__(self, session, role):
        self.session, self.role = session, role

    async def call(self, name, **arguments):
        if name not in TOOLS[self.role]:
            raise PermissionError("Tool is outside this agent's allowlist")
        started = time.monotonic()
        result = await self.session.call_tool(name, arguments)
        audit(self.role, "tool_called", tool=name, outcome="error" if result.isError else "ok",
              latencyMs=round((time.monotonic() - started) * 1000))
        if result.isError:
            # Do not echo server internals into the model or public API.
            raise ValueError(f"MCP tool {name} rejected the request")
        # Lists are returned as multiple JSON text blocks by FastMCP v1.
        structured = getattr(result, "structuredContent", None)
        if structured is not None:
            parsed = structured.get("result", structured)
            if isinstance(parsed, dict) and parsed.get("error") == "state_conflict":
                raise Conflict("Question changed while generating guidance")
            return parsed
        parts = [json.loads(block.text) for block in result.content if block.type == "text"]
        if name == "search_questions":
            return parts[0] if len(parts) == 1 and isinstance(parts[0], list) else parts
        if len(parts) != 1:
            raise ValueError("Unexpected MCP tool response")
        if isinstance(parts[0], dict) and parts[0].get("error") == "state_conflict":
            raise Conflict("Question changed while generating guidance")
        return parts[0]


@asynccontextmanager
async def connect(role, user_id, assessment_id, question_id=None):
    if role not in TOOLS:
        raise ValueError("Unknown agent role")
    env = {**os.environ, "CODESENSEI_USER_ID": user_id, "CODESENSEI_ASSESSMENT_ID": assessment_id}
    env.pop("CODESENSEI_QUESTION_ID", None)
    if question_id:
        env["CODESENSEI_QUESTION_ID"] = question_id
    parameters = StdioServerParameters(command=sys.executable,
        args=["-m", f"codesensei_agents.mcp_servers.{role}"], env=env)
    try:
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                inventory = await session.list_tools()
                if {t.name for t in inventory.tools} != TOOLS[role]:
                    raise RuntimeError("Unexpected MCP server tool inventory")
                yield ToolsClient(session, role)
    except BaseExceptionGroup as group:
        # AnyIO task groups wrap application errors. Preserve their HTTP/domain meaning.
        error = group
        while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        if isinstance(error, Exception) and not isinstance(error, BaseExceptionGroup):
            raise error from group
        raise
