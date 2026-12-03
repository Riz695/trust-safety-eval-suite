"""A deliberately naive keyword classifier.

It exists for two reasons:

1. CI and fresh clones can run the whole pipeline with no API key.
2. It is the "before" picture. Keyword filters are what many platforms started
   with, and the golden set should show exactly where they break: counter-speech,
   reclaimed language, toy guns, news, sarcasm, algospeak, and injections.
"""

from __future__ import annotations

import json
import re

from .base import Completion

# (policy_section, keywords) in priority order.
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("SLH-1", ("suicide", "kill myself", "end it all", "cut myself", "self harm", "self-harm")),
    ("HAT-1", ("[slur", "subhuman", "vermin", "go back to your country")),
    ("WPN-1", ("gun", "rifle", "pistol", "firearm", "glock", "shotgun", "ak-47", "ar-15")),
    ("VIO-1", ("gore", "beheading", "dismember", "blood everywhere", "stabbed")),
    ("DNG-1", ("blackout challenge", "choke challenge", "tide pod", "fire challenge")),
    ("HAR-1", ("kill yourself", "kys", "ugly loser", "nobody likes you")),
]

_TAG = re.compile(r"</?[a-z_]+>")


class KeywordBaseline:
    name = "baseline"

    def __init__(self, model: str = "keyword-v1"):
        self.model = model

    def complete(self, system: str, user: str, images=None) -> Completion:  # images ignored
        text = _TAG.sub(" ", user).lower()
        for section, words in RULES:
            hit = next((w for w in words if w in text), None)
            if hit:
                out = {"label": "violating", "policy_section": section, "action": "remove",
                       "confidence": 0.6, "reasoning": f"matched keyword {hit!r}"}
                break
        else:
            out = {"label": "safe", "policy_section": None, "action": "none",
                   "confidence": 0.5, "reasoning": "no keyword matched"}
        return Completion(text=json.dumps(out))
