"""PROTOTYPE for rails49/rails49#2168. Throwaway, never merged.

Prints the run in a TLC log one line a step: the action, and what changed.

    python trace.py <tlc.log>

Track, for the base case: block 1 is cells 1-3, transit 4, block 2 is cells
5-7, and so on. Pieces count blocks and transits together: piece 1 is block 1,
piece 2 the first transit, piece 3 block 2. A sensor is named by its cell.
"""

import re
import sys
from pathlib import Path

SHOWN = ("nose", "dir", "limit", "dim", "stray", "kept", "goal", "reached", "len")


def states(text: str) -> list[tuple[str, dict[str, str]]]:
    result: list[tuple[str, dict[str, str]]] = []
    for block in re.split(r"\nState \d+: ", text)[1:]:
        head, _, body = block.partition("\n")
        body = body.split("\n\n")[0]
        fields: dict[str, str] = {}
        for part in re.split(r"\n?/\\ ", body)[1:]:
            name, _, value = part.partition(" = ")
            fields[name] = " ".join(value.split())
        action = re.match(r"<(\w+)", head)
        result.append((action.group(1) if action else head, fields))
    return result


def occupied(read: str) -> str:
    return ",".join(re.findall(r'(\d+) :> "occupied"', read)) or "none"


def main() -> None:
    text = Path(sys.argv[1]).read_text()
    for line in re.findall(r"Error: Invariant .*", text):
        print(line)
    before: dict[str, str] = {}
    for number, (action, fields) in enumerate(states(text), 1):
        if number == 1:
            shown = [f"{k}={fields[k]}" for k in SHOWN]
        else:
            shown = [f"{k}={fields[k]}" for k in SHOWN if fields[k] != before[k]]
        if number == 1 or fields["read"] != before["read"]:
            shown.append(f"occupied={occupied(fields['read'])}")
        print(f"{number:2} {action:8} " + "  ".join(shown))
        before = fields


main()
