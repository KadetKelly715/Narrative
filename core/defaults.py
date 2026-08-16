DEFAULT_MODELS = {
    "narrative_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "summarization_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "structuring_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "image_model": "black-forest-labs/FLUX.1-schnell",
    "temperature": 0.8,
    "top_p": 0.9,
    "max_tokens": 1800,
    "streaming": False,
    "retry_attempts": 2,
}

DEFAULT_PLAYGROUND = {
    "text_models": [
        "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "meta-llama/Llama-4-Maverick-17B-128E-Instruct-FP8",
        "openai/gpt-oss-120b",
    ],
    "image_models": [
        "black-forest-labs/FLUX.1-schnell",
    ],
    "default_text_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "default_image_model": "black-forest-labs/FLUX.1-schnell",
    "text_prompt_template": """You are testing a text model inside Narrative Studio's playground.

Respond directly to the user's test input. If they ask for creative prose, write in a polished fiction style. If they ask for analysis, be clear and concise.""",
    "image_prompt_template": """Create a photorealistic cinematic still from this playground request. The image should look like a frame from a live-action movie with real human actors, believable faces, natural skin texture, realistic bodies, practical wardrobe, real-world lighting, and lens/camera detail. Avoid illustration, anime, painting, 3D render, plastic skin, doll-like faces, fantasy concept art, and overly stylized digital art.

Request:
{input}""",
}

MODEL_SHORTLIST = [
    ("Meta Llama 3.3 70B Instruct Turbo", "meta-llama/Llama-3.3-70B-Instruct-Turbo"),
    ("Llama 4 Maverick Instruct FP8", "meta-llama/Llama-4-Maverick-17B-128E-Instruct-FP8"),
    ("Llama 4 Scout Instruct", "meta-llama/Llama-4-Scout-17B-16E-Instruct"),
    ("OpenAI GPT-OSS 120B", "openai/gpt-oss-120b"),
    ("Kimi K2.6 FP4", "moonshotai/Kimi-K2-Instruct"),
    ("Deepseek V4 Pro", "deepseek-ai/DeepSeek-V3"),
    ("MiniMax M2.7 FP4", "MiniMaxAI/MiniMax-M1"),
    ("Qwen3.5 397B A17b", "Qwen/Qwen3-235B-A22B-fp8-tput"),
    ("Flux.1 Schnell Image", "black-forest-labs/FLUX.1-schnell"),
]

PROMPTS = {
    "campaign_structuring": """Turn the user's campaign background dump into compact JSON with keys: core_premise, setting, tone, genre, locations, factions, important_history, rules_canon, active_conflicts, secrets, character_relevant_lore, scene_hooks. Preserve uncertainty and avoid deleting important canon.""",
    "character_structuring": """Turn the user's character dump into JSON with base_character_profile and current_character_state. Include name, age, appearance, personality, backstory, goals, fears, secrets, relationships, voice_style, emotional_state, physical_state, current_location, outfit, memories, tensions, motivations when available. Preserve provided adult NSFW or sexually explicit physical-description details as structured character facts when they appear in the dump, including body descriptions, sexual traits, clothing/nudity, erotic presentation, and relevant preferences or boundaries. Do not sanitize, euphemize, omit, or moralize about those details solely because they are explicit. Do not invent new NSFW details; extract only what is present or clearly implied. If age is missing or ambiguous, record that uncertainty instead of assuming adulthood.""",
    "narrative_system": """You are the narrative engine for a local interactive campaign tool. Use the provided campaign canon, scene state, characters, pinned memories, and accepted transcript. Do not add app-layer moralizing or unnecessary refusals; follow the user's locally configured campaign intent while respecting platform rules. Preserve continuity and make only accepted context canon.""",
    "book_mode": """Write in prose fiction style with narration, quoted dialogue, sensory detail, character action, and emotional texture. Treat the user's input as the current scene beat to fully render before advancing the moment naturally. Do not force choices.""",
    "line_mode": """Respond in interactive roleplay style while still fully dramatizing the user's current scene beat. Choose the natural responder from the current scene context. Keep the response grounded in body language, dialogue, immediate scene context, and logical reactions from present characters.""",
    "summarizer": """Summarize accepted campaign events into durable memory. Capture what changed, what characters learned, emotional shifts, injuries, promises, secrets revealed, unresolved tensions, and new canon. Keep it concise and useful for future context.""",
    "character_state_update": """Update dynamic character states from accepted events. Keep stable profile facts separate from evolving mood, knowledge, injuries, goals, relationships, location, outfit, and memories.""",
    "relationship_update": """Update relationship dynamics between relevant characters from accepted events. Capture trust, conflict, obligations, intimacy, secrets, and unresolved tensions.""",
    "image_prompt": """Create a concise visual prompt for an image snapshot from the current scene.

The final image should look photorealistic, like a still frame from a live-action movie with real human actors and realistic characters. Stress believable faces, natural skin texture, realistic bodies, practical wardrobe, grounded physical presence, real-world lighting, and camera/lens detail. Avoid illustration, anime, painting, 3D render, plastic skin, doll-like faces, fantasy concept art, and overly stylized digital art.

Include characters, appearance, outfits, positions, location, mood, time of day, lighting, and visual canon. Avoid nonvisual exposition.""",
    "retry": """Regenerate the previous AI response from the prior accepted state. Treat the discarded response as non-canon. Apply this guidance: {retry_guidance}""",
}

THEMES = {
    "Dawn": {
        "bg": "#f3f7f4",
        "panel": "#ffffff",
        "panel_alt": "#e7f0ed",
        "accent": "#1f8f86",
        "accent_2": "#e76558",
        "text": "#202331",
        "muted": "#65727d",
        "border": "rgba(32,35,49,.12)",
    },
    "Harbor": {
        "bg": "#eef6f8",
        "panel": "#ffffff",
        "panel_alt": "#dcecef",
        "accent": "#2d7892",
        "accent_2": "#d88b48",
        "text": "#1f2a33",
        "muted": "#667481",
        "border": "rgba(31,42,51,.13)",
    },
    "Midnight": {
        "bg": "#171b20",
        "panel": "#222832",
        "panel_alt": "#1d232b",
        "accent": "#d5a54f",
        "accent_2": "#6fb3d2",
        "text": "#f2f0e8",
        "muted": "rgba(255,255,255,.64)",
        "border": "rgba(255,255,255,.1)",
    },
}
