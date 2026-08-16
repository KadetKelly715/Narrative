from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.models import Event
from core.storage import CampaignStore
from services.image_generation import ImageGenerationService
from services.structuring import StructuringService
from services.summarization import SummarizationService
from services.text_generation import TextGenerationService
from services.together_client import TogetherClient


BACKGROUND = """
Crystal Harbor is a foggy coastal city built around an ancient glass lighthouse.
Every midnight the lighthouse projects maps of possible futures across the bay.
The city is split between the practical Harbor Council, the secretive Cartographers,
and tide-witches who believe the futures are warnings from the drowned moon.
Tone: intimate mystery, eerie maritime magic, character-driven drama.
Current conflict: someone has stolen the lighthouse prism and the futures are
starting to contradict each other.
"""

MARA = """
Mara Venn, 34, former lighthouse keeper. Weather-beaten, dark curls, gray coat,
brass key ring. Careful, dry humor, protective. She knows old maintenance tunnels
under the lighthouse and secretly blames herself for the night the prism cracked.
Goal: recover the prism before the Council militarizes the harbor.
"""

ELIAN = """
Elian Sore, 27, Cartographer apprentice. Elegant, anxious, ink-stained fingers,
green scarf. Speaks precisely when nervous. He can read future-maps but hides
that the latest map shows Mara standing over a broken bell with blood on her hands.
Goal: prevent the map from becoming true without betraying his order.
"""


async def main() -> None:
    store = CampaignStore()
    client = TogetherClient()
    if not client.has_key:
        raise RuntimeError(client.status_message())

    campaign = store.create_campaign("E2E Crystal Harbor")
    campaign_id = campaign["id"]
    structurer = StructuringService(store, client)
    generator = TextGenerationService(store, client)
    summarizer = SummarizationService(store, client)
    image_service = ImageGenerationService(store, client)

    structured_bg = await structurer.structure_campaign(campaign_id, BACKGROUND)
    store.save_background(campaign_id, BACKGROUND, structured_bg)

    mara = store.save_character(campaign_id, MARA, await structurer.structure_character(campaign_id, MARA))
    elian = store.save_character(campaign_id, ELIAN, await structurer.structure_character(campaign_id, ELIAN))

    scene = store.scene(campaign_id)
    scene["title"] = "Fog at the Lighthouse Gate"
    scene["current_location"] = "The locked gate below Crystal Harbor's glass lighthouse"
    scene["active_characters"] = [mara["id"], elian["id"]]
    scene["current_state"] = "Mara and Elian meet in the fog after the prism theft."
    store.save_scene(campaign_id, scene)

    user_event = Event.create(
        campaign_id,
        scene["id"],
        "user",
        'Mara grips the brass gate key and says, "If your order knows where the prism is, now is the moment to be brave."',
        True,
    )
    store.append_event(campaign_id, scene["id"], user_event)

    response = await generator.generate(
        campaign_id,
        user_event.content,
        "Line-by-Line Mode",
    )
    ai_event = Event.create(
        campaign_id,
        scene["id"],
        "ai",
        response,
        True,
        version_group=user_event.version_group,
    )
    store.append_event(campaign_id, scene["id"], ai_event)

    retry = await generator.generate(
        campaign_id,
        user_event.content,
        "Line-by-Line Mode",
        retry_guidance="Make Elian evasive but visibly frightened. Keep it under 120 words.",
    )
    discarded_retry = Event.create(
        campaign_id,
        scene["id"],
        "ai",
        retry,
        False,
        version_group=user_event.version_group,
        metadata={"e2e_discarded_retry": True},
    )
    from core.storage import append_jsonl

    append_jsonl(store.campaign_path(campaign_id) / "memory/interaction_versions.jsonl", discarded_retry.to_dict())

    summary = await summarizer.summarize_recent(campaign_id, "e2e smoke test")
    store.save_scene_summary(campaign_id, scene["id"], summary)

    image_result = None
    image_error = None
    try:
        image_result = await image_service.generate_snapshot(campaign_id)
    except Exception as exc:
        image_error = str(exc)

    print(
        json.dumps(
            {
                "campaign_id": campaign_id,
                "characters": [mara["name"], elian["name"]],
                "ai_response_excerpt": response[:300],
                "discarded_retry_excerpt": retry[:200],
                "summary_excerpt": summary[:250],
                "image_result": image_result,
                "image_error": image_error,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
