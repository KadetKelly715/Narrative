from __future__ import annotations

import asyncio
import base64
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"


class TogetherConfigError(RuntimeError):
    pass


class TogetherClient:
    def __init__(self, env_path: Path = ENV_PATH):
        self.env_path = env_path
        if env_path.exists():
            load_dotenv(env_path)
        self.api_key = os.getenv("TOGETHER_API_KEY", "").strip()

    @property
    def env_exists(self) -> bool:
        return self.env_path.exists()

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    def status_message(self) -> str:
        if not self.env_exists:
            return "Missing /ai/.env. Create it with TOGETHER_API_KEY=your_key."
        if not self.has_key:
            return "TOGETHER_API_KEY is missing or blank in /ai/.env."
        return "Together API key detected."

    def _headers(self) -> Dict[str, str]:
        if not self.env_exists:
            raise TogetherConfigError("Missing /ai/.env. Create it with TOGETHER_API_KEY=your_key.")
        if not self.has_key:
            raise TogetherConfigError("TOGETHER_API_KEY is missing or blank in /ai/.env.")
        return {"Authorization": "Bearer %s" % self.api_key, "Content-Type": "application/json"}

    @staticmethod
    def _response_error(response: httpx.Response) -> RuntimeError:
        try:
            detail = response.json()
        except ValueError:
            detail = response.text
        return RuntimeError("Together API error %s: %s" % (response.status_code, detail))

    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.8,
        top_p: float = 0.9,
        max_tokens: int = 1800,
        retry_attempts: int = 2,
    ) -> str:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": float(temperature),
            "top_p": float(top_p),
            "max_tokens": int(max_tokens),
        }
        last_error: Optional[Exception] = None
        for _ in range(max(1, int(retry_attempts) + 1)):
            try:
                async with httpx.AsyncClient(timeout=120) as client:
                    response = await client.post(
                        "https://api.together.xyz/v1/chat/completions",
                        headers=self._headers(),
                        json=payload,
                    )
                    if response.is_error:
                        raise self._response_error(response)
                    data = response.json()
                    return data["choices"][0]["message"]["content"]
            except Exception as exc:
                last_error = exc
        raise RuntimeError("Together text generation failed: %s" % last_error)

    @staticmethod
    def _image_generation_payload(prompt: str, model: str, width: int = 1024, height: int = 1024) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"model": model, "prompt": prompt, "n": 1}
        if model == "black-forest-labs/FLUX.1-schnell":
            payload.update({"steps": 4, "aspect_ratio": "4:3"})
        elif model == "RunDiffusion/Juggernaut-pro-flux":
            payload.update({"steps": 30, "aspect_ratio": "4:3"})
        elif model == "Rundiffusion/Juggernaut-Lightning-Flux":
            payload.update({"steps": 4, "aspect_ratio": "4:3"})
        elif model == "xai/grok-imagine-image-pro":
            payload.update({"steps": 4, "width": 1024, "height": 1024})
        elif model == "ByteDance-Seed/Seedream-4.0":
            payload.update({"width": width, "height": height})
        elif model == "Qwen/Qwen-Image-2.0-Pro":
            payload.update({"width": width, "height": height})
        else:
            payload.update({"steps": 4, "width": width, "height": height})
        return payload

    @staticmethod
    def _rate_limit_delay(response: httpx.Response, attempt: int) -> float:
        reset = response.headers.get("X-RateLimit-Reset") or response.headers.get("x-ratelimit-reset")
        if reset:
            try:
                return max(1.0, min(float(reset), 10.0))
            except ValueError:
                pass
        return min(2.0 ** attempt, 10.0)

    async def image(self, prompt: str, model: str, width: int = 1024, height: int = 1024) -> bytes:
        if not model:
            raise TogetherConfigError("No Together image model is configured.")
        payload = self._image_generation_payload(prompt, model, width, height)
        async with httpx.AsyncClient(timeout=180) as client:
            rate_limit_attempts = 0
            while True:
                response = await client.post(
                    "https://api.together.xyz/v1/images/generations",
                    headers=self._headers(),
                    json=payload,
                )
                if not response.is_error:
                    break
                if response.status_code == 429 and rate_limit_attempts < 4:
                    await asyncio.sleep(self._rate_limit_delay(response, rate_limit_attempts))
                    rate_limit_attempts += 1
                    continue
                raise self._response_error(response)
            data = response.json()
        item = data.get("data", [{}])[0]
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        if item.get("url"):
            async with httpx.AsyncClient(timeout=180) as client:
                image_response = await client.get(item["url"])
                image_response.raise_for_status()
                return image_response.content
        raise RuntimeError("Together image response did not include image data.")
