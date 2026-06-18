from __future__ import annotations

import os

from openai import OpenAI

from prompts import SYSTEM_INSTRUCTIONS


class AIClient:
    def __init__(self, cfg: dict) -> None:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set in the local environment")

        self.cfg = cfg
        self.client = OpenAI(api_key=api_key)

    def _create_text_response(self, prompt: str) -> str:
        ai = self.cfg["ai"]
        response = self.client.responses.create(
            model=ai["model"],
            instructions=SYSTEM_INSTRUCTIONS,
            input=prompt,
            max_output_tokens=ai.get("max_output_tokens", 2500),
            reasoning={"effort": ai.get("reasoning_effort", "medium")},
        )
        return response.output_text

    def diagnose(self, prompt: str) -> str:
        return self._create_text_response(prompt)

    def propose_patch(self, prompt: str) -> str:
        return self._create_text_response(prompt)
