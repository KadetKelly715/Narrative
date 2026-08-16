# Narrative Studio

Local-first campaign engine for interactive narrative play with Together AI.

## Launch

```bash
cd /Users/dmclernan/ai
./launch.sh
```

The app runs at:

```text
http://127.0.0.1:8080
```

## Environment

Create `/Users/dmclernan/ai/.env` with:

```env
TOGETHER_API_KEY=your_actual_key_here
```

The UI only shows whether a key is detected. It does not display the key.

## Data

Campaigns are stored locally under:

```text
/Users/dmclernan/ai/campaigns/
```

Each campaign contains readable JSON, Markdown, and JSONL files for background,
characters, scenes, transcripts, memories, prompts, settings, snapshots, and exports.

## First Use

1. Create a campaign.
2. Open `Background` and paste a lore dump.
3. Use `Structure With AI` if you want Together AI to categorize the dump.
4. Add characters from text dumps.
5. Play from the bottom input bar.
6. AI responses are saved to canon automatically so you can keep playing without a manual approval step.

## Smoke Test

To exercise the storage and Together AI service path end to end:

```bash
cd /Users/dmclernan/ai
. .venv/bin/activate
python scripts/e2e_smoke.py
```

This creates a test campaign, structures background and characters, generates
narrative text, stores a discarded retry version, summarizes the scene, and
generates a snapshot image if the configured image model is available.
