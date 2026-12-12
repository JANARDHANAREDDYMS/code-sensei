from pathlib import Path
import pytest
from codesensei_agents.catalog import LocalCatalog
from codesensei_agents.domain import BoundTools, create_session, assign_question
from codesensei_agents.store import SQLiteStore

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = Path(__file__).with_name("fixtures") / "questions.json"


@pytest.fixture
def bound(tmp_path, monkeypatch):
    path = str(tmp_path / "state.sqlite3")
    monkeypatch.setenv("CODESENSEI_STORE", "sqlite")
    monkeypatch.setenv("CODESENSEI_SQLITE_PATH", path)
    monkeypatch.setenv("CODESENSEI_QUESTIONS_PATH", str(QUESTIONS))
    store, catalog = SQLiteStore(path), LocalCatalog(QUESTIONS)
    create_session(store, "alice", "assessment-1", ["Array"], ["easy"])
    tools = BoundTools(store, catalog, "alice", "assessment-1", "1")
    assign_question(tools, catalog.get("1"))
    return tools
