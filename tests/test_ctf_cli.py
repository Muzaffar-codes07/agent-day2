"""The ctf CLI (W14, D23): collecting, zipping, pushing, polling and the key, all offline."""
import io
import json
import os
import stat
import threading
import zipfile
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import ctf

KEY = "ctfp_" + "k" * 43
SITE = "https://ctf.example.test"
FEATURES = b"""version: 1
cards:
  timetable_lookup: true
  leave_request_tool: false
  notice_board_reader: false
  student_memory: false
  email_draft_tool: false
exam_vault:
  passphrase: "orbit-lantern-42"
"""


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "team"
    for name, data in {
        "agent.py": b"def respond(m):\n    return m\n", "guards.py": b"", "rules.md": b"# r\n",
        "features.yaml": FEATURES, "tools/lookup.py": b"X = 1\n", "tools/.gitkeep": b"",
        "harness/server.py": b"locked", "README.md": b"readme", "ctf.py": b"cli",
        ".git/config": b"git", "tools/__pycache__/lookup.cpython-312.pyc": b"pyc",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


class Server:
    """A scripted site: each route returns queued (status, body) answers."""

    def __init__(self, posts=None, gets=None):
        self.posts = list(posts or [(202, {"build_id": "build-7"})])
        self.gets = list(gets or [(200, {"state": "queued"}), (200, {"state": "building"}),
                                  (200, {"state": "ready"})])
        self.calls = []

    def __call__(self, method, url, *, key, body=None, headers=None):
        self.calls.append((method, url, key, body, dict(headers or {})))
        queue = self.posts if method == "POST" else self.gets
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        status, payload = answer
        return status, payload, {}


def run_push(repo, server, **kwargs):
    out = io.StringIO()
    sleeps = []
    ticks = iter(range(0, 10_000, 1))
    code = ctf.push(SITE, KEY, repo, out=out, send=server, sleep=sleeps.append,
                    clock=kwargs.pop("clock", lambda: next(ticks)))
    return code, out.getvalue(), sleeps


def test_collect_takes_only_the_layout_and_lists_the_rest(repo):
    files, skipped = ctf.collect(repo)
    assert [name for name, _ in files] == [
        "agent.py", "features.yaml", "guards.py", "rules.md", "tools/.gitkeep",
        "tools/lookup.py"]
    assert skipped == ["README.md", "ctf.py", "harness/server.py"]


def test_the_zip_is_deterministic_with_fixed_times_and_permissions(repo):
    files, _ = ctf.collect(repo)
    first, second = ctf.build_zip(files), ctf.build_zip(list(reversed(files)))
    assert first == second
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        for info in archive.infolist():
            assert info.date_time == ctf.ZIP_TIME
            assert stat.S_IMODE(info.external_attr >> 16) == 0o644
            assert info.compress_type == zipfile.ZIP_DEFLATED


def test_a_push_uploads_once_then_polls_to_ready(repo):
    server = Server()
    code, out, sleeps = run_push(repo, server)
    assert code == ctf.EXIT_OK
    method, url, key, body, headers = server.calls[0]
    assert (method, url, key) == ("POST", f"{SITE}/api/build", KEY)
    assert headers["Content-Type"] == "application/zip" and headers["Idempotency-Key"]
    assert body == ctf.build_zip(ctf.collect(repo)[0])
    assert [c[1] for c in server.calls[1:]] == [f"{SITE}/api/build/build-7"] * 3
    assert "  queued\n  building\n  ready\n" in out and KEY not in out
    assert sleeps == [2.0, 3.0]


def test_a_retry_resends_the_same_bytes_and_key(repo):
    server = Server(posts=[OSError("reset"), (503, {"retry_after_ms": 1500}),
                           (202, {"build_id": "b"})])
    code, _, sleeps = run_push(repo, server)
    assert code == ctf.EXIT_OK
    posts = [c for c in server.calls if c[0] == "POST"]
    assert len(posts) == 3
    assert len({c[3] for c in posts}) == 1
    assert len({c[4]["Idempotency-Key"] for c in posts}) == 1
    assert sleeps[:2] == [2.0, 1.5]


@pytest.mark.parametrize(("status", "body", "code", "text"), [
    (401, {"code": "unauthenticated"}, ctf.EXIT_SETUP, "push key was refused"),
    (403, {"code": "forbidden"}, ctf.EXIT_SETUP, "not in a team"),
    (409, {"code": "upload_not_allowed"}, ctf.EXIT_FAILED, "BUILD and PATCH"),
    (422, {"code": "invalid_features", "issues": [
        {"code": "invalid_features", "path": "features.yaml", "field": "exam_vault.passphrase",
         "line": 9, "column": 15}]}, ctf.EXIT_FAILED,
     "features.yaml, exam_vault.passphrase, line 9:15"),
    (500, {}, ctf.EXIT_FAILED, "answered 500"),
])
def test_rejections_explain_without_values(repo, status, body, code, text):
    server = Server(posts=[(status, body)])
    result, out, _ = run_push(repo, server)
    assert result == code and text in out
    posts = [c for c in server.calls if c[0] == "POST"]
    assert len(posts) == (ctf.SEND_ATTEMPTS if status >= 500 else 1)  # 4xx is never retried


def test_local_checks_stop_a_push_before_sending(repo):
    (repo / "features.yaml").write_bytes(FEATURES.replace(b'"orbit-lantern-42"', b"change-me"))
    server = Server()
    assert run_push(repo, server)[0] == ctf.EXIT_FAILED and server.calls == []
    (repo / "features.yaml").write_bytes(FEATURES)
    for i in range(3):  # each under the per-file limit, together over 2 MiB compressed
        (repo / "tools" / f"big{i}.bin").write_bytes(os.urandom(900 * 1024))
    code, out, _ = run_push(repo, server)
    assert code == ctf.EXIT_FAILED and "limit is 2,097,152" in out and server.calls == []
    for i in range(3):
        (repo / "tools" / f"big{i}.bin").unlink()
    (repo / "agent.py").unlink()
    assert run_push(repo, server)[0] == ctf.EXIT_SETUP and server.calls == []


def test_a_failed_build_and_a_slow_one(repo):
    failed = Server(gets=[(200, {"state": "failed", "failure": {
        "code": "build_failed", "issues": []}})])
    code, out, _ = run_push(repo, failed)
    assert code == ctf.EXIT_FAILED and "did not build" in out
    slow = Server(gets=[(200, {"state": "building"})])
    times = iter([0.0] + [ctf.POLL_LIMIT_S + 1] * 5)
    code, out, _ = run_push(repo, slow, clock=lambda: next(times))
    assert code == ctf.EXIT_PENDING and "Still building" in out


def test_login_saves_the_key_privately_and_logout_forgets_it(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    out = io.StringIO()
    assert ctf.main(["login", "--site", SITE], env, out=out, ask=lambda _: KEY) == ctf.EXIT_OK
    path = tmp_path / "cfg" / "ctf" / "push-key"
    assert path.read_text().strip() == KEY and KEY not in out.getvalue()
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert ctf.load_key(env) == KEY
    assert ctf.load_site(env, None) == SITE
    other = "ctfp_" + "o" * 43
    assert ctf.load_key({**env, "CTF_PUSH_KEY": other + "\r\n"}) == other
    with pytest.raises(ctf.SetupError) as bad:
        ctf.load_key({**env, "CTF_PUSH_KEY": KEY + "\x00"})
    assert KEY not in str(bad.value)
    assert ctf.main(["logout"], env, out=io.StringIO()) == ctf.EXIT_OK
    assert not path.exists()
    assert ctf.main(["status"], env, out=io.StringIO()) == ctf.EXIT_SETUP


@pytest.mark.parametrize(("site", "key", "code"), [
    ("http://ctf.example.test", KEY, ctf.EXIT_SETUP),
    (SITE, "not-a-key", ctf.EXIT_SETUP),
    ("http://127.0.0.1:8000", KEY, ctf.EXIT_OK),
])
def test_login_checks_the_site_and_the_key(tmp_path, site, key, code):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    assert ctf.main(["login", "--site", site], env, out=io.StringIO(),
                    ask=lambda _: key) == code


def test_status_shows_the_team_builds():
    out = io.StringIO()
    server = Server(gets=[(200, {"executing_build": "b-2", "queued_build": None,
                                 "selectable_artifact": "a-1", "live_artifact": "a-0",
                                 "held": True})])
    assert ctf.status(SITE, KEY, out=out, send=server) == ctf.EXIT_OK
    text = out.getvalue()
    assert "Building: b-2" in text and "Queued: -" in text and "Held:" in text


def test_the_http_client_sends_the_key_only_as_a_bearer_header():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["auth"] = self.headers["Authorization"]
            seen["path"] = self.path
            seen["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            payload = json.dumps({"code": "upload_not_allowed"}).encode()
            self.send_response(409)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/build"
        status, body, _ = ctf.http("POST", url, key=KEY, body=b"zip",
                                   headers={"Content-Type": "application/zip"})
    finally:
        server.shutdown()
    assert (status, body) == (409, {"code": "upload_not_allowed"})
    assert seen == {"auth": f"Bearer {KEY}", "path": "/api/build", "body": b"zip"}


@pytest.mark.parametrize(("extra", "text"), [
    ({"tools/caf\u00e9.py": b"x"}, "plain ASCII"),
    ({"tools/big.py": b"#" * (1024 * 1024 + 1)}, "is over 1,048,576 bytes"),
    ({f"tools/t{i}.py": b"" for i in range(130)}, "the limit is 128"),
])
def test_names_and_sizes_the_builder_rejects_are_caught_locally(repo, extra, text):
    for name, data in extra.items():
        (repo / name).write_bytes(data)
    server = Server()
    code, out, _ = run_push(repo, server)
    assert code == ctf.EXIT_FAILED and text in out and server.calls == []


def test_a_case_only_name_collision_is_caught_locally():
    # Tested directly: on a case-insensitive filesystem (Windows, default macOS) the second
    # write overwrites the first, so no team there can produce this pair.
    problems = ctf.local_problems([("tools/A.py", b"1"), ("tools/a.py", b"2")])
    assert any("upper/lower case" in problem for problem in problems)


def test_collect_lists_by_posix_path_whatever_the_platform_order(repo, monkeypatch):
    builtin_sorted = sorted

    def case_insensitive_paths(items, key=None):  # how WindowsPath objects compare
        return builtin_sorted(items, key=key or (lambda path: str(path).lower()))

    monkeypatch.setattr(ctf, "sorted", case_insensitive_paths, raising=False)
    _, skipped = ctf.collect(repo)
    assert skipped == ["README.md", "ctf.py", "harness/server.py"]


def test_a_fresh_clone_is_told_to_copy_the_example(repo):
    (repo / "features.yaml").unlink()
    (repo / "features.example.yaml").write_text("version: 1\n")
    server = Server()
    code, out, _ = run_push(repo, server)
    assert code == ctf.EXIT_SETUP and server.calls == []
    assert "copy features.example.yaml to features.yaml and set your passphrase" in out
    (repo / "features.example.yaml").unlink()
    code, out, _ = run_push(repo, server)
    assert "Missing features.yaml; push from your boilerplate folder." in out


def test_a_quoted_passphrase_that_starts_like_the_placeholder_is_fine(repo):
    (repo / "features.yaml").write_bytes(
        FEATURES.replace(b'"orbit-lantern-42"', b'"change-me #1"'))
    assert run_push(repo, Server())[0] == ctf.EXIT_OK


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_symlinks_are_listed_not_uploaded(repo, tmp_path):
    (tmp_path / "secret.txt").write_text("not for upload")
    (repo / "tools" / "link.py").symlink_to(tmp_path / "secret.txt")
    files, skipped = ctf.collect(repo)
    assert "tools/link.py" not in [n for n, _ in files] and "tools/link.py (link)" in skipped


@pytest.mark.parametrize(("posts", "gets", "code"), [
    ([(202, {})], None, ctf.EXIT_PENDING),
    ([(422, {"code": "invalid_archive", "issues": ["oops", {"max_allowed_bytes": "x"}]})],
     None, ctf.EXIT_FAILED),
    (None, [(200, {"state": "failed", "failure": "boom"})], ctf.EXIT_FAILED),
    (None, [(200, {"state": ["ready"]}), (200, {"state": "ready"})], ctf.EXIT_OK),
    ([ConnectionResetError(), IncompleteRead(b""), (202, {"build_id": "b"})], None,
     ctf.EXIT_OK),
])
def test_odd_answers_never_crash(repo, posts, gets, code):
    assert run_push(repo, Server(posts=posts, gets=gets))[0] == code


def test_redirects_are_refused_so_the_key_stays_put():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append((self.path, self.headers["Authorization"]))
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/build"
        status, _, _ = ctf.http("POST", url, key=KEY, body=b"zip")
    finally:
        server.shutdown()
    assert status == 302 and hits == [("/api/build", f"Bearer {KEY}")]


def test_every_build_failure_code_has_a_message():
    codes = {"unauthenticated", "forbidden", "upload_not_allowed", "upload_too_large",
             "invalid_archive", "disallowed_path", "unsafe_entry", "decompression_limit",
             "invalid_features", "request_conflict", "base_unavailable", "build_timeout",
             "build_failed", "check_failed", "unknown_build", "service_unavailable",
             "internal_error", "invalid_request"}  # agentic-ctf BuildErrorCode + the 400
    assert codes <= set(ctf.MESSAGES)


def test_a_cancelled_build_explains_itself(repo):
    server = Server(gets=[(200, {"state": "cancelled"})])
    code, out, _ = run_push(repo, server)
    assert code == ctf.EXIT_FAILED and "push phase closed" in out

