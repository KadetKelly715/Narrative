from __future__ import annotations

from typing import Optional

from core.storage import CampaignStore
from services.context_builder import ContextBuilder
from services.together_client import TogetherClient


class SummarizationService:
    def __init__(self, store: CampaignStore, client: TogetherClient):
        self.store = store
        self.client = client
        self.context_builder = ContextBuilder(store)

    async def summarize_recent(self, campaign_id: str, reason: str = "periodic memory") -> str:
        settings = self.store.settings(campaign_id)["models"]
        prompt = self.store.prompt(campaign_id, "summarizer")
        transcript = self.context_builder.recent_transcript(campaign_id, limit=20)
        return await self.client.chat(
            [{"role": "system", "content": prompt}, {"role": "user", "content": "Reason: %s\n\n%s" % (reason, transcript)}],
            model=settings["summarization_model"],
            temperature=0.3,
            top_p=settings["top_p"],
            max_tokens=700,
            retry_attempts=settings["retry_attempts"],
        )

    async def maybe_periodic_summary(self, campaign_id: str) -> Optional[str]:
        accepted = self.store.events(campaign_id, accepted_only=True)
        ai_events = [event for event in accepted if event.get("actor") == "ai"]
        if ai_events and len(ai_events) % 10 == 0:
            return await self.summarize_recent(campaign_id)
        return None
