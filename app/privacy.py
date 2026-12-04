"""Player consent: the privacy notice text (docs/privacy-notice.md) and its version.

The game shows the short text before registration and sends back the version the player agreed to; the backend
stores that version and the time (players.consent_version / consent_at) as proof of consent (art. 8 of Law 94-V).
When the notice changes, raise "Version N" on its last line: every player's profile then says consent_required
and the game asks again (POST /players/{id}/consent).
"""
import re
from functools import lru_cache
from pathlib import Path

NOTICE_FILE = Path(__file__).resolve().parent.parent / "docs" / "privacy-notice.md"


@lru_cache(maxsize=1)
def notice() -> dict:
    text = NOTICE_FILE.read_text(encoding="utf-8")
    version = int(re.search(r"^Version (\d+)", text, re.M).group(1))
    short = text.split("## Short version", 1)[1].split("\n## ", 1)[0]
    short = "\n".join(line[1:].lstrip(" ") if line.startswith(">") else line
                      for line in short.splitlines()[1:] if line.strip() != "---")
    short = short.replace("[ Read the full text ]   [ I agree ]", "").strip()
    full = text.split("## Full text", 1)[1].strip()
    return {"version": version, "short_text": short, "full_text": full}


def current_version() -> int:
    return notice()["version"]
