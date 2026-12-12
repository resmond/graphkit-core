"""Markdown as text to be said aloud.

A callout is written to be read: it has bold words, code names and lists. ``speakable`` keeps the
words and drops the marks, and takes code names apart (``App::DocumentObject`` becomes "App
Document Object"), since a voice spells them out or runs them together otherwise.
"""

from __future__ import annotations

import re

_FENCE = re.compile(r"^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)", re.M | re.S)
_CODE = re.compile(r"(`+)(.+?)\1", re.S)
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_URL = re.compile(r"<?\bhttps?://[^\s>)]+[^\s>).,;:!?]>?")
_RULE = re.compile(r"^\s*(?:[-*_]\s*){3,}$|^\s*\|?[\s:|-]*-{2,}[\s:|-]*\|?\s*$")
_LEAD = re.compile(r"^\s*(?:>\s*)*(?:#{1,6}\s+|[-*+]\s+(?:\[[ xX]\]\s+)?)?")
_STRONG = re.compile(r"(\*\*|~~|(?<!\w)__)(?=\S)(.+?)(?<=\S)(?:\1)(?!\w)", re.S)
_EMPHASIS = re.compile(r"(?<![\w*])([*_])(?=[^\s*_])(.+?)(?<=[^\s*_])\1(?![\w*])", re.S)
_NAME = re.compile(r"(?<![\w:])~?[A-Za-z_]\w*(?:(?:::~?|->)\w+)+(?:\(\))?|\b[A-Za-z]+(?:_\w+)+\b")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+.!|>~-])")
_TAG = re.compile(
    r"</?(?:a|b|br|code|div|em|h[1-6]|hr|i|img|kbd|li|ol|p|pre|small|span|strong|sub|sup|u|ul)"
    r"(?:\s[^<>]*)?/?>",
    re.I,
)  # shown as written, but nobody wants to hear it
_HUMPS = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_HELD = ""  # around the number of a piece kept as it is while the marks are taken off


def clean(text: str) -> str:
    """One line, without control characters (a voice is given it as an argument)."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def say_code(code: str) -> str:
    """A code name, or a bit of code, as words."""
    code = re.sub(r"\(\s*\)", "", code)
    code = re.sub(r"(?<=\w)\+(?=\w)", " plus ", code)  # Ctrl+Alt
    code = re.sub(r"->|::|[_/\\~`\"'{}()\[\]<>|;]|(?<=\w)\.(?=\w)|(?<!\w)-+(?=\w)", " ", code)
    return clean(_HUMPS.sub(" ", code))


def speakable(markdown: str) -> str:
    """What to say for ``markdown``: one line of plain words, each of its lines ended by a
    pause. Empty when there is nothing to say."""
    kept: list[str] = []

    def hold(words: str) -> str:
        kept.append(words)
        return f"{_HELD}{len(kept) - 1}{_HELD}"

    text = markdown.replace("\r\n", "\n").replace(_HELD, "")
    text = _FENCE.sub("The code is on the screen.", text)
    text = _CODE.sub(lambda m: hold(say_code(m.group(2))), text)
    text = _ESCAPED.sub(lambda m: hold(m.group(1)), text)
    text = _LINK.sub(r"\1", _IMAGE.sub(r"\1", text))
    text = _TAG.sub("", _URL.sub("a link", text))
    out = []
    for line in text.split("\n"):
        if not line.strip() or _RULE.match(line):
            if out and out[-1][-1] not in ".!?:;,":
                out[-1] += "."
            continue
        new = _LEAD.match(line).group().strip() != "" or bool(re.match(r"\s*\d+[.)]\s", line))
        line = _LEAD.sub("", line, count=1).strip()
        if line.startswith("|"):  # a table's row
            line, new = ", ".join(c.strip() for c in line.strip("|").split("|") if c.strip()), True
        if not line:
            continue
        if out and new and out[-1][-1] not in ".!?:;,":
            out[-1] += "."  # a heading or a list's item is a sentence of its own
        out.append(line + ("." if new and line[-1] not in ".!?:;," else ""))
    text = "\n".join(out)
    for _ in range(2):  # bold inside italics, and the other way round
        text = _EMPHASIS.sub(r"\2", _STRONG.sub(r"\2", text))
    text = re.sub(r"(?<!\w)#(\d+)\b", r"number \1", text)  # a mark: #1
    text = re.sub(r"\s+(?:->|→|=>|⇒|>)\s+", ", ", text)  # View > Console
    text = _NAME.sub(lambda m: say_code(m.group()), text)
    text = re.sub(f"{_HELD}(\\d+){_HELD}", lambda m: kept[int(m.group(1))], text)
    return clean(text)
