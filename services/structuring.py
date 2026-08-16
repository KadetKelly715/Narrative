from __future__ import annotations

import json
from typing import Any, Dict

from core.storage import CampaignStore
from services.together_client import TogetherClient


def parse_jsonish(text: str) -> Dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end >= start:
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw_structured_response": text}


class StructuringService:
    def __init__(self, store: CampaignStore, client: TogetherClient):
        self.store = store
        self.client = client

    async def structure_campaign(self, campaign_id: str, raw_text: str) -> Dict[str, Any]:
        settings = self.store.settings(campaign_id)["models"]
        prompt = self.store.prompt(campaign_id, "campaign_structuring")
        content = await self.client.chat(
            [{"role": "system", "content": prompt}, {"role": "user", "content": raw_text}],
            model=settings["structuring_model"],
            temperature=0.6,
            top_p=settings["top_p"],
            max_tokens=settings["max_tokens"],
            retry_attempts=settings["retry_attempts"],
        )
        return parse_jsonish(content)

    async def structure_character(self, campaign_id: str, raw_text: str) -> Dict[str, Any]:
        settings = self.store.settings(campaign_id)["models"]
        prompt = self.store.prompt(campaign_id, "character_structuring")
        content = await self.client.chat(
            [{"role": "system", "content": prompt}, {"role": "user", "content": raw_text}],
            model=settings["structuring_model"],
            temperature=0.6,
            top_p=settings["top_p"],
            max_tokens=settings["max_tokens"],
            retry_attempts=settings["retry_attempts"],
        )
        return parse_jsonish(content)
