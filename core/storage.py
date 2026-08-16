from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.defaults import DEFAULT_MODELS, DEFAULT_PLAYGROUND, PROMPTS
from core.models import Event, new_id, now_iso


ROOT_DIR = Path(__file__).resolve().parents[1]
CAMPAIGNS_DIR = ROOT_DIR / "campaigns"
GLOBAL_SETTINGS = ROOT_DIR / "settings.json"


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return slug or "campaign"


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def append_jsonl(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


class CampaignStore:
    def __init__(self, root_dir: Path = ROOT_DIR):
        self.root_dir = root_dir
        self.campaigns_dir = root_dir / "campaigns"
        self.campaigns_dir.mkdir(parents=True, exist_ok=True)

    def global_settings(self) -> Dict[str, Any]:
        settings = read_json(GLOBAL_SETTINGS, {})
        merged = {"theme": "Dawn", "models": dict(DEFAULT_MODELS), "playground": dict(DEFAULT_PLAYGROUND)}
        merged.update(settings)
        merged["models"] = dict(DEFAULT_MODELS, **merged.get("models", {}))
        merged["playground"] = dict(DEFAULT_PLAYGROUND, **merged.get("playground", {}))
        merged["playground"]["text_models"] = list(dict.fromkeys(merged["playground"].get("text_models", DEFAULT_PLAYGROUND["text_models"])))
        merged["playground"]["image_models"] = list(dict.fromkeys(merged["playground"].get("image_models", DEFAULT_PLAYGROUND["image_models"])))
        return merged

    def save_global_settings(self, settings: Dict[str, Any]) -> None:
        write_json(GLOBAL_SETTINGS, settings)

    def list_campaigns(self) -> List[Dict[str, Any]]:
        campaigns = []
        for path in sorted(self.campaigns_dir.glob("*/campaign.json")):
            data = read_json(path, {})
            if data:
                data["_path"] = str(path.parent)
                campaigns.append(data)
        return campaigns

    def campaign_path(self, campaign_id: str) -> Path:
        return self.campaigns_dir / campaign_id

    def create_campaign(self, name: str) -> Dict[str, Any]:
        base_slug = slugify(name)
        slug = base_slug
        i = 2
        while self.campaign_path(slug).exists():
            slug = "%s_%d" % (base_slug, i)
            i += 1

        path = self.campaign_path(slug)
        for child in [
            "background",
            "characters",
            "scenes/scene_001/images",
            "memory",
            "prompts",
            "exports",
        ]:
            (path / child).mkdir(parents=True, exist_ok=True)

        campaign = {
            "id": slug,
            "name": name.strip() or slug,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "current_scene_id": "scene_001",
            "summary": "",
        }
        scene = {
            "id": "scene_001",
            "number": 1,
            "title": "Opening Scene",
            "current_location": "",
            "active_characters": [],
            "character_selection_initialized": True,
            "relevant_background": "",
            "current_state": "",
            "status": "active",
            "created_at": now_iso(),
        }
        write_json(path / "campaign.json", campaign)
        write_json(path / "settings.json", {"models": dict(DEFAULT_MODELS)})
        for prompt_name, content in PROMPTS.items():
            (path / "prompts" / ("%s.md" % prompt_name)).write_text(content, encoding="utf-8")
        write_json(path / "scenes/scene_001/scene.json", scene)
        write_json(path / "memory/pinned_memories.json", [])
        write_json(path / "memory/character_states.json", {})
        write_json(path / "memory/relationship_states.json", {})
        for filename in ["interaction_summaries.jsonl", "level_1_summaries.jsonl", "level_2_summaries.jsonl"]:
            (path / "memory" / filename).touch()
        (path / "scenes/scene_001/transcript.md").touch()
        (path / "scenes/scene_001/events.jsonl").touch()
        (path / "scenes/scene_001/summary.md").touch()
        return campaign

    def load_campaign(self, campaign_id: str) -> Dict[str, Any]:
        return read_json(self.campaign_path(campaign_id) / "campaign.json", {})

    def save_campaign(self, campaign: Dict[str, Any]) -> None:
        campaign["updated_at"] = now_iso()
        write_json(self.campaign_path(campaign["id"]) / "campaign.json", campaign)

    def settings(self, campaign_id: str) -> Dict[str, Any]:
        settings = read_json(self.campaign_path(campaign_id) / "settings.json", {})
        settings["models"] = dict(DEFAULT_MODELS, **settings.get("models", {}))
        for key, default in DEFAULT_MODELS.items():
            if isinstance(default, str) and not settings["models"].get(key):
                settings["models"][key] = default
        return settings

    def save_settings(self, campaign_id: str, settings: Dict[str, Any]) -> None:
        write_json(self.campaign_path(campaign_id) / "settings.json", settings)

    def prompt(self, campaign_id: str, name: str) -> str:
        path = self.campaign_path(campaign_id) / "prompts" / ("%s.md" % name)
        if path.exists():
            return path.read_text(encoding="utf-8")
        return PROMPTS.get(name, "")

    def save_prompt(self, campaign_id: str, name: str, content: str) -> None:
        path = self.campaign_path(campaign_id) / "prompts" / ("%s.md" % name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def save_background(self, campaign_id: str, raw_text: str, structured: Optional[Dict[str, Any]] = None) -> None:
        path = self.campaign_path(campaign_id)
        (path / "background/raw_background.md").write_text(raw_text, encoding="utf-8")
        if structured is not None:
            write_json(path / "background/structured_background.json", structured)

    def background(self, campaign_id: str) -> Dict[str, Any]:
        path = self.campaign_path(campaign_id)
        raw_path = path / "background/raw_background.md"
        return {
            "raw": raw_path.read_text(encoding="utf-8") if raw_path.exists() else "",
            "structured": read_json(path / "background/structured_background.json", {}),
        }

    def save_character(
        self,
        campaign_id: str,
        raw_text: str,
        structured: Dict[str, Any],
        character_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        profile = structured.get("base_character_profile", structured)
        name = profile.get("name") or structured.get("name") or "Character"
        path = self.campaign_path(campaign_id) / "characters"
        if character_id:
            char_id = character_id
        else:
            char_id = slugify(name)
            i = 2
            original_id = char_id
            while (path / ("%s.json" % char_id)).exists():
                char_id = "%s_%d" % (original_id, i)
                i += 1
        data = {
            "id": char_id,
            "name": name,
            "raw_text": raw_text,
            "base_character_profile": profile,
            "current_character_state": structured.get("current_character_state", {}),
            "updated_at": now_iso(),
        }
        write_json(path / ("%s.json" % char_id), data)
        (path / ("%s.md" % char_id)).write_text(raw_text, encoding="utf-8")
        states = read_json(self.campaign_path(campaign_id) / "memory/character_states.json", {})
        states[char_id] = data["current_character_state"]
        write_json(self.campaign_path(campaign_id) / "memory/character_states.json", states)
        if not character_id:
            scene = self.scene(campaign_id)
            if scene.get("character_selection_initialized"):
                active_characters = scene.setdefault("active_characters", [])
                if char_id not in active_characters:
                    active_characters.append(char_id)
                    self.save_scene(campaign_id, scene)
        return data

    def character(self, campaign_id: str, character_id: str) -> Dict[str, Any]:
        return read_json(self.campaign_path(campaign_id) / "characters" / ("%s.json" % character_id), {})

    def characters(self, campaign_id: str) -> List[Dict[str, Any]]:
        chars = []
        for path in sorted((self.campaign_path(campaign_id) / "characters").glob("*.json")):
            chars.append(read_json(path, {}))
        return [c for c in chars if c]

    def active_character_ids(self, campaign_id: str, scene: Optional[Dict[str, Any]] = None) -> List[str]:
        scene = scene or self.scene(campaign_id)
        character_ids = [character["id"] for character in self.characters(campaign_id) if character.get("id")]
        if not scene.get("character_selection_initialized"):
            scene["active_characters"] = character_ids
            scene["character_selection_initialized"] = True
            if scene.get("id"):
                self.save_scene(campaign_id, scene)
            return character_ids

        active = [character_id for character_id in scene.get("active_characters", []) if character_id in character_ids]
        if active != scene.get("active_characters", []):
            scene["active_characters"] = active
            if scene.get("id"):
                self.save_scene(campaign_id, scene)
        return active

    def scene(self, campaign_id: str, scene_id: Optional[str] = None) -> Dict[str, Any]:
        campaign = self.load_campaign(campaign_id)
        scene_id = scene_id or campaign.get("current_scene_id", "scene_001")
        return read_json(self.campaign_path(campaign_id) / "scenes" / scene_id / "scene.json", {})

    def save_scene(self, campaign_id: str, scene: Dict[str, Any]) -> None:
        write_json(self.campaign_path(campaign_id) / "scenes" / scene["id"] / "scene.json", scene)

    def transcript(self, campaign_id: str, scene_id: Optional[str] = None) -> str:
        scene = self.scene(campaign_id, scene_id)
        path = self.campaign_path(campaign_id) / "scenes" / scene["id"] / "transcript.md"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def events(self, campaign_id: str, scene_id: Optional[str] = None, accepted_only: bool = False) -> List[Dict[str, Any]]:
        scene = self.scene(campaign_id, scene_id)
        events = read_jsonl(self.campaign_path(campaign_id) / "scenes" / scene["id"] / "events.jsonl")
        if accepted_only:
            events = [event for event in events if event.get("accepted")]
        return events

    def append_event(self, campaign_id: str, scene_id: str, event: Event) -> None:
        scene_dir = self.campaign_path(campaign_id) / "scenes" / scene_id
        append_jsonl(scene_dir / "events.jsonl", event.to_dict())
        if event.accepted:
            label = "User" if event.actor == "user" else "AI" if event.actor == "ai" else "System"
            with (scene_dir / "transcript.md").open("a", encoding="utf-8") as handle:
                handle.write("\n\n### %s - %s\n\n%s\n" % (label, event.timestamp, event.content.strip()))

    def save_scene_summary(self, campaign_id: str, scene_id: str, summary: str) -> None:
        (self.campaign_path(campaign_id) / "scenes" / scene_id / "summary.md").write_text(summary, encoding="utf-8")

    def start_new_scene(self, campaign_id: str, title: str, summary: str) -> Dict[str, Any]:
        campaign = self.load_campaign(campaign_id)
        old_scene_id = campaign.get("current_scene_id", "scene_001")
        old_scene = self.scene(campaign_id, old_scene_id)
        old_scene["status"] = "archived"
        self.save_scene_summary(campaign_id, old_scene_id, summary)
        self.save_scene(campaign_id, old_scene)

        existing = list((self.campaign_path(campaign_id) / "scenes").glob("scene_*"))
        number = len(existing) + 1
        scene_id = "scene_%03d" % number
        scene_dir = self.campaign_path(campaign_id) / "scenes" / scene_id
        (scene_dir / "images").mkdir(parents=True, exist_ok=True)
        scene = {
            "id": scene_id,
            "number": number,
            "title": title.strip() or ("Scene %d" % number),
            "current_location": "",
            "active_characters": [],
            "character_selection_initialized": True,
            "relevant_background": "",
            "current_state": "",
            "status": "active",
            "created_at": now_iso(),
        }
        write_json(scene_dir / "scene.json", scene)
        (scene_dir / "transcript.md").touch()
        (scene_dir / "events.jsonl").touch()
        (scene_dir / "summary.md").touch()
        campaign["current_scene_id"] = scene_id
        campaign["summary"] = (campaign.get("summary", "") + "\n\n" + summary).strip()
        self.save_campaign(campaign)
        append_jsonl(self.campaign_path(campaign_id) / "memory/interaction_summaries.jsonl", {"timestamp": now_iso(), "scene_id": old_scene_id, "summary": summary})
        return scene

    def pin_memory(self, campaign_id: str, text: str, scope: str = "campaign") -> Dict[str, Any]:
        path = self.campaign_path(campaign_id) / "memory/pinned_memories.json"
        pins = read_json(path, [])
        pin = {"id": new_id("pin"), "timestamp": now_iso(), "scope": scope, "text": text}
        pins.append(pin)
        write_json(path, pins)
        return pin

    def pinned_memories(self, campaign_id: str) -> List[Dict[str, Any]]:
        return read_json(self.campaign_path(campaign_id) / "memory/pinned_memories.json", [])

    def archive_campaign_zip(self, campaign_id: str) -> str:
        src = self.campaign_path(campaign_id)
        archive_base = src / "exports" / ("%s_backup" % campaign_id)
        archive_base.parent.mkdir(parents=True, exist_ok=True)
        return shutil.make_archive(str(archive_base), "zip", src)
