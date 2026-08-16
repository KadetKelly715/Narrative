from __future__ import annotations

from core.storage import CampaignStore
from services.context_builder import ContextBuilder
from services.together_client import TogetherClient


class TextGenerationService:
    def __init__(self, store: CampaignStore, client: TogetherClient):
        self.store = store
        self.client = client
        self.context_builder = ContextBuilder(store)

    async def generate(
        self,
        campaign_id: str,
        user_input: str,
        mode: str,
        retry_guidance: str = "",
    ) -> str:
        settings = self.store.settings(campaign_id)["models"]
        messages = self.context_builder.build(
            campaign_id,
            user_input=user_input,
            mode=mode,
            retry_guidance=retry_guidance,
        )
        return await self.client.chat(
            messages,
            model=settings["narrative_model"],
            temperature=settings["temperature"],
            top_p=settings["top_p"],
            max_tokens=settings["max_tokens"],
            retry_attempts=settings["retry_attempts"],
        )
