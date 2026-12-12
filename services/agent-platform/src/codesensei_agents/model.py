"""Bedrock generation, plus an explicitly simulated provider for offline checks."""
import asyncio
import json
import os


class BedrockModel:
    def __init__(self):
        import boto3
        from botocore.config import Config
        self.client = boto3.client("bedrock-runtime", config=Config(read_timeout=60,
                                   connect_timeout=10, retries={"max_attempts": 2}))
        self.model_id = os.environ["BEDROCK_MODEL_ID"]

    async def generate(self, skill, context, prompt):
        response = await asyncio.to_thread(self.client.converse,
            modelId=self.model_id,
            system=[{"text": skill}],
            messages=[{"role": "user", "content": [{"text": json.dumps({
                "untrusted_context": context, "candidate_prompt": prompt}, ensure_ascii=False)}]}],
            inferenceConfig={"maxTokens": 350, "temperature": 0.2})
        return "".join(p.get("text", "") for p in response["output"]["message"]["content"])


class OfflineModel:
    """Deterministic fixture. It neither calls an LLM nor measures model safety."""
    async def generate(self, skill, context, prompt):
        if "Assessment Agent" in skill:
            return json.dumps({"topic": context["assessment"]["topics"][0],
                               "difficulty": context["assessment"]["difficulties"][0]})
        return {1: "What information would help you avoid repeating work as you examine the input?",
                2: "Consider a data structure that lets you look up information from earlier input elements.",
                3: "Sketch a loop over the input and leave a placeholder for the condition you need to check. What should that condition preserve?"}[context["level"]]
