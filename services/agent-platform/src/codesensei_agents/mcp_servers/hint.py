"""Question-scoped context and conditional hint persistence."""
from mcp.server.fastmcp import FastMCP
from .common import bound_tools
from ..store import Conflict

mcp = FastMCP("Code Sensei Hint")


@mcp.tool()
def get_hint_context() -> dict:
    """Read the active question, latest submission/result, prior hints and permitted tier."""
    return bound_tools().get_hint_context()


@mcp.tool()
def record_hint(text: str, request_id: str, prompt_hash: str, revision: int) -> dict:
    """Commit host-validated guidance at the server-computed tier using a context revision.

    The trusted agent host calls this after generation; it is not a model-selected tool.
    """
    try:
        return bound_tools().record_hint(text, request_id, prompt_hash, revision)
    except Conflict:
        return {"error": "state_conflict"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
