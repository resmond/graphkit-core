"""Answer a question made of several steps, from a recording or live from a configured source.
Which answer is read follows the question's parts: ``members`` (what something is made of: does it
hang together) or ``subject`` (what a change reaches).

    python -m graphkit_core.working QUESTION.toml --recorded RUN.json
    python -m graphkit_core.working QUESTION.toml type=Part::Cut [--source codegraph] [--json]
    ... --why ID      explain one node or edge of the answer instead

The source is one of the user's ``sources.toml`` (``graphkit_core.source_config``), opened
read-only. Number inputs are read as numbers when the question's default is one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from graphkit_core.working import answer, compile_live, compile_record, load, why_text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("question", type=Path, help="the question's TOML file")
    ap.add_argument("values", nargs="*", metavar="name=value", help="its inputs")
    ap.add_argument("--recorded", type=Path, metavar="FILE", help="a recorded run instead")
    ap.add_argument("--source", default="codegraph", help="a source of sources.toml")
    ap.add_argument("--json", action="store_true", help="the answer as JSON")
    ap.add_argument("--why", metavar="ID", help="why this node or edge is in the answer")
    a = ap.parse_args(argv)
    q = load(a.question)
    if a.recorded:
        wg = compile_record(q, json.loads(a.recorded.read_text()))
    else:
        from graphkit_core.source_config import registry

        values: dict = {}
        for pair in a.values:
            k, eq, v = pair.partition("=")
            if not eq:
                sys.exit(f"not name=value: {pair}")
            number = isinstance(q.inputs.get(k, {}).get("default"), int)
            values[k] = int(v) if number else v
        source = registry(lenient=True)[a.source].factory()
        try:
            revision = source.revision(q.project) or ""
            wg = compile_live(q, values, source.read, revision)
        finally:
            source.close()
    if wg.question.in_part("members"):  # a question about what something is made of
        from graphkit_core.working.folders import folders_answer

        result = folders_answer(wg)
    else:
        result = answer(wg)
    if a.why:
        print(why_text(wg, a.why))
    elif a.json:
        print(json.dumps(result.to_dict(), indent=1, ensure_ascii=False))
    else:
        print(result.text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
