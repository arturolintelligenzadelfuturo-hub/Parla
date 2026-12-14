"""Manual "check for updates": asks GitHub for the latest release, only when the user clicks.

No automatic checks, no data sent besides the HTTPS request itself, and nothing is
downloaded or installed: the release page is only opened in the browser.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from . import __version__

# Repository whose GitHub Releases the *Updates* button checks.
GITHUB_REPO = "arturolintelligenzadelfuturo-hub/Parla"
API = "https://api.github.com/repos/{repo}/releases/latest"


class UpdateError(RuntimeError):
    pass


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text.split("-")[0])
    if not nums:
        raise UpdateError(f"not a version: {text!r}")
    return tuple(int(n) for n in nums[:3])


def latest(repo: str = "", timeout: float = 8) -> tuple[str, str]:
    """Return (version, release page URL) of the latest GitHub release."""
    repo = repo or GITHUB_REPO
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        raise UpdateError("no repository configured")
    req = urllib.request.Request(API.format(repo=repo), headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"Parla/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read(200_000).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise UpdateError(str(exc)) from exc
    if not isinstance(data, dict):
        raise UpdateError("unexpected answer from GitHub")
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or "")
    # GitHub owner/repo names are case-insensitive, and the API answers with the
    # repository's current spelling (e.g. after a rename from "parla" to "Parla").
    if not url.lower().startswith(f"https://github.com/{repo}/".lower()):
        url = f"https://github.com/{repo}/releases/latest"
    return tag.lstrip("vV"), url


def check(repo: str = "") -> tuple[bool, str, str]:
    """(newer available?, latest version, page URL)."""
    version, url = latest(repo)
    return parse_version(version) > parse_version(__version__), version, url
