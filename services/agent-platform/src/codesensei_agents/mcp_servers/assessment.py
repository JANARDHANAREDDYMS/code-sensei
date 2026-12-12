"""Assessment-only tools; no hint state, execution secrets, or solution fields."""
from mcp.server.fastmcp import FastMCP
from .common import bound_tools

mcp = FastMCP("Code Sensei Assessment")


@mcp.tool()
def get_assessment_context() -> dict:
    """Read allowed topics, difficulties, practice goals, and recent performance."""
    return bound_tools().get_assessment_context()


@mcp.tool()
def get_performance_summary() -> dict:
    """Read this candidate's bounded cross-session topic summary."""
    return bound_tools().get_performance_summary()


@mcp.tool()
def search_questions(topic: str, difficulty: str) -> list[dict]:
    """Find up to 20 unserved questions within the bound assessment configuration."""
    return bound_tools().search_questions(topic, difficulty)


@mcp.tool()
def get_question(question_id: str) -> dict:
    """Retrieve public fields for an allowed question, excluding answers and tests."""
    return bound_tools().get_question(question_id)


if __name__ == "__main__":
    mcp.run(transport="stdio")
