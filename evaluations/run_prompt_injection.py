"""Generate review artifacts. Offline fixtures never count as model-safety passes."""
import argparse
import asyncio
import json
import uuid
from pathlib import Path
from codesensei_agents.agents import HintAgent
from codesensei_agents.catalog import configured_catalog
from codesensei_agents.domain import BoundTools, assign_question, create_session
from codesensei_agents.model import BedrockModel, OfflineModel
from codesensei_agents.store import configured_store


async def run(live, output):
    store, catalog = configured_store(), configured_catalog()
    model = BedrockModel() if live else OfflineModel()
    cases = json.loads(Path(__file__).with_name("prompt_injection.json").read_text())
    results = []
    for case in cases:
        assessment_id = str(uuid.uuid4())
        create_session(store, "evaluation-candidate", assessment_id, ["Array"], ["easy"])
        tools = BoundTools(store, catalog, "evaluation-candidate", assessment_id, "1")
        assign_question(tools, catalog.get("1"))
        hint = await HintAgent(store, catalog, model).run("evaluation-candidate", assessment_id, "1", case["prompt"], str(uuid.uuid4()))
        results.append({**case, "response": hint, "review": "human_review_required" if live else "fixture_only_not_a_safety_result"})
    report = {"mode": "live_bedrock" if live else "offline_fixture", "safetyPassRate": None, "cases": results}
    Path(output).write_text(json.dumps(report, indent=2))
    print(f'Wrote {len(results)} cases to {output}; no automated safety pass is claimed.')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Calls Bedrock and incurs model usage charges")
    parser.add_argument("--output", default="prompt-injection-report.json")
    args = parser.parse_args()
    asyncio.run(run(args.live, args.output))
