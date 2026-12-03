"""A form as data (``describe.form``): the fields a host asks for, with their defaults and
limits. The host draws them (VS Code: one quick pick or input box per field; later a webview
for forms with many fields) and sends the values back with ``events.submit``. It checks
``required`` and ``max`` as the person types; the core checks everything again on submit.

Kinds: ``text``; ``choice`` (one of ``choices``; an empty value means none, when the field is
not required); ``number`` (a whole number from ``min`` to ``max``; empty: none); ``flag``
(``true`` or ``false``); ``readonly`` (shown, never asked, never sent back).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

KINDS = ("text", "choice", "number", "flag", "readonly")
FLAG = ("true", "false")


@dataclass
class Choice:
    value: str
    label: str
    description: str = ""
    detail: str = ""


@dataclass
class Field:
    key: str
    label: str  # the prompt
    kind: str = "text"
    value: str = ""  # the default
    choices: list[Choice] = field(default_factory=list)  # kind "choice"
    required: bool = False
    max: int = 0  # text: characters, number: the largest value; 0: no limit
    placeholder: str = ""
    min: int = 0  # number: the smallest value

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"a field's kind is one of {KINDS}: {self.kind!r}")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"key": self.key, "label": self.label, "kind": self.kind}
        if self.value:
            out["value"] = self.value
        if self.choices:
            out["choices"] = [
                {k: v for k, v in vars(c).items() if v or k in ("value", "label")}
                for c in self.choices
            ]
        if self.required:
            out["required"] = True
        if self.max:
            out["max"] = self.max
        if self.placeholder:
            out["placeholder"] = self.placeholder
        if self.kind == "number":
            out["min"] = self.min
        return out

    def check(self, value: Any) -> str:
        """The problem with ``value``, or ""."""
        text = "" if value is None else str(value)
        if self.required and not text.strip():
            return f"{self.label}: required"
        if self.kind == "number":
            if not text.strip():
                return ""
            try:
                n = int(text.strip())
            except ValueError:
                return f"{self.label}: a whole number, not {text!r}"
            if n < self.min or (self.max and n > self.max):
                top = f" to {self.max}" if self.max else " or more"
                return f"{self.label}: from {self.min}{top}"
            return ""
        if self.kind == "flag" and text not in FLAG:
            return f"{self.label}: true or false, not {text!r}"
        if self.max and len(text.strip()) > self.max:
            return f"{self.label}: at most {self.max} characters ({len(text.strip())})"
        if self.kind == "choice" and text and text not in {c.value for c in self.choices}:
            return f"{self.label}: not one of the choices: {text!r}"
        return ""


@dataclass
class Form:
    id: str  # what events.submit names: "capture", "target"
    title: str
    fields: list[Field]
    submit: str = "Save"
    context: dict[str, Any] = field(default_factory=dict)  # sent back unchanged with the values
    # "steps": ask every field in turn (a new thing); "menu": list the fields with their values
    # and let the person change any of them (editing something that exists)
    mode: str = "steps"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "form": self.id,
            "title": self.title,
            "fields": [f.to_dict() for f in self.fields],
            "submit": self.submit,
        }
        if self.mode != "steps":
            out["mode"] = self.mode
        if self.context:
            out["context"] = self.context
        return out

    def values(self, given: dict[str, Any]) -> dict[str, str]:
        """The submitted values, each checked; raises ValueError naming every problem. A
        ``readonly`` field is neither checked nor returned."""
        asked = [f for f in self.fields if f.kind != "readonly"]
        problems = [p for f in asked if (p := f.check(given.get(f.key, f.value)))]
        if problems:
            raise ValueError("; ".join(problems))
        return {f.key: str(given.get(f.key, f.value) or "").strip() for f in asked}
