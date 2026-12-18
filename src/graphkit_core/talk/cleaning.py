"""Cleaning what was heard (qt-graphkit D68, no Qt, optional and off by default).

**S1-mini by Superwhisper**: a small text normalizer run on the recogniser's words: fillers out,
self-corrections applied, punctuation in; English only. It runs on an Ollama server the person
names in the settings (hand-written, in the settings file)::

    [cleaner]
    url = "http://gpu-box.local:11434"   # an Ollama server with the model pulled
    model = "hf.co/superwhisper/s1-mini-GGUF:Q4_K_M"

The model's licence is Apache 2.0 with an added term: it must keep being named "S1-mini" by
"Superwhisper". The terms are to be reviewed before it is used by default, so a quick note's
"Clean spoken words" choice is off until then. The words as heard are always kept beside the
cleaned ones. Super-notes takes its command words out by rule before anything is cleaned.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

NAME = "S1-mini by Superwhisper"
MODEL = "hf.co/superwhisper/s1-mini-GGUF:Q4_K_M"
# required exactly, per the model card
SYSTEM = (
    "You are a text normalizer for speech-to-text transcripts. The input begins with a control "
    "line specifying the styling, structure, and context settings; clean the transcript to match "
    "those settings and output only the cleaned text."
)


@dataclass(frozen=True)
class CleanerConfig:
    url: str = ""
    model: str = MODEL

    @classmethod
    def read(cls, data: Mapping[str, Any] | None) -> CleanerConfig:
        """From the settings' ``[cleaner]`` table (kept by the settings as an unknown key)."""
        data = data if isinstance(data, Mapping) else {}
        return cls(str(data.get("url", "") or ""), str(data.get("model", "") or MODEL))

    @property
    def ready(self) -> bool:
        return bool(self.url)


def prompt(text: str, styling: str, structure: str, context: str) -> str:
    """The prompt laid out by hand, ending in the empty think block the model card requires
    (Ollama's own think flag does not stop this model's template from thinking)."""
    control = f"[Styling: {styling}] [Structure: {structure}] [Context: {context}]"
    return (
        f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{control}\n{text}<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def clean(
    config: CleanerConfig,
    text: str,
    styling: str = "semi-formal",
    structure: str = "prose",
    context: str = "general",
    timeout: float = 20,
) -> str:
    """The heard words cleaned; raises OSError (or ValueError) when the cleaner is not there."""
    if not text.strip():
        return ""
    if not config.ready:
        raise ValueError("no cleaner is set ([cleaner] url in the settings)")
    body = {
        "model": config.model,
        "stream": False,
        "raw": True,
        "prompt": prompt(text, styling, structure, context),
        "keep_alive": "30m",
        "options": {
            "temperature": 0,
            "num_predict": int(len(text.split()) * 2 + 32),
            "stop": ["<|im_end|>"],
        },
    }
    req = urllib.request.Request(
        f"{config.url.rstrip('/')}/api/generate",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return str(json.loads(r.read())["response"]).strip()
