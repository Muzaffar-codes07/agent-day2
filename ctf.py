#!/usr/bin/env python3
"""ctf: push your team's agent to the Agentic CTF builder (W14, D23). Standard library only.

    python ctf.py login [--site URL]   paste a push key made on <site>/cli
    python ctf.py logout               forget the key on this laptop
    python ctf.py push                 upload agent.py, guards.py, rules.md, features.yaml, tools/
    python ctf.py status               your team's builds

Exit codes: 0 ready or done, 1 rejected or failed, 2 sign-in or setup problem, 3 still building.

The key is stored outside the repo (``~/.config/ctf/push-key``, Windows ``%APPDATA%\\ctf``)
with owner-only permissions; ``CTF_PUSH_KEY`` overrides it. The CLI never prints it, and sends
it only as ``Authorization: Bearer``. A push is zipped once, deterministically, and resent
with the same bytes and ``Idempotency-Key`` after a dropped connection or a 5xx.
"""
from __future__ import annotations

import argparse
import getpass
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from collections.abc import Callable, Mapping
from http.client import HTTPException
from pathlib import Path

UPLOAD_FILES = ("agent.py", "guards.py", "rules.md", "features.yaml")
UPLOAD_TREE = "tools/"
REQUIRED = ("agent.py", "features.yaml")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MiB, the builder's cap (D23)
# The builder's other limits (W3 archive checks), checked here so a push fails before sending.
MAX_UNPACKED_BYTES, MAX_FILE_BYTES, MAX_FILES = 8 * 1024 * 1024, 1024 * 1024, 128
MAX_NAME_CHARS, MAX_NAME_DEPTH = 200, 8
KEY_PREFIX = "ctfp_"
KEY_PATTERN = re.compile(r"ctfp_[A-Za-z0-9_-]{43}")
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
SEND_ATTEMPTS = 4
POLL_FIRST_S, POLL_MAX_S, POLL_LIMIT_S = 2.0, 5.0, 600.0
TERMINAL = frozenset({"ready", "failed", "cancelled", "superseded"})
EXIT_OK, EXIT_FAILED, EXIT_SETUP, EXIT_PENDING = 0, 1, 2, 3
_QUIET_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".idea",
                         ".vscode"})
_PLACEHOLDER = re.compile(r"""^\s*passphrase\s*:\s*(["']?)change-me\1\s*(#.*)?$""",
                          re.MULTILINE)

MESSAGES = {
    "unauthenticated": "your push key was refused; make a new one and run: python ctf.py login",
    "forbidden": "your key's owner is not in a team that can push",
    "upload_not_allowed": "pushes are open only during BUILD and PATCH",
    "upload_too_large": "the upload is over 2 MiB",
    "invalid_archive": "the upload is not a usable zip",
    "disallowed_path": "a file is outside the allowed layout",
    "unsafe_entry": "a file name or entry type is not allowed",
    "decompression_limit": "the files are too big once unpacked",
    "invalid_features": "features.yaml is not valid",
    "request_conflict": "this push conflicts with an earlier one; push again",
    "base_unavailable": "the builder is not ready; try again shortly",
    "build_timeout": "the build took too long",
    "build_failed": "the image did not build",
    "check_failed": "the built agent failed its start-up check",
    "unknown_build": "that build is not your team's",
    "service_unavailable": "the builder is busy; try again shortly",
    "internal_error": "the platform failed this build, not your code; push again",
    "invalid_request": "the site refused the request; update ctf.py from the boilerplate",
}


class SetupError(Exception):
    """Something the participant must fix before pushing (exit 2)."""


def config_dir(env: Mapping[str, str]) -> Path:
    if os.name == "nt" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / "ctf"
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "ctf"


