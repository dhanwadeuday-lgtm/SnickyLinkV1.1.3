"""AI photo verification providers (spec section 3).

Production: OpenAIVisionProvider — sends the evidence photo + the Snick's
requirements to a vision model and receives a structured criteria evaluation.
The MockAIProvider exists ONLY for tests/dev and is refused in production
(config.validate_production).

The provider returns a normalized result:
{
  "result": "VERIFIED" | "REVIEW_REQUIRED" | "FAILED",
  "confidence": 0.0-1.0,
  "criteria": {"two_people": bool, "shared_scene": bool,
               "context_match": bool, "quality_ok": bool},
  "model_version": str,
}
AI reasoning is never exposed to end users — only the coarse result.
Thresholds are configurable (AI_VERIFIED_THRESHOLD / AI_REVIEW_THRESHOLD).
"""
import base64
import json
import os
import urllib.request
from .config import settings

CRITERIA_KEYS = ["two_people", "shared_scene", "context_match", "quality_ok"]


def _status_for(confidence: float) -> str:
    if confidence >= settings.AI_VERIFIED_THRESHOLD:
        return "VERIFIED"
    if confidence >= settings.AI_REVIEW_THRESHOLD:
        return "REVIEW_REQUIRED"
    return "FAILED"


class AIProvider:
    name = "abstract"

    def analyze_photo(self, image_bytes: bytes | None, mime: str,
                      task_title: str, task_description: str,
                      spec: dict) -> dict:
        raise NotImplementedError


class OpenAIVisionProvider(AIProvider):
    """Real AI verification against the Snick's actual requirements."""
    name = "openai-vision"

    def __init__(self, model: str | None = None):
        self.model = model or settings.AI_MODEL
        self.api_key = os.getenv("OPENAI_API_KEY", "")
        self.base_url = os.getenv("OPENAI_BASE_URL",
                                  "https://api.openai.com/v1").rstrip("/")

    def analyze_photo(self, image_bytes, mime, task_title, task_description,
                      spec) -> dict:
        if not image_bytes:
            return {"result": "FAILED", "confidence": 0.0,
                    "criteria": {k: False for k in CRITERIA_KEYS},
                    "model_version": self.model}
        requirements = spec.get("requirements") or {}
        req_text = "; ".join(f"{k}: {v}" for k, v in requirements.items()) \
            or "a genuine photo of the couple doing the activity together"
        prompt = (
            "You are a strict but fair photo verifier for a couples' "
            "relationship app. A couple submitted this photo as evidence for "
            f"the task: \"{task_title}\" — {task_description}\n"
            f"Task-specific requirements: {req_text}\n"
            "Evaluate the photo and answer ONLY with a JSON object:\n"
            '{"two_people": bool (are two people or clear couple context '
            'visible/implied when the task requires it), '
            '"shared_scene": bool (single coherent real scene, not a collage '
            'or screenshot), '
            '"context_match": bool (does the content plausibly match the '
            'task), '
            '"quality_ok": bool (image is a real photo, not blank/noise), '
            '"confidence": number 0-1 (overall confidence the task was '
            'genuinely completed)}'
        )
        b64 = base64.b64encode(image_bytes).decode()
        body = json.dumps({
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url",
                     "image_url": {"url": f"data:{mime};base64,{b64}",
                                   "detail": "low"}},
                ],
            }],
            "response_format": {"type": "json_object"},
            "max_tokens": 200,
            "temperature": 0,
        }).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.api_key}"})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                data = json.loads(r.read().decode())
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            criteria = {k: bool(parsed.get(k, False)) for k in CRITERIA_KEYS}
            conf = float(parsed.get("confidence", 0.0))
            conf = max(0.0, min(1.0, conf))
            # hard gates: unusable image can never verify
            if not criteria["quality_ok"]:
                conf = min(conf, settings.AI_REVIEW_THRESHOLD - 0.01)
            return {"result": _status_for(conf), "confidence": conf,
                    "criteria": criteria, "model_version": self.model}
        except Exception:
            # provider outage → route to human review, never silently pass
            return {"result": "REVIEW_REQUIRED", "confidence": 0.5,
                    "criteria": {k: False for k in CRITERIA_KEYS},
                    "model_version": f"{self.model}(unavailable)"}


class MockAIProvider(AIProvider):
    """Deterministic mock — TESTS AND LOCAL DEV ONLY (refused in production)."""
    name = "mock"

    def analyze_photo(self, image_bytes, mime, task_title, task_description,
                      spec) -> dict:
        size = len(image_bytes or b"")
        conf = 0.92 if size > 5000 else (0.70 if size > 0 else 0.2)
        criteria = {k: conf >= settings.AI_VERIFIED_THRESHOLD
                    for k in CRITERIA_KEYS}
        criteria["quality_ok"] = size > 0
        return {"result": _status_for(conf), "confidence": conf,
                "criteria": criteria, "model_version": "mock-ai-v1"}


def build_provider() -> AIProvider:
    choice = settings.AI_PROVIDER
    if choice == "mock":
        if settings.is_production:
            raise RuntimeError("Mock AI provider is forbidden in production")
        return MockAIProvider()
    if choice == "openai" or (not choice and os.getenv("OPENAI_API_KEY")):
        return OpenAIVisionProvider()
    if settings.is_production:
        raise RuntimeError("No AI provider configured for production")
    return MockAIProvider()


ai_provider: AIProvider = build_provider()
