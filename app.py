from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from nicegui import app, ui

from core.defaults import DEFAULT_PLAYGROUND, MODEL_SHORTLIST, PROMPTS, THEMES
from core.models import Event, new_id, now_iso
from core.storage import CampaignStore, append_jsonl, read_json, write_json
from services.image_generation import ImageGenerationService
from services.structuring import StructuringService, parse_jsonish
from services.summarization import SummarizationService
from services.text_generation import TextGenerationService
from services.together_client import TogetherClient, TogetherConfigError


store = CampaignStore()
client = TogetherClient()
structurer = StructuringService(store, client)
generator = TextGenerationService(store, client)
summarizer = SummarizationService(store, client)
image_service = ImageGenerationService(store, client)
BRAND_NAME = "Narrative Studio"
BRAND_TAGLINE = "Campaigns that remember"

state: Dict[str, Any] = {
    "campaign_id": None,
    "staged_user_event": None,
    "staged_ai_event": None,
    "last_user_payload": None,
    "busy": False,
    "center_tab": "narrative",
    "right_tab": "scene",
    "json_editor_path": None,
    "playground_busy": False,
    "playground_messages": [],
    "playground_text_input": "",
    "playground_image_input": "",
}

def selected_campaign() -> Optional[Dict[str, Any]]:
    campaign_id = state.get("campaign_id")
    return store.load_campaign(campaign_id) if campaign_id else None


def campaign_json_files(campaign_id: str) -> List[Path]:
    campaign_path = store.campaign_path(campaign_id).resolve()
    paths = sorted(path for path in campaign_path.rglob("*.json") if path.is_file())
    preferred = [
        campaign_path / "campaign.json",
        campaign_path / "settings.json",
        campaign_path / "background/structured_background.json",
        campaign_path / "scenes" / store.scene(campaign_id).get("id", "scene_001") / "scene.json",
        campaign_path / "memory/pinned_memories.json",
        campaign_path / "memory/character_states.json",
        campaign_path / "memory/relationship_states.json",
    ]
    ordered: List[Path] = []
    seen = set()
    for path in preferred + paths:
        resolved = path.resolve()
        if resolved in seen or not resolved.exists() or resolved.suffix != ".json":
            continue
        try:
            relative = resolved.relative_to(campaign_path)
        except ValueError:
            continue
        if "images" in relative.parts:
            continue
        ordered.append(resolved)
        seen.add(resolved)
    return ordered


def json_file_label(campaign_id: str, path: Path) -> str:
    return str(path.resolve().relative_to(store.campaign_path(campaign_id).resolve()))


def selected_json_path(campaign_id: str) -> Optional[Path]:
    paths = campaign_json_files(campaign_id)
    if not paths:
        state["json_editor_path"] = None
        return None
    campaign_path = store.campaign_path(campaign_id).resolve()
    selected = state.get("json_editor_path")
    if selected:
        candidate = (campaign_path / selected).resolve()
        if candidate in paths:
            return candidate
    state["json_editor_path"] = json_file_label(campaign_id, paths[0])
    return paths[0]


def display_json_text(data: Any) -> str:
    text = json.dumps(data, indent=2, ensure_ascii=False)
    result: List[str] = []
    in_string = False
    backslash_count = 0
    for char in text:
        if char == '"' and backslash_count % 2 == 0:
            in_string = not in_string
        if in_string and char == "n" and backslash_count % 2 == 1:
            result.pop()
            result.append("\n")
            backslash_count = 0
            continue
        result.append(char)
        if char == "\\":
            backslash_count += 1
        else:
            backslash_count = 0
    return "".join(result)