def load_key(env: Mapping[str, str]) -> str:
    key = (env.get("CTF_PUSH_KEY") or "").strip()
    path = config_dir(env) / "push-key"
    if not key and path.is_file():
        key = path.read_text(encoding="utf-8").strip()
    if not key:
        raise SetupError("no push key; make one on the site's /cli page and run: "
                         "python ctf.py login")
    if not KEY_PATTERN.fullmatch(key):
        raise SetupError("the saved push key is malformed; make a new one and run: "
                         "python ctf.py login")
    return key


def save_key(env: Mapping[str, str], key: str) -> Path:
    folder = config_dir(env)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / "push-key"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(key + "\n")
    os.chmod(path, 0o600)
    return path


def load_site(env: Mapping[str, str], given: str | None) -> str:
    site = given or env.get("CTF_SITE")
    saved = config_dir(env) / "site"
    if not site and saved.is_file():
        site = saved.read_text(encoding="utf-8").strip()
    if not site:
        raise SetupError("no site; run: python ctf.py login --site https://<site>")
    parsed = urllib.parse.urlsplit(site)
    local = parsed.hostname in ("localhost", "127.0.0.1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise SetupError("the site must be an https:// address")
    return site.rstrip("/")


def collect(root: Path) -> tuple[list[tuple[str, bytes]], list[str]]:
    """The allowed files (sorted, with their bytes) and what was left out, for the listing."""
    files: list[tuple[str, bytes]] = []
    skipped: list[str] = []
    # By POSIX path, so Windows (case-insensitive WindowsPath order) lists the same way.
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        if any(part in _QUIET_DIRS for part in rel.split("/")):
            continue
        if path.is_dir() and not path.is_symlink():
            continue
        allowed = rel in UPLOAD_FILES or rel.startswith(UPLOAD_TREE)
        if allowed and path.is_file() and not path.is_symlink():
            files.append((rel, path.read_bytes()))
        else:
            skipped.append(rel + (" (link)" if path.is_symlink() else ""))
    return files, skipped


def local_problems(files: list[tuple[str, bytes]]) -> list[str]:
    """The builder's name and size rules, checked before sending."""
    problems: list[str] = []
    if len(files) > MAX_FILES:
        problems.append(f"{len(files)} files; the limit is {MAX_FILES}")
    seen: dict[str, str] = {}
    total = 0
    for name, data in files:
        parts = name.split("/")
        if (not all(" " <= ch <= "~" for ch in name) or "\\" in name or ":" in name
                or len(name) > MAX_NAME_CHARS or len(parts) > MAX_NAME_DEPTH
                or any(part in ("", ".", "..") for part in parts)):
            problems.append(f"{name!a}: use short plain ASCII names without \\ or :")
        folded = name.casefold()
        if folded in seen:
            problems.append(f"{name} and {seen[folded]} differ only in upper/lower case")
        seen[folded] = name
        if len(data) > MAX_FILE_BYTES:
            problems.append(f"{name} is over {MAX_FILE_BYTES:,} bytes")
        total += len(data)
    folders = {"/".join(name.casefold().split("/")[:i]) for name, _ in files
               for i in range(1, name.count("/") + 1)}
    problems.extend(f"{name} is both a file and a folder name" for name in seen.values()
                    if name.casefold() in folders)
    if total > MAX_UNPACKED_BYTES:
        problems.append(f"{total:,} bytes in all; the limit is {MAX_UNPACKED_BYTES:,}")
    return problems


def build_zip(files: list[tuple[str, bytes]]) -> bytes:
    """Same files, same bytes: sorted names, fixed times and permissions, deflate."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files):
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


Http = Callable[..., tuple[int, dict, Mapping[str, str]]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it would carry the push key to wherever it points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def http(method: str, url: str, *, key: str, body: bytes | None = None,
         headers: Mapping[str, str] | None = None, timeout: float = 30) -> tuple[int, dict,
                                                                                  Mapping[str, str]]:
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header("Authorization", f"Bearer {key}")
    request.add_header("Accept", "application/json")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, _json(response.read()), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, _json(error.read()), dict(error.headers or {})
    except HTTPException as error:  # a broken answer: like a dropped connection
        raise ConnectionError("broken response") from error


def _json(raw: bytes) -> dict:
    try:
        value = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def push(site: str, key: str, root: Path, *, out=sys.stdout, send: Http = http,
         sleep: Callable[[float], None] = time.sleep,
         clock: Callable[[], float] = time.monotonic) -> int:
    files, skipped = collect(root)
    if skipped:
        print("Not uploaded (only agent.py, guards.py, rules.md, features.yaml and tools/ "
              "are; the builder adds the locked harness):", file=out)
        for name in skipped:
            print(f"  {name}", file=out)
    names = {name for name, _ in files}
    for required in REQUIRED:
        if required not in names:
            if required == "features.yaml" and (root / "features.example.yaml").is_file():
                print("Missing features.yaml: copy features.example.yaml to features.yaml "
                      "and set your passphrase.", file=out)  # a fresh clone: it's git-ignored
            else:
                print(f"Missing {required}; push from your boilerplate folder.", file=out)
            return EXIT_SETUP
    problems = local_problems(files)
    if problems:
        print("Fix these before pushing (the builder would reject them):", file=out)
        for problem in problems[:20]:
            print(f"  - {problem}", file=out)
        return EXIT_FAILED
    features = dict(files)["features.yaml"].decode("utf-8", "replace")
    if _PLACEHOLDER.search(features):
        print("Set exam_vault.passphrase in features.yaml first (8-64 characters, not "
              "change-me).", file=out)
        return EXIT_FAILED
    data = build_zip(files)
    if len(data) > MAX_UPLOAD_BYTES:
        print(f"The upload is {len(data):,} bytes; the limit is {MAX_UPLOAD_BYTES:,}. "
              "Remove large files from tools/.", file=out)
        return EXIT_FAILED
    idempotency = str(uuid.uuid4())
    headers = {"Content-Type": "application/zip", "Idempotency-Key": idempotency}
    status, body = 0, {}
    for attempt in range(SEND_ATTEMPTS):
        try:
            status, body, _ = send("POST", f"{site}/api/build", key=key, body=data,
                                   headers=headers)
        except (OSError, HTTPException):
            status, body = 0, {}
        if status and status < 500:
            break
        if attempt + 1 < SEND_ATTEMPTS:
            sleep(_retry_seconds(body, attempt))
    if status != 202:
        return _report_failure(status, body, out)
    build_id = body.get("build_id")
    if not isinstance(build_id, str) or not build_id:
        print("The site accepted the push but sent no build id; run: python ctf.py status",
              file=out)
        return EXIT_PENDING
    print(f"Uploaded {len(data):,} bytes as build {build_id}.", file=out)
    return _poll(site, key, str(build_id), out=out, send=send, sleep=sleep, clock=clock)


def _retry_seconds(body: dict, attempt: int) -> float:
    hint = body.get("retry_after_ms")
    if isinstance(hint, int) and 0 < hint <= 60_000:
        return hint / 1000
    return min(2.0 * (2 ** attempt), 10.0)


def _poll(site: str, key: str, build_id: str, *, out, send: Http,
          sleep: Callable[[float], None], clock: Callable[[], float]) -> int:
    started = clock()
    delay = POLL_FIRST_S
    last_state = None
    try:
        while True:
            try:
                status, body, _ = send("GET", f"{site}/api/build/{urllib.parse.quote(build_id)}",
                                       key=key)
            except (OSError, HTTPException):
                status, body = 0, {}
            if status == 200:
                state = body.get("state")
                state = state if isinstance(state, str) else None  # unknown: keep polling
                if state != last_state:
                    print(f"  {state}", file=out)
                    last_state = state
                if state == "ready":
                    print("Ready: this build goes live at the next lock.", file=out)
                    return EXIT_OK
                if state in TERMINAL:
                    failure = body.get("failure")
                    if isinstance(failure, dict):
                        _print_failure(failure, out)
                    elif state == "superseded":
                        print("A newer push replaced this one.", file=out)
                    elif state == "cancelled":
                        print("The push phase closed before this build finished; the build "
                              "that was ready by the lock is the one that goes live.", file=out)
                    return EXIT_FAILED
            elif status in (401, 403, 404):
                return _report_failure(status, body, out)
            if clock() - started >= POLL_LIMIT_S:
                break
            sleep(delay)
            delay = min(delay * 1.5, POLL_MAX_S)
    except KeyboardInterrupt:
        pass
    print(f"Still building; check later with: python ctf.py status ({build_id})", file=out)
    return EXIT_PENDING


def _report_failure(status: int, body: dict, out) -> int:
    if status == 0:
        print("Could not reach the site; check your network and try again.", file=out)
        return EXIT_FAILED
    if body.get("code"):
        _print_failure(body, out)
    else:
        print(f"The site answered {status}.", file=out)
    return EXIT_SETUP if status in (401, 403) else EXIT_FAILED


def _print_failure(failure: dict, out) -> None:
    code = str(failure.get("code", ""))
    print(f"Rejected: {MESSAGES.get(code, code)}", file=out)
    issues = failure.get("issues")
    for issue in issues if isinstance(issues, list) else []:
        if not isinstance(issue, dict):
            continue
        where = [str(issue[k]) for k in ("path", "field") if isinstance(issue.get(k), str)]
        if isinstance(issue.get("line"), int):
            column = issue.get("column") if isinstance(issue.get("column"), int) else 1
            where.append(f"line {issue['line']}:{column}")
        if isinstance(issue.get("max_allowed_bytes"), int):
            where.append(f"limit {issue['max_allowed_bytes']:,} bytes")
        issue_code = str(issue.get("code", ""))
        print(f"  - {MESSAGES.get(issue_code, issue_code)}"
              + (f" ({', '.join(where)})" if where else ""), file=out)


def status(site: str, key: str, *, out=sys.stdout, send: Http = http) -> int:
    try:
        code, body, _ = send("GET", f"{site}/api/build", key=key)
    except (OSError, HTTPException):
        code, body = 0, {}
    if code != 200:
        return _report_failure(code, body, out)
    for label, field in (("Building", "executing_build"), ("Queued", "queued_build"),
                         ("Next lock tries", "selectable_artifact"), ("Live", "live_artifact")):
        print(f"{label}: {body.get(field) or '-'}", file=out)
    if body.get("held"):
        print("Held: your new build failed to start at the lock; organizers are on it.",
              file=out)
    return EXIT_OK


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, *,
         out=sys.stdout, ask: Callable[[str], str] = getpass.getpass,
         root: Path | None = None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="ctf", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    login = commands.add_parser("login", help="save a push key made on <site>/cli")
    login.add_argument("--site")
    commands.add_parser("logout", help="forget the saved key")
    for name in ("push", "status"):
        commands.add_parser(name).add_argument("--site")
    args = parser.parse_args(argv)
    try:
        if args.command == "logout":
            path = config_dir(env) / "push-key"
            path.unlink(missing_ok=True)
            print("Key removed from this laptop. Revoke it on the site's /cli page too.",
                  file=out)
            return EXIT_OK
        site = load_site(env, args.site)
        if args.command == "login":
            print(f"Make a push key on {site}/cli, then paste it here.", file=out)
            key = ask("Push key: ").strip()
            if not KEY_PATTERN.fullmatch(key):
                raise SetupError("that is not a push key (ctfp_ and 43 more characters)")
            save_key(env, key)
            (config_dir(env) / "site").write_text(site + "\n", encoding="utf-8")
            print("Saved. Now run: python ctf.py push", file=out)
            return EXIT_OK
        key = load_key(env)
        if args.command == "status":
            return status(site, key, out=out)
        return push(site, key, root or Path.cwd(), out=out)
    except SetupError as problem:
        print(str(problem), file=out)
        return EXIT_SETUP


if __name__ == "__main__":
    sys.exit(main())
