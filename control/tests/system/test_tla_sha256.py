"""`tla/SHA256` records the TLA+ specification and the cases TLC last ran in
full (#2200). The gate runs no TLC: it fails when either file changes and the
record does not, so a change to them carries a new run of `tla/check.sh`.
"""

import hashlib
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

TLA = ROOT / "tla"

RECORDED = ("KeptTrack.tla", "check.sh")


def matches_record(directory: Path) -> bool:
    """Whether `SHA256` in `directory` holds the sha256 of each recorded file,
    in the form `shasum -a 256` prints."""
    lines = [
        f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}"
        for name in RECORDED
    ]
    return (directory / "SHA256").read_text().splitlines() == lines


def test_tla_matches_its_sha256() -> None:
    assert matches_record(TLA)


def test_a_changed_byte_in_the_specification_breaks_the_match(
    tmp_path: Path,
) -> None:
    copy = tmp_path / "tla"
    shutil.copytree(TLA, copy)
    spec = copy / "KeptTrack.tla"
    data = bytearray(spec.read_bytes())
    data[0] ^= 1
    spec.write_bytes(bytes(data))
    assert not matches_record(copy)
