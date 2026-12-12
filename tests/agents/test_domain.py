from concurrent.futures import ThreadPoolExecutor
import json
import pytest
from codesensei_agents.domain import BoundTools, fingerprint, save_submission, save_result
from codesensei_agents.store import Conflict, SQLiteStore, state_key


def test_levels_persist_cap_and_idempotency(bound):
    levels = []
    for i in range(4):
        context = bound.get_hint_context()
        hint = bound.record_hint("Think about the property you need to preserve.", str(i), fingerprint("help"), context["revision"])
        levels.append(hint["level"])
    assert levels == [1, 2, 3, 3]
    restarted = BoundTools(SQLiteStore(bound.store.path), bound.catalog, "alice", "assessment-1", "1")
    assert len(restarted.get_hint_context()["hints"]) == 4
    assert restarted.record_hint("Different response", "3", fingerprint("help"), 0)["level"] == 3
    assert len(restarted.get_hint_context()["hints"]) == 4
    with pytest.raises(ValueError, match="different prompt"):
        restarted.record_hint("Think again", "3", fingerprint("another prompt"), 0)


def test_wrong_candidate_and_question_rejected(bound):
    with pytest.raises(PermissionError):
        BoundTools(bound.store, bound.catalog, "bob", "assessment-1", "1").get_hint_context()
    with pytest.raises(PermissionError):
        BoundTools(bound.store, bound.catalog, "alice", "assessment-1", "2").get_hint_context()


def test_context_contains_only_allowed_question_data(bound):
    submission_id = save_submission(bound, "print('candidate code')")
    save_result(bound, submission_id, {"passed": 1, "total": 3, "status": "fail", "testAnswers": ["SECRET"],
                                     "stdout": "solution: SECRET", "executionTime": .5})
    context = bound.get_hint_context()
    assert context["code"] == "print('candidate code')"
    assert context["result"]["passed"] == 1
    encoded = json.dumps(context)
    for forbidden in ("testAnswers", "testCases", "SECRET", "starterCode", "performance", "goals"):
        assert forbidden not in encoded


def test_stale_hint_cannot_commit_after_submission(bound):
    revision = bound.get_hint_context()["revision"]
    save_submission(bound, "new code")
    with pytest.raises(Conflict):
        bound.record_hint("Consider what changed", "req", fingerprint("help"), revision)
    assert bound.get_hint_context()["level"] == 1


def test_concurrent_requests_do_not_skip_tier(bound):
    def commit(i):
        try:
            return bound.record_hint("What property should hold?", str(i), fingerprint("help"), 0)["level"]
        except Conflict:
            return "conflict"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(commit, [1, 2]))
    assert sorted(map(str, results)) == ["1", "conflict"]
    assert len(bound.get_hint_context()["hints"]) == 1


def test_execution_summary_is_cross_session_and_idempotent(bound):
    submission_id = save_submission(bound, "candidate code")
    save_result(bound, submission_id, {"passed": 2, "total": 3, "status": "fail"})
    save_result(bound, submission_id, {"passed": 2, "total": 3, "status": "fail"})
    summary = bound.get_performance_summary()
    assert summary["topics"]["Array"] == {"attempts": 1, "passed": 2, "total": 3}
    save_submission(bound, "new code")
    assert bound.get_hint_context()["result"] == {}
    with pytest.raises(Conflict):
        save_result(bound, submission_id, {"passed": 3, "total": 3})


def test_search_enforces_config_and_excludes_served(bound):
    results = bound.search_questions("Array", "easy")
    assert results and all(q["questionId"] != "1" for q in results)
    assert all("testAnswers" not in q and "hints" not in q for q in results)
    with pytest.raises(ValueError):
        bound.search_questions("Graph", "hard")
    with pytest.raises(PermissionError):
        bound.get_question("2")


@pytest.mark.parametrize("text", ["```python\nsolution()\n```", "def solution(nums): return nums", "", "word " * 121])
def test_hint_output_rejects_implementations_and_unbounded_text(bound, text):
    with pytest.raises(ValueError):
        bound.record_hint(text, "request", fingerprint("help"), 0)


def test_document_keys_do_not_collide():
    assert state_key("a:b", "c") != state_key("a", "b:c")