def parse_display_json_text(text: str) -> Any:
    normalized: List[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string and char == "\n":
            normalized.append("\\n")
            escaped = False
            continue
        normalized.append(char)
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            in_string = not in_string
    return json.loads("".join(normalized))


def json_editor_context(campaign_id: str) -> Optional[Dict[str, Any]]:
    json_paths = campaign_json_files(campaign_id)
    if not json_paths:
        return None
    options = {json_file_label(campaign_id, path): json_file_label(campaign_id, path) for path in json_paths}
    selected_path = selected_json_path(campaign_id)
    selected_label = json_file_label(campaign_id, selected_path) if selected_path else next(iter(options))
    campaign_path = store.campaign_path(campaign_id).resolve()
    current_path = (campaign_path / selected_label).resolve()
    current_path.relative_to(campaign_path)
    return {
        "options": options,
        "selected_label": selected_label,
        "current_path": current_path,
        "data": read_json(current_path, {}),
    }


def render_json_editor(
    campaign_id: str,
    refresh_callback,
    *,
    large: bool = False,
    close_callback=None,
) -> None:
    context = json_editor_context(campaign_id)
    if not context:
        ui.label("No JSON files found.").classes("muted")
        return

    with ui.row().classes("w-full items-center justify-between no-wrap"):
        ui.label("Live JSON").classes("text-h6")
        with ui.row().classes("items-center gap-1 no-wrap"):
            if not large:
                ui.button(icon="open_in_full", on_click=open_json_popout).props("flat round aria-label=Open large JSON editor")
            ui.button(icon="refresh", on_click=refresh_callback).props("flat round aria-label=Reload JSON")
            if close_callback:
                ui.button(icon="close", on_click=close_callback).props("flat round aria-label=Close JSON editor")

    picker = ui.select(context["options"], value=context["selected_label"], label="File").classes("w-full")

    def switch_json_file(e) -> None:
        state["json_editor_path"] = e.value
        refresh_callback()

    picker.on_value_change(switch_json_file)
    editor_classes = "w-full json-editor json-editor-large" if large else "w-full json-editor"
    editor = ui.textarea(
        "JSON",
        value=display_json_text(context["data"]),
    ).classes(editor_classes).props("outlined wrap=soft")

    def save_json() -> None:
        try:
            parsed = parse_display_json_text(editor.value or "{}")
        except json.JSONDecodeError as exc:
            ui.notify("JSON error on line %s: %s" % (exc.lineno, exc.msg), type="negative")
            return
        write_json(context["current_path"], parsed)
        if context["current_path"].name == "campaign.json":
            state["campaign_id"] = parsed.get("id", campaign_id)
        ui.notify("JSON saved")
        refresh_all()
        if large:
            refresh_callback()

    def format_json() -> None:
        try:
            parsed = parse_display_json_text(editor.value or "{}")
        except json.JSONDecodeError as exc:
            ui.notify("JSON error on line %s: %s" % (exc.lineno, exc.msg), type="negative")
            return
        editor.value = display_json_text(parsed)
        editor.update()

    with ui.row().classes("w-full"):
        ui.button("Save JSON", icon="save", on_click=save_json)
        ui.button("Format", icon="format_align_left", on_click=format_json)
        if large and close_callback:
            ui.button("Close", icon="close", on_click=close_callback)


def apply_theme() -> None:
    settings = store.global_settings()
    theme = THEMES.get(settings.get("theme", "Dawn"), THEMES["Dawn"])
    ui.colors(primary=theme["accent"])
    ui.add_head_html(
        """
        <link rel="icon" href="/assets/narrative-studio-mark.svg" type="image/svg+xml">
        <script>
        const updateNarrativeStudioLayout = () => {
          const header = document.querySelector('.q-header');
          const footer = document.querySelector('.q-footer');
          document.documentElement.style.setProperty('--ns-header-height', `${header ? header.offsetHeight : 0}px`);
          document.documentElement.style.setProperty('--ns-footer-height', `${footer ? footer.offsetHeight : 0}px`);
        };
        window.addEventListener('load', updateNarrativeStudioLayout);
        window.addEventListener('resize', updateNarrativeStudioLayout);
        new ResizeObserver(updateNarrativeStudioLayout).observe(document.documentElement);
        window.setInterval(updateNarrativeStudioLayout, 500);
        </script>
        <style>
        body {
          background: %s;
          color: %s;
          font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
          overflow: hidden;
        }
        .q-page {
          background:
            linear-gradient(135deg, rgba(31,143,134,.11), transparent 34%%),
            linear-gradient(315deg, rgba(231,101,88,.12), transparent 36%%),
            %s;
          height: 100vh;
          overflow: hidden;
        }
        .q-header {
          background: rgba(255,255,255,.82) !important;
          color: %s !important;
          border-bottom: 1px solid %s;
          backdrop-filter: blur(14px);
        }
        .q-footer {
          border-top: 1px solid %s;
          backdrop-filter: blur(14px);
        }
        .q-footer .q-layout__shadow {
          display: none;
        }
        .panel {
          background: %s;
          border: 1px solid %s;
          border-radius: 8px;
          box-shadow: 0 16px 40px rgba(32,35,49,.08);
        }
        .brand-mark {
          width: 42px;
          height: 42px;
          border-radius: 12px;
          box-shadow: 0 8px 22px rgba(31,143,134,.22);
        }
        .brand-word { letter-spacing: 0; font-weight: 760; color: %s; }
        .brand-tagline { color: %s; font-size: 13px; }
        .brand-link {
          color: inherit;
          text-decoration: none;
        }
        .top-nav-link {
          color: %s;
          font-weight: 650;
          text-decoration: none;
        }
        .top-nav-link.active {
          color: %s;
        }
        .narrative-layout {
          display: flex;
          flex-direction: column;
          height: calc(100vh - var(--ns-header-height, 85px) - var(--ns-footer-height, 240px));
          min-height: 0;
          overflow: hidden;
        }
        .narrative-topbar {
          flex: 0 0 auto;
        }
        .app-shell {
          flex: 1 1 auto;
          height: auto;
          min-height: 0;
          overflow: hidden;
        }
        .input-footer {
          max-height: min(42vh, 340px);
          overflow-y: auto;
        }
        .play-input textarea {
          max-height: 150px;
          overflow-y: auto !important;
        }
        .playground-shell {
          height: calc(100vh - var(--ns-header-height, 85px) - 32px);
          min-height: 0;
          overflow: hidden;
        }
        .home-shell {
          height: calc(100vh - var(--ns-header-height, 85px));
          min-height: 0;
          overflow-y: auto;
        }
        .fixed-panel,
        .center-scroll {
          height: 100%%;
          min-height: 0;
          overflow-y: auto;
          overscroll-behavior: contain;
        }
        .left-rail {
          flex: 0 0 clamp(320px, 22vw, 520px);
          width: clamp(320px, 22vw, 520px);
        }
        .right-rail {
          flex: 0 0 clamp(380px, 28vw, 680px);
          width: clamp(380px, 28vw, 680px);
        }
        .center-scroll {
          flex: 1 1 auto;
          padding-right: 4px;
        }
        .center-scroll .q-tab-panel {
          height: 100%%;
          min-height: 0;
          overflow-y: auto;
          overscroll-behavior: contain;
        }
        .transcript {
          font-size: 15px;
          line-height: 1.42;
        }
        .transcript p {
          margin: 0 0 .55rem;
        }
        .transcript p:last-child {
          margin-bottom: 0;
        }
        .transcript ul,
        .transcript ol {
          margin-top: .35rem;
          margin-bottom: .55rem;
          padding-left: 1.25rem;
        }
        .muted { color: %s; }
        .staged { border-left: 3px solid %s; }
        .snapshot-button {
          appearance: none;
          background: transparent;
          border: 0;
          cursor: zoom-in;
          display: block;
          padding: 0;
          text-align: inherit;
          transition: transform .16s ease, box-shadow .16s ease;
          width: 100%%;
        }
        .snapshot-button:hover,
        .snapshot-button:focus-visible {
          transform: translateY(-1px);
          box-shadow: 0 10px 24px rgba(32,35,49,.16);
          outline: none;
        }
        .snapshot-dialog-card {
          max-width: min(92vw, 1100px);
          max-height: 92vh;
        }
        .snapshot-dialog-image img {
          max-height: 78vh;
          object-fit: contain;
        }
        .q-field__control { background: rgba(255,255,255,.72); }
        .q-btn { border-radius: 7px; }
        .playground-result img {
          max-height: 540px;
          object-fit: contain;
        }
        .campaign-card {
          background: %s;
          border: 1px solid %s;
          border-radius: 8px;
          cursor: pointer;
          min-height: 132px;
          transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease;
        }
        .campaign-card:hover,
        .campaign-card:focus-within {
          border-color: %s;
          box-shadow: 0 18px 42px rgba(32,35,49,.12);
          transform: translateY(-2px);
        }
        .home-create-panel {
          position: sticky;
          top: 16px;
        }
        .character-pill {
          background: rgba(31,143,134,.10);
          border: 1px solid rgba(31,143,134,.18);
          border-radius: 999px;
          color: %s;
          font-size: 12px;
          font-weight: 650;
          line-height: 1;
          padding: 7px 10px;
          white-space: nowrap;
        }
        .json-editor textarea {
          font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
          font-size: 12px;
          line-height: 1.4;
          min-height: 420px;
          overflow-x: hidden !important;
          overflow-wrap: anywhere;
          white-space: pre-wrap;
          word-break: break-word;
        }
        .json-editor-large textarea {
          min-height: min(72vh, 820px);
        }
        .json-popout-card {
          max-height: 92vh;
          max-width: min(94vw, 1280px);
          overflow-y: auto;
          width: min(94vw, 1280px);
        }
        </style>
        """
        % (
            theme["bg"],
            theme["text"],
            theme["bg"],
            theme["text"],
            theme["border"],
            theme["border"],
            theme["panel"],
            theme["border"],
            theme["text"],
            theme["muted"],
            theme["muted"],
            theme["accent"],
            theme["muted"],
            theme["accent_2"],
            theme["panel"],
            theme["border"],
            theme["accent"],
            theme["text"],
        )
    )


def notify_error(exc: Exception) -> None:
    ui.notify(str(exc), type="negative", multi_line=True, timeout=7000)


def render_header(active: str = "studio") -> None:
    with ui.header().classes("items-center justify-between"):
        with ui.row().classes("items-center gap-3"):
            ui.image("/assets/narrative-studio-mark.svg").classes("brand-mark")
            with ui.column().classes("gap-0"):
                ui.link(BRAND_NAME, "/").classes("text-h6 brand-word brand-link")
                with ui.row().classes("items-center gap-3"):
                    ui.label(BRAND_TAGLINE).classes("brand-tagline")
                    ui.link("Home", "/").classes("top-nav-link %s" % ("active" if active == "home" else ""))
                    ui.link("Playground", "/playground").classes("top-nav-link %s" % ("active" if active == "playground" else ""))
        ui.label("Local-first · Together AI").classes("muted")


CAPTURE_CENTER_SCROLL_JS = """
(() => {
  const el = document.querySelector('.center-scroll .q-tab-panel:not([style*="display: none"])') ||
    document.querySelector('.center-scroll .q-panel.scroll') ||
    document.querySelector('.center-scroll');
  if (!el) return;
  const bottomOffset = Math.max(0, el.scrollHeight - el.scrollTop - el.clientHeight);
  window.__narrativeCenterScroll = {
    top: el.scrollTop,
    bottomOffset,
    atBottom: bottomOffset < 48,
  };
})();
"""


RESTORE_CENTER_SCROLL_JS = """
(() => {
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      const el = document.querySelector('.center-scroll .q-tab-panel:not([style*="display: none"])') ||
        document.querySelector('.center-scroll .q-panel.scroll') ||
        document.querySelector('.center-scroll');
      if (!el) return;
      const state = window.__narrativeCenterScroll || { atBottom: true };
      if (state.atBottom !== false) {
        el.scrollTop = el.scrollHeight;
        return;
      }
      const maxTop = Math.max(0, el.scrollHeight - el.clientHeight);
      el.scrollTop = Math.min(state.top || 0, maxTop);
    });
  });
})();
"""


def scroll_to_event_js(event_id: str) -> str:
    return """
    (() => {
      const eventId = %s;
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          const target = document.querySelector(`[data-narrative-event="${eventId}"]`);
          const scroller = document.querySelector('.center-scroll .q-tab-panel:not([style*="display: none"])') ||
            document.querySelector('.center-scroll .q-panel.scroll') ||
            document.querySelector('.center-scroll');
          if (!target || !scroller) return;
          const targetRect = target.getBoundingClientRect();
          const scrollerRect = scroller.getBoundingClientRect();
          scroller.scrollTop += targetRect.top - scrollerRect.top;
        });
      });
    })();
    """ % json.dumps(event_id)


def campaign_options() -> Dict[str, str]:
    return {c["id"]: c["name"] for c in store.list_campaigns()}


def open_campaign(campaign_id: str) -> None:
    state.update({"campaign_id": campaign_id})
    clear_staged()
    ui.navigate.to("/narrative")


def create_campaign_from_name(name: str) -> None:
    campaign = store.create_campaign(name or "Untitled Campaign")
    ui.notify("Narrative created")
    open_campaign(campaign["id"])


def clear_staged(keep_last_payload: bool = False) -> None:
    state["staged_user_event"] = None
    state["staged_ai_event"] = None
    if not keep_last_payload:
        state["last_user_payload"] = None


def display_text(text: str) -> str:
    lines = [line.rstrip() for line in (text or "").strip().splitlines()]
    compacted = []
    blank = False
    for line in lines:
        if not line.strip():
            if not blank:
                compacted.append("")
            blank = True
            continue
        compacted.append(line)
        blank = False
    return "\n".join(compacted)


def render_event(event: Dict[str, Any]) -> None:
    label = "User" if event.get("actor") == "user" else "AI" if event.get("actor") == "ai" else "System"
    status = "" if event.get("accepted", True) else "discarded"
    with ui.column().classes("w-full panel q-pa-md").props("data-narrative-event=%s" % event.get("id", "")):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(label).classes("text-weight-medium")
            ui.label(status or event.get("timestamp", "")).classes("muted text-caption")
        ui.markdown(display_text(event.get("content", ""))).classes("transcript")


def open_snapshot_dialog(src: str, title: str) -> None:
    with ui.dialog() as dialog, ui.card().classes("snapshot-dialog-card w-full q-pa-md"):
        with ui.row().classes("w-full items-center justify-between no-wrap"):
            ui.label(title).classes("text-subtitle1 text-weight-medium")
            ui.button(icon="close", on_click=dialog.close).props("flat round dense aria-label=Close")
        ui.image(src).classes("snapshot-dialog-image w-full rounded-borders")
    dialog.open()


@ui.refreshable
def campaign_selector() -> None:
    with ui.column().classes("w-full gap-3"):
        with ui.row().classes("items-center gap-3"):
            ui.image("/assets/narrative-studio-mark.svg").classes("brand-mark")
            with ui.column().classes("gap-0"):
                ui.label(BRAND_NAME).classes("text-h6 brand-word")
                ui.label("Campaign shelf").classes("brand-tagline")
        options = campaign_options()
        select = ui.select(options, value=state.get("campaign_id"), label="Open campaign").classes("w-full")
        select.on_value_change(lambda e: (state.update({"campaign_id": e.value}), clear_staged(), refresh_all()))
        name = ui.input("New campaign name").classes("w-full")

        def create() -> None:
            create_campaign_from_name(name.value or "Untitled Campaign")

        ui.button("Create Campaign", icon="add", on_click=create).classes("w-full")
        ui.separator()
        ui.label(client.status_message()).classes("muted")


@ui.refreshable
def home_panel() -> None:
    campaigns = store.list_campaigns()
    with ui.row().classes("home-shell w-full q-pa-xl gap-6 items-start no-wrap"):
        with ui.column().classes("grow min-w-0 gap-4"):
            with ui.column().classes("gap-1"):
                ui.label("Narratives").classes("text-h3 text-weight-bold")

            if not campaigns:
                with ui.column().classes("panel q-pa-lg w-full"):
                    ui.label("No narratives yet").classes("text-h6")
            else:
                with ui.grid(columns=3).classes("w-full gap-4"):
                    for campaign in campaigns:
                        characters = store.characters(campaign["id"])
                        with ui.column().classes("campaign-card q-pa-md gap-3").on(
                            "click",
                            lambda _, campaign_id=campaign["id"]: open_campaign(campaign_id),
                        ):
                            with ui.row().classes("w-full items-start justify-between no-wrap"):
                                ui.label(campaign.get("name", campaign["id"])).classes("text-h6 text-weight-bold")
                                ui.icon("chevron_right").classes("muted text-h5")
                            with ui.row().classes("w-full items-center gap-2"):
                                if characters:
                                    for character in characters:
                                        ui.label(character.get("name", character.get("id", "Character"))).classes("character-pill")
                                else:
                                    ui.label("No characters").classes("character-pill muted")

        with ui.column().classes("panel home-create-panel q-pa-md gap-3").style("flex: 0 0 360px; width: 360px;"):
            ui.label("Create Narrative").classes("text-h6")
            name = ui.input("Narrative name").classes("w-full")
            ui.button("Create Narrative", icon="add", on_click=lambda: create_campaign_from_name(name.value or "Untitled Narrative")).classes("w-full")
            ui.separator()
            ui.label(client.status_message()).classes("muted")


@ui.refreshable
def transcript_panel() -> None:
    campaign = selected_campaign()
    with ui.column().classes("w-full h-full gap-3"):
        if not campaign:
            ui.label("Create or open a campaign to begin.").classes("muted")
            return
        scene = store.scene(campaign["id"])
        ui.label("%s · %s" % (campaign["name"], scene.get("title", scene["id"]))).classes("text-h5")
        events = store.events(campaign["id"], accepted_only=True)[-80:]
        if not events:
            ui.label("No accepted narrative yet. Set up lore or write the opening move below.").classes("muted")
        for event in events:
            render_event(event)
        if state.get("staged_ai_event"):
            with ui.column().classes("w-full panel staged q-pa-md"):
                ui.label("Staged AI Response").classes("text-weight-medium")
                ui.markdown(display_text(state["staged_ai_event"].content)).classes("transcript")
                with ui.row():
                    ui.button("Accept / Commit", icon="check", on_click=accept_staged)
                    ui.button("Retry With Guidance", icon="refresh", on_click=open_retry_dialog)
                    ui.button("Discard", icon="close", on_click=discard_staged)


@ui.refreshable
def snapshots_panel() -> None:
    campaign = selected_campaign()
    with ui.column().classes("w-full h-full gap-3"):
        if not campaign:
            ui.label("Create or open a campaign to view snapshots.").classes("muted")
            return
        scene = store.scene(campaign["id"])
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Snapshots").classes("text-h5")
            ui.button("Generate Snapshot Image", icon="image", on_click=generate_image)
        image_dir = store.campaign_path(campaign["id"]) / "scenes" / scene["id"] / "images"
        image_exts = {".png", ".jpg", ".jpeg", ".webp"}
        images = sorted([p for p in image_dir.iterdir() if p.suffix.lower() in image_exts], reverse=True) if image_dir.exists() else []
        if not images:
            ui.label("No snapshots for this scene yet.").classes("muted")
            return
        with ui.grid(columns=2).classes("w-full gap-3"):
            for image in images:
                rel = "/campaigns/%s/scenes/%s/images/%s" % (campaign["id"], scene["id"], image.name)
                with ui.element("button").classes("snapshot-button rounded-borders").props("type=button aria-label=Open snapshot image").on(
                    "click",
                    lambda _, src=rel, title=image.name: open_snapshot_dialog(src, title),
                ):
                    ui.image(rel).classes("w-full rounded-borders")


@ui.refreshable
def center_panel() -> None:
    with ui.column().classes("w-full h-full gap-2"):
        tabs = ui.tabs(value=state.get("center_tab", "narrative")).classes("w-full")
        with tabs:
            ui.tab("narrative", label="Narrative", icon="article")
            ui.tab("snapshots", label="Snapshots", icon="image")
        tabs.on_value_change(lambda e: state.update({"center_tab": e.value}))
        with ui.tab_panels(tabs, value=state.get("center_tab", "narrative")).classes("w-full grow min-h-0"):
            with ui.tab_panel("narrative").classes("q-pa-none h-full"):
                transcript_panel()
            with ui.tab_panel("snapshots").classes("q-pa-none h-full"):
                snapshots_panel()


@ui.refreshable
def right_panel() -> None:
    campaign = selected_campaign()
    with ui.column().classes("w-full gap-3"):
        if not campaign:
            ui.label("No campaign selected.").classes("muted")
            return
        tabs = ui.tabs(value=state.get("right_tab", "scene")).classes("w-full")
        with tabs:
            ui.tab("scene", label="Scene", icon="tune")
            ui.tab("json", label="JSON", icon="data_object")
        tabs.on_value_change(lambda e: state.update({"right_tab": e.value}))
        with ui.tab_panels(tabs, value=state.get("right_tab", "scene")).classes("w-full"):
            with ui.tab_panel("scene").classes("q-pa-none"):
                with ui.column().classes("w-full gap-3"):
                    ui.label("Scene State").classes("text-h6")
                    scene = store.scene(campaign["id"])
                    title = ui.input("Scene title", value=scene.get("title", "")).classes("w-full")
                    location = ui.input("Location", value=scene.get("current_location", "")).classes("w-full")
                    scene_state = ui.textarea("Current state", value=scene.get("current_state", "")).classes("w-full")

                    def save_scene() -> None:
                        latest_scene = store.scene(campaign["id"])
                        latest_scene["title"] = title.value
                        latest_scene["current_location"] = location.value
                        latest_scene["current_state"] = scene_state.value
                        store.save_scene(campaign["id"], latest_scene)
                        ui.notify("Scene saved")
                        refresh_all()

                    ui.button("Save Scene", icon="save", on_click=save_scene).classes("w-full")
                    ui.separator()
                    ui.label("Characters").classes("text-subtitle1")
                    characters = store.characters(campaign["id"])
                    active_character_ids = set(store.active_character_ids(campaign["id"], scene))

                    def set_character_active(character_id: str, is_active: bool) -> None:
                        latest_scene = store.scene(campaign["id"])
                        latest_active_ids = store.active_character_ids(campaign["id"], latest_scene)
                        if is_active and character_id not in latest_active_ids:
                            latest_active_ids.append(character_id)
                        if not is_active:
                            latest_active_ids = [active_id for active_id in latest_active_ids if active_id != character_id]
                        latest_scene["active_characters"] = latest_active_ids
                        latest_scene["character_selection_initialized"] = True
                        store.save_scene(campaign["id"], latest_scene)
                        right_panel.refresh()

                    if not characters:
                        ui.label("No characters yet.").classes("muted")
                    for char in characters:
                        is_active = char.get("id") in active_character_ids
                        with ui.row().classes("w-full items-center justify-between no-wrap"):
                            with ui.row().classes("items-center gap-2 no-wrap"):
                                ui.switch(value=is_active, on_change=lambda e, char_id=char["id"]: set_character_active(char_id, bool(e.value))).props(
                                    "dense aria-label=Include character in scene"
                                )
                                with ui.column().classes("gap-0"):
                                    ui.label(char.get("name", char["id"])).classes("text-weight-medium")
                                    ui.label("Sent to AI" if is_active else "Not sent to AI").classes("muted text-caption")
                            ui.button(icon="edit", on_click=lambda _, char_id=char["id"]: open_character_dialog(char_id)).props("flat round dense aria-label=Edit character")
                    ui.button("Add Character", icon="person_add", on_click=open_character_dialog).classes("w-full")
                    ui.button("Pin Memory", icon="push_pin", on_click=open_pin_dialog).classes("w-full")
                    ui.button("Generate Snapshot Image", icon="image", on_click=generate_image).classes("w-full")
                    ui.button("Start New Scene", icon="skip_next", on_click=open_new_scene_dialog).classes("w-full")
            with ui.tab_panel("json").classes("q-pa-none"):
                with ui.column().classes("w-full gap-3"):
                    render_json_editor(campaign["id"], right_panel.refresh)


def open_json_popout() -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    with ui.dialog() as dialog, ui.card().classes("json-popout-card q-pa-md"):
        @ui.refreshable
        def popout_content() -> None:
            with ui.column().classes("w-full gap-3"):
                render_json_editor(campaign["id"], popout_content.refresh, large=True, close_callback=dialog.close)

        popout_content()
    dialog.open()


@ui.refreshable
def input_bar() -> None:
    campaign = selected_campaign()
    with ui.column().classes("w-full panel q-pa-md gap-2 input-footer"):
        if not campaign:
            ui.label("Open a campaign to unlock play controls.").classes("muted")
            return
        with ui.row().classes("w-full"):
            mode = ui.toggle(["Book Mode", "Line-by-Line Mode"], value="Book Mode").props("unelevated")
        text = ui.textarea("Write dialogue, action, direction, hidden context, or lore updates").classes("w-full play-input").props("autogrow")

        async def submit() -> None:
            if state.get("busy"):
                ui.notify("A generation is already running.", type="warning")
                return
            if not text.value or not text.value.strip():
                return
            await generate_response(campaign["id"], text.value, mode.value)
            text.value = ""

        with ui.row():
            ui.button("Submit / Continue", icon="send", on_click=submit)
            ui.button("Background", icon="article", on_click=open_background_dialog)
            ui.button("Settings", icon="settings", on_click=open_settings_dialog)


def refresh_all() -> None:
    ui.run_javascript(CAPTURE_CENTER_SCROLL_JS)
    home_panel.refresh()
    center_panel.refresh()
    transcript_panel.refresh()
    snapshots_panel.refresh()
    right_panel.refresh()
    input_bar.refresh()
    ui.run_javascript(RESTORE_CENTER_SCROLL_JS)


async def refresh_all_preserve_scroll() -> None:
    await ui.run_javascript(CAPTURE_CENTER_SCROLL_JS)
    home_panel.refresh()
    center_panel.refresh()
    transcript_panel.refresh()
    snapshots_panel.refresh()
    right_panel.refresh()
    input_bar.refresh()
    await ui.run_javascript(RESTORE_CENTER_SCROLL_JS)


async def refresh_all_scroll_to_event(event_id: str) -> None:
    home_panel.refresh()
    center_panel.refresh()
    transcript_panel.refresh()
    snapshots_panel.refresh()
    right_panel.refresh()
    input_bar.refresh()
    await ui.run_javascript(scroll_to_event_js(event_id))


async def generate_response(
    campaign_id: str,
    content: str,
    mode: str,
    retry_guidance: str = "",
    version_group: Optional[str] = None,
) -> None:
    state["busy"] = True
    try:
        scene = store.scene(campaign_id)
        version_group = version_group or (state.get("staged_ai_event").version_group if state.get("staged_ai_event") else new_id("retry"))
        if not retry_guidance:
            user_event = Event.create(campaign_id, scene["id"], "user", content, True, version_group)
            store.append_event(campaign_id, scene["id"], user_event)
            state["staged_user_event"] = user_event
            state["last_user_payload"] = (content, mode)
        ui.notify("Generating narrative...")
        response = await generator.generate(campaign_id, content, mode, retry_guidance)
        ai_event = Event.create(campaign_id, scene["id"], "ai", response, True, version_group, {"retry_guidance": retry_guidance})
        store.append_event(campaign_id, scene["id"], ai_event)
        append_jsonl(store.campaign_path(campaign_id) / "memory/interaction_versions.jsonl", ai_event.to_dict())
        clear_staged()
        try:
            summary = await summarizer.maybe_periodic_summary(campaign_id)
            if summary:
                append_jsonl(store.campaign_path(campaign_id) / "memory/interaction_summaries.jsonl", {"timestamp": now_iso(), "summary": summary})
        except Exception as exc:
            ui.notify("Response saved, but summary generation failed: %s" % exc, type="warning", multi_line=True)
        await refresh_all_scroll_to_event(ai_event.id)
    except Exception as exc:
        notify_error(exc)
    finally:
        state["busy"] = False


async def accept_staged() -> None:
    staged = state.get("staged_ai_event")
    if not staged:
        return
    staged.accepted = True
    store.append_event(staged.campaign_id, staged.scene_id, staged)
    append_jsonl(store.campaign_path(staged.campaign_id) / "memory/interaction_versions.jsonl", staged.to_dict())
    clear_staged()
    try:
        summary = await summarizer.maybe_periodic_summary(staged.campaign_id)
        if summary:
            append_jsonl(store.campaign_path(staged.campaign_id) / "memory/interaction_summaries.jsonl", {"timestamp": now_iso(), "summary": summary})
    except Exception as exc:
        ui.notify("Accepted, but summary generation failed: %s" % exc, type="warning", multi_line=True)
    refresh_all()


def discard_staged() -> None:
    staged = state.get("staged_ai_event")
    if staged:
        append_jsonl(store.campaign_path(staged.campaign_id) / "memory/interaction_versions.jsonl", staged.to_dict())
    clear_staged()
    refresh_all()


def open_retry_dialog() -> None:
    if not state.get("staged_ai_event") or not state.get("last_user_payload"):
        return
    with ui.dialog() as dialog, ui.card().classes("w-[42rem]"):
        ui.label("Retry With Guidance").classes("text-h6")
        guidance = ui.textarea("Guidance for the replacement response").classes("w-full").props("autogrow")

        async def retry() -> None:
            if state.get("busy"):
                ui.notify("A generation is already running.", type="warning")
                return
            old = state.get("staged_ai_event")
            if not old:
                dialog.close()
                return
            old.metadata["discard_reason"] = "retry"
            append_jsonl(store.campaign_path(old.campaign_id) / "memory/interaction_versions.jsonl", old.to_dict())
            retry_campaign_id = old.campaign_id
            retry_group = old.version_group
            state["staged_ai_event"] = None
            payload = state["last_user_payload"]
            dialog.close()
            await generate_response(retry_campaign_id, payload[0], payload[1], guidance.value or "", retry_group)

        ui.button("Regenerate", icon="refresh", on_click=retry)
    dialog.open()


def open_background_dialog() -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    existing = store.background(campaign["id"])
    with ui.dialog() as dialog, ui.card().classes("w-[64rem] max-w-full"):
        ui.label("Campaign Background").classes("text-h6")
        raw = ui.textarea("Raw background dump", value=existing["raw"]).classes("w-full").props("autogrow")
        structured = ui.textarea("Structured background JSON", value=json.dumps(existing["structured"], indent=2, ensure_ascii=False)).classes("w-full").props("autogrow")

        async def structure() -> None:
            try:
                structure_button.disable()
                ui.notify("Structuring background...")
                data = await structurer.structure_campaign(campaign["id"], raw.value or "")
                structured.value = json.dumps(data, indent=2, ensure_ascii=False)
                structured.update()
                ui.notify("Background structured. Save to keep this version.")
            except Exception as exc:
                notify_error(exc)
            finally:
                structure_button.enable()

        def save() -> None:
            store.save_background(campaign["id"], raw.value or "", parse_jsonish(structured.value or "{}"))
            ui.notify("Background saved")
            dialog.close()
            refresh_all()

        with ui.row():
            structure_button = ui.button("Structure With AI", icon="auto_awesome", on_click=structure)
            ui.button("Save", icon="save", on_click=save)
    dialog.open()


def open_character_dialog(character_id: Optional[str] = None) -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    existing = store.character(campaign["id"], character_id) if character_id else {}
    raw_text = existing.get("raw_text", "")
    structured_data = {}
    if existing:
        structured_data = {
            "base_character_profile": existing.get("base_character_profile", {}),
            "current_character_state": existing.get("current_character_state", {}),
        }
    with ui.dialog() as dialog, ui.card().classes("w-[56rem] max-w-full"):
        ui.label("Edit Character" if existing else "Add Character").classes("text-h6")
        raw = ui.textarea("Paste character dump", value=raw_text).classes("w-full").props("autogrow")
        structured = ui.textarea(
            "Structured character JSON",
            value=json.dumps(structured_data, indent=2, ensure_ascii=False) if structured_data else "",
        ).classes("w-full").props("autogrow")

        async def structure() -> None:
            try:
                structure_button.disable()
                ui.notify("Structuring character...")
                data = await structurer.structure_character(campaign["id"], raw.value or "")
                structured.value = json.dumps(data, indent=2, ensure_ascii=False)
                structured.update()
                ui.notify("Character structured. Save to keep this version.")
            except Exception as exc:
                notify_error(exc)
            finally:
                structure_button.enable()

        def save() -> None:
            data = parse_jsonish(structured.value or "{}")
            if not data:
                data = {"base_character_profile": {"name": "Character"}, "current_character_state": {}}
            store.save_character(campaign["id"], raw.value or "", data, character_id=character_id)
            ui.notify("Character saved")
            dialog.close()
            refresh_all()

        with ui.row():
            structure_button = ui.button("Structure With AI", icon="auto_awesome", on_click=structure)
            ui.button("Save", icon="save", on_click=save)
    dialog.open()


def open_pin_dialog() -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    with ui.dialog() as dialog, ui.card().classes("w-[36rem]"):
        ui.label("Pin Memory").classes("text-h6")
        text = ui.textarea("Memory text").classes("w-full").props("autogrow")
        scope = ui.input("Scope", value="campaign").classes("w-full")

        def save() -> None:
            store.pin_memory(campaign["id"], text.value or "", scope.value or "campaign")
            ui.notify("Memory pinned")
            dialog.close()
            refresh_all()

        ui.button("Pin", icon="push_pin", on_click=save)
    dialog.open()


def open_new_scene_dialog() -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    with ui.dialog() as dialog, ui.card().classes("w-[42rem]"):
        ui.label("Start New Scene").classes("text-h6")
        title = ui.input("New scene title").classes("w-full")
        summary = ui.textarea("Recap / archive summary for prior scene").classes("w-full").props("autogrow")

        async def ai_summary() -> None:
            try:
                summary.value = await summarizer.summarize_recent(campaign["id"], "scene transition")
            except Exception as exc:
                notify_error(exc)

        def start() -> None:
            store.start_new_scene(campaign["id"], title.value or "New Scene", summary.value or "")
            clear_staged()
            ui.notify("New scene started")
            dialog.close()
            refresh_all()

        with ui.row():
            ui.button("Draft Recap With AI", icon="auto_awesome", on_click=ai_summary)
            ui.button("Start Scene", icon="skip_next", on_click=start)
    dialog.open()


async def generate_image() -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    if state.get("busy"):
        ui.notify("A generation is already running.", type="warning")
        return
    state["busy"] = True
    try:
        ui.notify("Generating snapshot image...")
        image_path = await image_service.generate_snapshot(campaign["id"])
        ui.notify("Image saved: %s" % image_path)
        await refresh_all_preserve_scroll()
    except Exception as exc:
        notify_error(exc)
    finally:
        state["busy"] = False


def open_settings_dialog() -> None:
    campaign = selected_campaign()
    if not campaign:
        return
    campaign_settings = store.settings(campaign["id"])
    global_settings = store.global_settings()
    models = campaign_settings["models"]
    with ui.dialog() as dialog, ui.card().classes("w-[64rem] max-w-full"):
        ui.label("Settings").classes("text-h6")
        ui.label(client.status_message()).classes("muted")
        theme = ui.select(list(THEMES.keys()), value=global_settings.get("theme", "Dawn"), label="Theme").classes("w-full")
        ui.label("Model IDs").classes("text-subtitle1")
        shortlist = ui.select({value: name for name, value in MODEL_SHORTLIST}, label="Curated shortlist").classes("w-full")
        narrative = ui.input("Narrative model", value=models["narrative_model"]).classes("w-full")
        summary_model = ui.input("Summarization model", value=models["summarization_model"]).classes("w-full")
        struct_model = ui.input("Structuring model", value=models["structuring_model"]).classes("w-full")
        image_model = ui.input("Image model", value=models.get("image_model", "")).classes("w-full")
        def apply_shortlist(e: Any) -> None:
            if e.value:
                narrative.value = e.value

        shortlist.on_value_change(apply_shortlist)
        with ui.row().classes("w-full"):
            temperature = ui.number("Temperature", value=models["temperature"], min=0, max=2, step=0.05)
            top_p = ui.number("Top P", value=models["top_p"], min=0, max=1, step=0.05)
            max_tokens = ui.number("Max tokens", value=models["max_tokens"], min=128, max=8192, step=128)
            retries = ui.number("Retries", value=models["retry_attempts"], min=0, max=5, step=1)
        prompt_tabs = ui.tabs().classes("w-full")
        editors: Dict[str, Any] = {}
        with prompt_tabs:
            for name in PROMPTS:
                ui.tab(name)
        with ui.tab_panels(prompt_tabs, value=list(PROMPTS.keys())[0]).classes("w-full"):
            for name in PROMPTS:
                with ui.tab_panel(name):
                    editors[name] = ui.textarea(name, value=store.prompt(campaign["id"], name)).classes("w-full").props("autogrow")

        def save() -> None:
            global_settings["theme"] = theme.value
            store.save_global_settings(global_settings)
            campaign_settings["models"] = {
                "narrative_model": narrative.value,
                "summarization_model": summary_model.value,
                "structuring_model": struct_model.value,
                "image_model": image_model.value,
                "temperature": float(temperature.value or 0.8),
                "top_p": float(top_p.value or 0.9),
                "max_tokens": int(max_tokens.value or 1200),
                "streaming": False,
                "retry_attempts": int(retries.value or 0),
            }
            store.save_settings(campaign["id"], campaign_settings)
            for name, editor in editors.items():
                store.save_prompt(campaign["id"], name, editor.value or "")
            ui.notify("Settings saved. Restart to fully apply theme colors.")
            dialog.close()

        ui.button("Save Settings", icon="save", on_click=save)
    dialog.open()


def playground_settings() -> Dict[str, Any]:
    settings = store.global_settings()
    playground = dict(DEFAULT_PLAYGROUND, **settings.get("playground", {}))
    playground["text_models"] = list(dict.fromkeys(playground.get("text_models", DEFAULT_PLAYGROUND["text_models"])))
    playground["image_models"] = list(dict.fromkeys(playground.get("image_models", DEFAULT_PLAYGROUND["image_models"])))
    if playground.get("default_text_model") not in playground["text_models"]:
        playground["text_models"].append(playground.get("default_text_model") or DEFAULT_PLAYGROUND["default_text_model"])
    if playground.get("default_image_model") not in playground["image_models"]:
        playground["image_models"].append(playground.get("default_image_model") or DEFAULT_PLAYGROUND["default_image_model"])
    return playground


def save_playground_settings(playground: Dict[str, Any]) -> None:
    settings = store.global_settings()
    settings["playground"] = playground
    store.save_global_settings(settings)


def model_options(models: List[str]) -> Dict[str, str]:
    return {model: model for model in models if model}


def render_template(template: str, user_input: str) -> str:
    template = template or ""
    try:
        if "{input}" in template:
            return template.format(input=user_input)
    except (KeyError, ValueError):
        pass
    return template


def clear_playground() -> None:
    state["playground_messages"] = []
    state["playground_text_input"] = ""
    state["playground_image_input"] = ""
    playground_panel.refresh()


def save_tool_default_models(text_model: str, image_model: str, apply_to_campaign: bool = True) -> None:
    settings = store.global_settings()
    settings["models"]["narrative_model"] = text_model
    settings["models"]["summarization_model"] = text_model
    settings["models"]["structuring_model"] = text_model
    settings["models"]["image_model"] = image_model
    settings["playground"]["default_text_model"] = text_model
    settings["playground"]["default_image_model"] = image_model
    store.save_global_settings(settings)

    campaign = selected_campaign()
    if campaign and apply_to_campaign:
        campaign_settings = store.settings(campaign["id"])
        campaign_settings["models"]["narrative_model"] = text_model
        campaign_settings["models"]["summarization_model"] = text_model
        campaign_settings["models"]["structuring_model"] = text_model
        campaign_settings["models"]["image_model"] = image_model
        store.save_settings(campaign["id"], campaign_settings)
        ui.notify("Default models saved and applied to the open campaign.")
    else:
        ui.notify("Default models saved.")


@ui.refreshable
def playground_panel() -> None:
    pg = playground_settings()
    campaign = selected_campaign()
    with ui.column().classes("w-full h-full gap-3"):
        with ui.row().classes("w-full items-center justify-between"):
            with ui.column().classes("gap-0"):
                ui.label("Playground").classes("text-h4")
                ui.label("Test text and image models, edit prompt templates, and set the app defaults.").classes("muted")
            with ui.row().classes("items-center gap-2"):
                ui.button("Clear", icon="delete_sweep", on_click=clear_playground)
                ui.button("Back to Narrative", icon="arrow_back", on_click=lambda: ui.navigate.to("/narrative" if selected_campaign() else "/"))

        tabs = ui.tabs(value="test").classes("w-full")
        with tabs:
            ui.tab("test", label="Test", icon="science")
            ui.tab("templates", label="Prompt Templates", icon="edit_note")
            ui.tab("models", label="Models & Defaults", icon="tune")

        with ui.tab_panels(tabs, value="test").classes("w-full grow min-h-0"):
            with ui.tab_panel("test").classes("q-pa-none h-full"):
                with ui.row().classes("w-full h-full no-wrap gap-4"):
                    with ui.column().classes("panel q-pa-md fixed-panel").style("flex: 0 0 min(520px, 38vw); width: min(520px, 38vw);"):
                        ui.label("Text Model").classes("text-h6")
                        text_model = ui.select(model_options(pg["text_models"]), value=pg["default_text_model"], label="Text model").classes("w-full")
                        with ui.row().classes("w-full"):
                            temperature = ui.number("Temperature", value=store.global_settings()["models"].get("temperature", 0.8), min=0, max=2, step=0.05)
                            top_p = ui.number("Top P", value=store.global_settings()["models"].get("top_p", 0.9), min=0, max=1, step=0.05)
                            max_tokens = ui.number("Max tokens", value=store.global_settings()["models"].get("max_tokens", 1200), min=64, max=8192, step=128)
                        text_input = ui.textarea("Message to send", value=state.get("playground_text_input", "")).classes("w-full").props("autogrow")
                        ui.label("Image Model").classes("text-h6 q-mt-md")
                        image_model = ui.select(model_options(pg["image_models"]), value=pg["default_image_model"], label="Image model").classes("w-full")
                        image_input = ui.textarea("Image request", value=state.get("playground_image_input", "")).classes("w-full").props("autogrow")

                        async def run_text() -> None:
                            if state.get("playground_busy"):
                                ui.notify("A playground generation is already running.", type="warning")
                                return
                            if not text_input.value or not text_input.value.strip():
                                return
                            state["playground_busy"] = True
                            state["playground_text_input"] = text_input.value
                            try:
                                system_prompt = render_template(pg.get("text_prompt_template", ""), text_input.value)
                                response = await client.chat(
                                    [{"role": "system", "content": system_prompt}, {"role": "user", "content": text_input.value}],
                                    model=text_model.value,
                                    temperature=float(temperature.value or 0.8),
                                    top_p=float(top_p.value or 0.9),
                                    max_tokens=int(max_tokens.value or 1200),
                                    retry_attempts=store.global_settings()["models"].get("retry_attempts", 2),
                                )
                                state["playground_messages"].append(
                                    {
                                        "kind": "text",
                                        "model": text_model.value,
                                        "input": text_input.value,
                                        "prompt": system_prompt,
                                        "output": response,
                                    }
                                )
                                playground_panel.refresh()
                            except Exception as exc:
                                notify_error(exc)
                            finally:
                                state["playground_busy"] = False

                        async def run_image() -> None:
                            if state.get("playground_busy"):
                                ui.notify("A playground generation is already running.", type="warning")
                                return
                            if not image_input.value or not image_input.value.strip():
                                return
                            state["playground_busy"] = True
                            state["playground_image_input"] = image_input.value
                            try:
                                visual_prompt = render_template(pg.get("image_prompt_template", ""), image_input.value)
                                image_bytes = await client.image(visual_prompt, image_model.value)
                                mime = "image/png"
                                if image_bytes.startswith(b"\xff\xd8\xff"):
                                    mime = "image/jpeg"
                                elif image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP":
                                    mime = "image/webp"
                                data_url = "data:%s;base64,%s" % (mime, base64.b64encode(image_bytes).decode("ascii"))
                                state["playground_messages"].append(
                                    {
                                        "kind": "image",
                                        "model": image_model.value,
                                        "input": image_input.value,
                                        "prompt": visual_prompt,
                                        "output": data_url,
                                    }
                                )
                                playground_panel.refresh()
                            except Exception as exc:
                                notify_error(exc)
                            finally:
                                state["playground_busy"] = False

                        with ui.row().classes("q-mt-sm"):
                            ui.button("Send Text", icon="send", on_click=run_text)
                            ui.button("Generate Image", icon="image", on_click=run_image)

                    with ui.column().classes("grow min-w-0 center-scroll gap-3"):
                        ui.label("Results").classes("text-h6")
                        if not state["playground_messages"]:
                            ui.label("No playground runs yet.").classes("muted")
                        for item in reversed(state["playground_messages"]):
                            with ui.column().classes("w-full panel q-pa-md playground-result"):
                                with ui.row().classes("w-full items-center justify-between"):
                                    ui.label("%s · %s" % (item["kind"].title(), item["model"])).classes("text-weight-medium")
                                    ui.label("Prompt used").classes("muted text-caption")
                                ui.label("Input").classes("text-caption muted")
                                ui.markdown(display_text(item["input"])).classes("transcript")
                                with ui.expansion("Template output sent to model").classes("w-full").props("dense"):
                                    ui.markdown("```text\n%s\n```" % item["prompt"]).classes("w-full")
                                if item["kind"] == "text":
                                    ui.label("Response").classes("text-caption muted")
                                    ui.markdown(display_text(item["output"])).classes("transcript")
                                else:
                                    ui.image(item["output"]).classes("w-full rounded-borders")

            with ui.tab_panel("templates").classes("q-pa-none h-full"):
                with ui.column().classes("w-full h-full center-scroll gap-4"):
                    with ui.column().classes("panel q-pa-md w-full gap-3"):
                        ui.label("Playground Test Templates").classes("text-h6")
                        text_template = ui.textarea("Text test system prompt", value=pg.get("text_prompt_template", "")).classes("w-full").props("autogrow")
                        image_template = ui.textarea("Image test prompt template", value=pg.get("image_prompt_template", "")).classes("w-full").props("autogrow")

                        def save_templates() -> None:
                            pg["text_prompt_template"] = text_template.value or ""
                            pg["image_prompt_template"] = image_template.value or ""
                            save_playground_settings(pg)
                            ui.notify("Playground templates saved.")

                        ui.button("Save Playground Templates", icon="save", on_click=save_templates)

                    with ui.column().classes("panel q-pa-md w-full gap-3"):
                        ui.label("Campaign Prompt Templates").classes("text-h6")
                        if not campaign:
                            ui.label("Open a campaign to edit the prompts used by the narrative tool.").classes("muted")
                        else:
                            prompt_tabs = ui.tabs().classes("w-full")
                            editors: Dict[str, Any] = {}
                            with prompt_tabs:
                                for name in PROMPTS:
                                    ui.tab(name)
                            with ui.tab_panels(prompt_tabs, value=list(PROMPTS.keys())[0]).classes("w-full"):
                                for name in PROMPTS:
                                    with ui.tab_panel(name):
                                        editors[name] = ui.textarea(name, value=store.prompt(campaign["id"], name)).classes("w-full").props("autogrow")

                            def save_campaign_prompts() -> None:
                                for name, editor in editors.items():
                                    store.save_prompt(campaign["id"], name, editor.value or "")
                                ui.notify("Campaign prompts saved.")

                            ui.button("Save Campaign Prompts", icon="save", on_click=save_campaign_prompts)

            with ui.tab_panel("models").classes("q-pa-none h-full"):
                with ui.column().classes("w-full h-full center-scroll gap-4"):
                    with ui.column().classes("panel q-pa-md w-full gap-3"):
                        ui.label("Available Playground Models").classes("text-h6")
                        text_models = ui.textarea("Text model IDs, one per line", value="\n".join(pg["text_models"])).classes("w-full").props("autogrow")
                        image_models = ui.textarea("Image model IDs, one per line", value="\n".join(pg["image_models"])).classes("w-full").props("autogrow")
                        shortlist = ui.select({value: name for name, value in MODEL_SHORTLIST}, label="Add from curated shortlist").classes("w-full")

                        def add_shortlist(e: Any) -> None:
                            if not e.value:
                                return
                            lines = [line.strip() for line in (text_models.value or "").splitlines() if line.strip()]
                            image_lines = [line.strip() for line in (image_models.value or "").splitlines() if line.strip()]
                            if "FLUX" in e.value or "image" in e.value.lower() or "black-forest-labs" in e.value:
                                if e.value not in image_lines:
                                    image_lines.append(e.value)
                                    image_models.value = "\n".join(image_lines)
                            elif e.value not in lines:
                                lines.append(e.value)
                                text_models.value = "\n".join(lines)

                        shortlist.on_value_change(add_shortlist)

                        def save_model_lists() -> None:
                            pg["text_models"] = list(dict.fromkeys([line.strip() for line in (text_models.value or "").splitlines() if line.strip()]))
                            pg["image_models"] = list(dict.fromkeys([line.strip() for line in (image_models.value or "").splitlines() if line.strip()]))
                            pg["default_text_model"] = pg["default_text_model"] if pg["default_text_model"] in pg["text_models"] else (pg["text_models"][0] if pg["text_models"] else "")
                            pg["default_image_model"] = pg["default_image_model"] if pg["default_image_model"] in pg["image_models"] else (pg["image_models"][0] if pg["image_models"] else "")
                            save_playground_settings(pg)
                            ui.notify("Model lists saved.")
                            playground_panel.refresh()

                        ui.button("Save Model Lists", icon="save", on_click=save_model_lists)

                    with ui.column().classes("panel q-pa-md w-full gap-3"):
                        ui.label("Default Models Used By The Tool").classes("text-h6")
                        default_text = ui.select(model_options(pg["text_models"]), value=pg.get("default_text_model"), label="Default text model").classes("w-full")
                        default_image = ui.select(model_options(pg["image_models"]), value=pg.get("default_image_model"), label="Default image model").classes("w-full")
                        apply_campaign = ui.checkbox("Apply to the currently open campaign too", value=True).classes("w-full")
                        campaign_name = campaign["name"] if campaign else "No campaign is currently open"
                        ui.label(campaign_name).classes("muted")

                        def save_defaults() -> None:
                            if not default_text.value or not default_image.value:
                                ui.notify("Choose both a text model and an image model first.", type="warning")
                                return
                            save_tool_default_models(default_text.value, default_image.value, bool(apply_campaign.value))
                            playground_panel.refresh()

                        ui.button("Save Default Models", icon="save", on_click=save_defaults)


@ui.page("/")
def main_page() -> None:
    apply_theme()
    render_header("home")
    home_panel()


@ui.page("/narrative")
def narrative_page() -> None:
    apply_theme()
    render_header("studio")
    campaign = selected_campaign()
    if not campaign:
        with ui.column().classes("home-shell w-full q-pa-xl gap-4 items-center justify-center"):
            ui.label("Choose a narrative first.").classes("text-h5")
            ui.button("Go Home", icon="home", on_click=lambda: ui.navigate.to("/"))
        return
    with ui.column().classes("w-full narrative-layout"):
        with ui.row().classes("w-full q-px-md q-pt-md items-center justify-between narrative-topbar"):
            ui.label(campaign.get("name", "Narrative")).classes("text-subtitle1 text-weight-medium")
            ui.button("Home", icon="home", on_click=lambda: ui.navigate.to("/"))
        with ui.row().classes("app-shell w-full no-wrap q-pa-md gap-4 items-stretch"):
            with ui.column().classes("grow min-w-0 center-scroll"):
                center_panel()
            with ui.column().classes("fixed-panel right-rail"):
                right_panel()
    with ui.footer().classes("bg-transparent"):
        input_bar()


@ui.page("/playground")
def playground_page() -> None:
    apply_theme()
    render_header("playground")
    with ui.row().classes("playground-shell w-full no-wrap q-pa-md gap-4 items-stretch"):
        playground_panel()


if __name__ in {"__main__", "__mp_main__"}:
    app.add_static_files("/campaigns", str(store.campaigns_dir))
    app.add_static_files("/assets", str(Path(__file__).resolve().parent / "assets"))
    ui.run(title=BRAND_NAME, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")), reload=False)
