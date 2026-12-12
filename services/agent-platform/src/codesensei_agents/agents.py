"""Bounded agent workflows: load skill, retrieve through MCP, generate, validate, persist."""
import json
import time
from importlib.resources import files
from .client import connect
from .domain import BoundTools, assign_question, fingerprint, validate_hint, audit


def skill(name):
    return files("codesensei_agents").joinpath("skills", f"{name}.md").read_text()


class AssessmentAgent:
    def __init__(self, store, catalog, model):
        self.store, self.catalog, self.model = store, catalog, model

    async def run(self, user_id, assessment_id):
        started = time.monotonic()
        BoundTools(self.store, self.catalog, user_id, assessment_id).session()
        async with connect("assessment", user_id, assessment_id) as tools:
            context = await tools.call("get_assessment_context")
            summary = await tools.call("get_performance_summary")
            raw = await self.model.generate(skill("assessment"),
                {"assessment": context, "historicalPerformance": summary.get("topics", {})}, context.get("goals", ""))
            choice = json.loads(raw)
            if set(choice) != {"topic", "difficulty"} or not all(isinstance(v, str) for v in choice.values()):
                raise ValueError("Invalid assessment recommendation")
            # The server independently enforces configuration and excludes served questions.
            candidates = await tools.call("search_questions", **choice)
            if not candidates:
                raise ValueError("No unserved questions match the recommendation")
            import secrets
            selected = secrets.choice(candidates)
            question = await tools.call("get_question", question_id=selected["questionId"])
        assign_question(BoundTools(self.store, self.catalog, user_id, assessment_id), question, context["revision"])
        audit("assessment", "question_assigned", questionId=question["questionId"],
              latencyMs=round((time.monotonic() - started) * 1000))
        return question


class HintAgent:
    def __init__(self, store, catalog, model):
        self.store, self.catalog, self.model = store, catalog, model

    async def run(self, user_id, assessment_id, question_id, prompt, request_id):
        if not prompt.strip() or len(prompt) > 2000:
            raise ValueError("Hint prompt must contain 1–2000 characters")
        started = time.monotonic()
        bound = BoundTools(self.store, self.catalog, user_id, assessment_id, question_id)
        _, state = bound.current()
        prior = next((h for h in state["hints"] if h["requestId"] == request_id), None)
        if prior:
            if prior["promptHash"] != fingerprint(prompt):
                raise ValueError("Request identifier reused with a different prompt")
            return {k: prior[k] for k in ("text", "level", "requestId")}
        async with connect("hint", user_id, assessment_id, question_id) as tools:
            context = await tools.call("get_hint_context")
            text = await self.model.generate(skill("hint"), context, prompt)
            try:
                text = validate_hint(text)
            except ValueError:
                audit("hint", "output_rejected", requestId=request_id, level=context["level"])
                text = "Let's work through the reasoning together. What property of the input could help you decide your next step?"
            # Persistence is host-directed; the model cannot pick a user, tier or revision.
            hint = await tools.call("record_hint", text=text, request_id=request_id,
                prompt_hash=fingerprint(prompt), revision=context["revision"])
        audit("hint", "request_completed", requestId=request_id, level=hint["level"],
              latencyMs=round((time.monotonic() - started) * 1000))
        return {k: hint[k] for k in ("text", "level", "requestId")}
