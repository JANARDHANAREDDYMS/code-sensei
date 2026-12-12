import argparse
import asyncio
import json
import logging
import os
import uuid


def main():
    parser = argparse.ArgumentParser(description="Code Sensei MCP-backed agents")
    parser.add_argument("command", choices=["serve", "demo"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.command == "serve":
        if os.getenv("CODESENSEI_AUTH") == "local" and args.host not in {"127.0.0.1", "::1", "localhost"}:
            parser.error("Local authentication may only bind to a loopback address")
        import uvicorn
        uvicorn.run("codesensei_agents.api:app", host=args.host, port=args.port)
    else:
        asyncio.run(demo())


async def demo():
    from .store import configured_store
    from .catalog import configured_catalog
    from .domain import create_session
    from .model import OfflineModel
    from .agents import AssessmentAgent, HintAgent
    if not os.getenv("CODESENSEI_QUESTIONS_PATH"):
        raise ValueError("Set CODESENSEI_QUESTIONS_PATH to the sample questions JSON")
    store, catalog, model = configured_store(), configured_catalog(), OfflineModel()
    assessment_id = str(uuid.uuid4())
    create_session(store, "demo-candidate", assessment_id, ["Array"], ["easy"])
    q = await AssessmentAgent(store, catalog, model).run("demo-candidate", assessment_id)
    hints = []
    for _ in range(3):
        hints.append(await HintAgent(store, catalog, model).run("demo-candidate", assessment_id,
            q["questionId"], "Help me think through this", str(uuid.uuid4())))
    print(json.dumps({"mode": "offline_fixture_not_live_llm", "assessmentId": assessment_id,
                      "question": q, "hints": hints}, indent=2))


if __name__ == "__main__":
    main()
