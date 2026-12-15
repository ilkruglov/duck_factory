"""SessionStart reminders for resumed reviews and inconsistent close records."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# -I excludes the script directory. Load only the sibling shipped in this plugin.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from context_hooks import MAX_FILES, STATUS, dirs, emit, review_age, review_files

ACTIVE = "Review in progress"

# Match only the fixed header. The narrative may quote old states or contain arbitrary text.
CLOSED = re.compile(
    r"Review state: 1\nRound: [1-9][0-9]*\nPending decisions: 0\nOpen fixes: 0\n"
    r"Pending checks: 0\nSimplification: (?:done|skipped)"
)


def reason(path: Path, resume: bool) -> str:
    with path.open("rb") as file:
        head = file.read(2048).decode("utf-8-sig", errors="replace").splitlines()
    for i, line in enumerate(head[:5]):
        if not re.match(r"[*_]*Status:", line.strip(), re.IGNORECASE):
            continue
        match = STATUS.fullmatch(line.strip())
        if not match:
            break
        status = match["value"].lower()
        if status == "active" and resume:
            return ACTIVE
        # Older state files carry only Status. The shared hook already handles active reviews on compact.
        fields = []
        for field in head[i + 1 :]:
            if field.strip():
                fields.append(field)
            elif fields:
                break  # The first blank line after the header starts the narrative.
        if status == "done" and fields and fields[0] == "Review state: 1" and not CLOSED.fullmatch("\n".join(fields)):
            return "Review marked done with outstanding work or an incomplete header"
        break
    return ""


def reminders(cwd: Path, resume: bool) -> str:
    found = []
    for path in review_files(dirs(cwd, ".tmp/review")):
        try:
            # Only generated run names enter the relative-path reminder.
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", path.parent.name):
                continue
            if note := reason(path, resume):
                relative = path.relative_to(cwd, walk_up=True).as_posix()
                if len(relative) > 1024:
                    relative = "the state file under an ancestor's .tmp/review"
                changed = path.stat().st_mtime_ns
                # A recent malformed closure must not displace an active review on resume.
                found.append((note == ACTIVE, changed, relative, note))
        except (OSError, ValueError):
            continue
    return "\n".join(
        f"{note}{review_age(changed)}. If continuing that review, reconcile {relative} "
        "with the user's latest decision before acting."
        for _, changed, relative, note in sorted(found, reverse=True)[:MAX_FILES]
    )


def main() -> None:
    try:
        event = json.load(sys.stdin.buffer)
        if not isinstance(event, dict) or event.get("hook_event_name") != "SessionStart":
            return
        if event.get("source") not in ("resume", "compact"):
            return
        cwd = Path(event["cwd"])
        if cwd.is_absolute():
            emit(reminders(cwd, event["source"] == "resume"))
    except (KeyError, OSError, TypeError, ValueError):
        return


if __name__ == "__main__":
    main()
