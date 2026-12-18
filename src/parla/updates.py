"""Updates from the GitHub releases: a monthly check, download with SHA-256 check, install.

Once a month (can be turned off: ⋯ menu, or [updates] auto = false) Parlà asks GitHub for the
latest release. If it is newer, the package for this Linux is downloaded and checked against the
SHA-256 the release publishes. On Debian/Ubuntu it is then installed silently by a root helper
(update_helper.py, allowed by a polkit rule); on Fedora/Arch after the user says yes (password via
pkexec). No data is sent besides the HTTPS requests themselves.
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
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))     # "1.0" == "1.0.0"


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


# --------------------------------------------------------------------------- automatic ---
# Giorgio (17/12/2026): Parlà checks by itself whether the repository has a new release; if so
# it downloads the package for this Linux, checks its SHA-256 and installs it. 18/12/2026: once a
# month instead of once a day, and silent on Debian (see update_helper.py).
#
# Safety:
#   - only HTTPS, only from https://github.com/<repo>/releases/download/... (GitHub then
#     redirects to its own download servers, still HTTPS);
#   - the SHA-256 must be published by the release (GitHub's asset digest and/or SHA256SUMS);
#     when both exist they must agree; no checksum = no download;
#   - Fedora/Arch: nothing is installed without the user's yes; Debian: only the newest official
#     parla-reload release, fetched and checked by the root helper itself;
#   - nothing is sent besides the HTTPS requests.

import hashlib
import os
import time
from pathlib import Path

CHECK_EVERY_S = 30 * 24 * 3600              # once a month (Giorgio, 18/12/2026)
MAX_PACKAGE_BYTES = 60 * 1024 * 1024        # a Parlà package is under 1 MB: anything huge is wrong
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def _get_json(url: str, timeout: float = 8) -> dict:
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"Parla/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read(400_000).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise UpdateError(str(exc)) from exc


def _repo(repo: str) -> str:
    repo = repo or GITHUB_REPO
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        raise UpdateError("no repository configured")
    return repo


def release(repo: str = "", timeout: float = 8) -> dict:
    """The latest release: {"version", "url", "assets": [{"name", "url", "digest", "size"}]}."""
    repo = _repo(repo)
    data = _get_json(API.format(repo=repo), timeout)
    version = str(data.get("tag_name") or "").lstrip("vV")
    url = str(data.get("html_url") or "")
    if not url.lower().startswith(f"https://github.com/{repo}/".lower()):
        url = f"https://github.com/{repo}/releases/latest"
    assets = []
    for a in data.get("assets") or []:
        assets.append({"name": str(a.get("name") or ""), "url": str(a.get("browser_download_url") or ""),
                       "digest": str(a.get("digest") or ""), "size": _int(a.get("size"))})
    return {"version": version, "url": url, "assets": assets, "repo": repo}


def _int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def package_name(version: str, fam: str) -> str | None:
    """File name of the package built by the release workflow for this Linux family."""
    from . import distro
    return {distro.DEBIAN: f"parla-reload_{version}_all.deb",     # was parla_X_all.deb until 0.15
            distro.FEDORA: f"parla-{version}-1.noarch.rpm",
            distro.ARCH: f"parla-{version}-1-any.pkg.tar.zst"}.get(fam)


def _download_ok(url: str, repo: str) -> bool:
    return url.lower().startswith(f"https://github.com/{repo}/releases/download/".lower())


def _fetch(url: str, limit: int, timeout: float = 30, on_chunk=None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"Parla/{__version__}",
                                               "Accept": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if not str(resp.geturl()).startswith("https://"):
                raise UpdateError("download left HTTPS")
            out = bytearray()
            while True:
                block = resp.read(65536)
                if not block:
                    break
                out.extend(block)
                if len(out) > limit:
                    raise UpdateError("download too large")
                if on_chunk:
                    on_chunk(len(out))
            return bytes(out)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError(str(exc)) from exc


def expected_sha256(rel: dict, name: str, fetch=_fetch) -> str:
    """The SHA-256 the release publishes for ``name``; both sources must agree when both exist."""
    asset = next((a for a in rel["assets"] if a["name"] == name), None)
    if asset is None:
        raise UpdateError(f"{name} not in the release")
    found = set()
    digest = asset.get("digest") or ""
    if digest.lower().startswith("sha256:") and _SHA_RE.match(digest[7:].lower()):
        found.add(digest[7:].lower())
    sums = next((a for a in rel["assets"] if a["name"] == "SHA256SUMS"), None)
    if sums is not None and _download_ok(sums["url"], rel["repo"]):
        for line in fetch(sums["url"], 100_000).decode("utf-8", "replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("*") == name and _SHA_RE.match(parts[0].lower()):
                found.add(parts[0].lower())
    if not found:
        raise UpdateError("the release publishes no SHA-256 for the package")
    if len(found) > 1:
        raise UpdateError("the release's checksums disagree: not downloaded")
    return found.pop()


def _private(path: Path) -> None:
    """A folder that already existed keeps loose permissions with mkdir(mode=...): tighten it."""
    try:
        if path.is_symlink():
            raise UpdateError(f"{path} is a symbolic link: not used")
        os.chmod(path, 0o700)
    except OSError:
        pass


def updates_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    path = Path(base) / "parla" / "updates"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    _private(path)
    return path


def download(rel: dict, fam: str, dest: Path | None = None, fetch=_fetch, on_progress=None) -> Path:
    """Download this Linux's package of the release, check its SHA-256, return its path."""
    name = package_name(rel["version"], fam)
    if not name:
        raise UpdateError("no package for this Linux: download it from the release page")
    asset = next((a for a in rel["assets"] if a["name"] == name), None)
    if asset is None or not _download_ok(asset["url"], rel["repo"]):
        raise UpdateError(f"{name} not in the release")
    want = expected_sha256(rel, name, fetch)
    dest = dest or updates_dir()
    final = dest / name
    if final.exists() and hashlib.sha256(final.read_bytes()).hexdigest() == want:
        return final                                   # already downloaded and checked
    size = asset.get("size") or 0
    data = fetch(asset["url"], MAX_PACKAGE_BYTES,
                 on_chunk=(lambda n: on_progress(min(99, n * 100 // size))) if on_progress and size else None)
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise UpdateError(f"SHA-256 does not match ({got[:12]}… ≠ {want[:12]}…): package thrown away")
    tmp = final.with_suffix(final.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(final)
    for old in dest.iterdir():                         # keep only the newest package
        if old != final and old.name.startswith("parla"):
            try:
                old.unlink()
            except OSError:
                pass
    return final


# Runs as root after the password: copies the package into a folder only root can write,
# checks the SHA-256 there (so nobody can swap the file between the check and the install),
# then installs that copy. Arguments: $1 package, $2 expected SHA-256, $3.. installer command.
_ROOT_INSTALL = (
    'set -u; pkg="$1"; sha="$2"; shift 2; '
    'dir=$(mktemp -d) || exit 1; trap \'rm -rf "$dir"\' EXIT; '
    'name=$(basename -- "$pkg"); cp -- "$pkg" "$dir/$name" || exit 1; '
    'printf "%s  %s\\n" "$sha" "$dir/$name" | sha256sum -c --status - || { echo "SHA-256 mismatch" >&2; exit 3; }; '
    '"$@" "$dir/$name"'
)


def installer(fam: str) -> list[str]:
    from . import distro
    cmd = {distro.DEBIAN: ["apt-get", "install", "-y"],
           distro.FEDORA: ["dnf", "install", "-y"],
           distro.ARCH: ["pacman", "-U", "--noconfirm"]}.get(fam)
    if cmd is None:
        raise UpdateError("no installer for this Linux")
    return cmd


def install_command(path: Path, fam: str, sha256: str) -> list[str]:
    """Command that installs the downloaded package; pkexec asks the password in a window,
    and the package is checked again as root just before it is installed."""
    if not _SHA_RE.match(sha256 or ""):
        raise UpdateError("no SHA-256 to check the package against")
    p = str(Path(path).resolve())
    return ["pkexec", "/bin/sh", "-c", _ROOT_INSTALL, "parla-update", p, sha256] + installer(fam)


# -- when to check: a small state file, no account, no id --
def _state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    path = Path(base) / "parla"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    _private(path)
    return path / "updates.json"


def load_state() -> dict:
    try:
        data = json.loads(_state_path().read_text("utf-8"))
    except (OSError, ValueError, UpdateError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(**values) -> None:
    state = load_state()
    state.update(values)
    try:
        _state_path().write_text(json.dumps(state), "utf-8")
    except (OSError, UpdateError):
        pass


def auto_enabled(cfg: dict) -> bool:
    raw = (cfg.get("updates") or {}).get("auto", True)
    return raw is True or str(raw).strip().lower() in ("true", "1", "yes", "si", "sì", "on")


def due(state: dict, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    try:
        last = float(state.get("last_check") or 0)
    except (TypeError, ValueError):
        last = 0.0
    return now - last >= CHECK_EVERY_S


def is_newer(version: str) -> bool:
    try:
        return parse_version(version) > parse_version(__version__)
    except UpdateError:
        return False
