from __future__ import annotations

import json
from pathlib import Path

from core.models import now_iso
from core.storage import CampaignStore, write_json
from services.context_builder import ContextBuilder
from services.together_client import TogetherClient


def image_extension(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP":
        return ".webp"
    return ".img"


class ImageGenerationService:
    def __init__(self, store: CampaignStore, client: TogetherClient):
        self.store = store
        self.client = client
        self.context_builder = ContextBuilder(store)

    async def generate_snapshot(self, campaign_id: str) -> str:
        settings = self.store.settings(campaign_id)["models"]
        scene = self.store.scene(campaign_id)
        prompt_context = self.context_builder.build(
            campaign_id,
            user_input="Create a visual prompt for the current moment.",
            mode="Book Mode",
        )[1]["content"]
        visual_prompt = await self.client.chat(
            [{"role": "system", "content": self.store.prompt(campaign_id, "image_prompt")}, {"role": "user", "content": prompt_context}],
            model=settings["summarization_model"],
            temperature=0.4,
            top_p=settings["top_p"],
            max_tokens=400,
            retry_attempts=settings["retry_attempts"],
        )
        image_bytes = await self.client.image(visual_prompt, settings.get("image_model", ""))
        image_dir = self.store.campaign_path(campaign_id) / "scenes" / scene["id"] / "images"
        image_dir.mkdir(parents=True, exist_ok=True)
        stamp = now_iso().replace(":", "-")
        image_path = image_dir / ("snapshot_%s%s" % (stamp, image_extension(image_bytes)))
        image_path.write_bytes(image_bytes)
        write_json(
            image_dir / ("snapshot_%s.json" % stamp),
            {
                "prompt": visual_prompt,
                "model": settings.get("image_model", ""),
                "timestamp": now_iso(),
                "scene_id": scene["id"],
                "source_narrative_moment": self.context_builder.recent_transcript(campaign_id, 4),
                "file_path": str(image_path),
            },
        )
        return str(image_path)
