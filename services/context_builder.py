from __future__ import annotations

import json
from typing import Dict, List

from core.storage import CampaignStore, read_json, read_jsonl


NARRATIVE_INPUT_CONTRACT = """Treat the user's current input as a scene beat or direction to dramatize, not as polished prose that should be skipped over or merely continued from.

First retell and expand the events, dialogue intent, emotional beats, and actions provided in the input. Preserve the user's facts, order of events, character intentions, and continuity, but rewrite the wording naturally in the characters' voices instead of copying the user's phrasing.

Add immersive narrative detail: sensory environment, action, body language, character thoughts, feelings, reactions, and logical responses from other present characters. Do not omit the supplied moment, even if the input ends mid-action. Only move beyond the supplied events after they have been fully rendered.

Write substantial, detailed responses by default. Keep this behavior compatible with the selected mode, retry guidance, campaign canon, scene state, and accepted transcript."""


class ContextBuilder:
    def __init__(self, store: CampaignStore):
        self.store = store

    def recent_transcript(self, campaign_id: str, limit: int = 12) -> str:
        events = self.store.events(campaign_id, accepted_only=True)[-limit:]
        lines = []
        for event in events:
            label = event.get("actor", "event").upper()
            lines.append("%s: %s" % (label, event.get("content", "")))
        return "\n\n".join(lines)

    def build(
        self,
        campaign_id: str,
        user_input: str,
        mode: str,
        retry_guidance: str = "",
    ) -> List[Dict[str, str]]:
        campaign = self.store.load_campaign(campaign_id)
        scene = self.store.scene(campaign_id)
        background = self.store.background(campaign_id)
        all_characters = self.store.characters(campaign_id)
        active_character_ids = self.store.active_character_ids(campaign_id, scene)
        active_character_id_set = set(active_character_ids)
        characters = [character for character in all_characters if character.get("id") in active_character_id_set]
        path = self.store.campaign_path(campaign_id)
        all_character_states = read_json(path / "memory/character_states.json", {})
        character_states = {
            character_id: character_state
            for character_id, character_state in all_character_states.items()
            if character_id in active_character_id_set
        }
        all_relationship_states = read_json(path / "memory/relationship_states.json", {})
        all_character_id_set = {character["id"] for character in all_characters if character.get("id")}
        relationship_states = {}
        for relationship_id, relationship_state in all_relationship_states.items():
            relationship_blob = "%s %s" % (relationship_id, json.dumps(relationship_state, ensure_ascii=False))
            referenced_character_ids = {
                character_id for character_id in all_character_id_set if character_id in relationship_blob
            }
            if not referenced_character_ids or referenced_character_ids.issubset(active_character_id_set):
                relationship_states[relationship_id] = relationship_state
        summaries = read_jsonl(path / "memory/interaction_summaries.jsonl")[-10:]
        pins = self.store.pinned_memories(campaign_id)

        mode_prompt = self.store.prompt(campaign_id, "book_mode" if mode == "Book Mode" else "line_mode")
        system = "\n\n".join([self.store.prompt(campaign_id, "narrative_system"), NARRATIVE_INPUT_CONTRACT, mode_prompt])
        if retry_guidance:
            system += "\n\n" + self.store.prompt(campaign_id, "retry").format(retry_guidance=retry_guidance)

        context = {
            "campaign": campaign,
            "scene": scene,
            "campaign_summary": campaign.get("summary", ""),
            "structured_background": background.get("structured", {}),
            "recent_lore_excerpt": background.get("raw", "")[:5000],
            "active_character_ids": active_character_ids,
            "characters": characters,
            "character_states": character_states,
            "relationship_states": relationship_states,
            "pinned_memories": pins,
            "recent_summaries": summaries,
            "recent_transcript": self.recent_transcript(campaign_id),
            "mode": mode,
        }
        user = (
            "Context:\n%s\n\n"
            "Current user input to dramatize and expand:\n%s"
            % (json.dumps(context, indent=2, ensure_ascii=False), user_input)
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]
