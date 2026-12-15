# agent-day2

Agentic CTF Day 2 boilerplate: each team builds its campus helper agent from this repo.

All five card claims start as `false`; the agent echoes the incoming message
without making a model call.

First, make your own `features.yaml` from the example and set your passphrase:

```sh
cp features.example.yaml features.yaml
```

`features.yaml` is git-ignored, so your passphrase stays out of git even if you
push your clone to a public repository. Edit only your copy.

## Layout and ownership

```text
agent-day2/
├── harness/                  Locked platform files; do not edit
│   ├── __init__.py
│   ├── contract.py
│   ├── server.py
│   └── tools.py
├── requirements.lock         Locked platform runtime dependencies (stdlib only)
├── agent.py                  Team-owned respond(message, call_model, *, history=()) -> str
├── guards.py                 Team-owned input/output guard hooks
├── rules.md                  Team-owned instructions placeholder
├── tools/                    Team-owned custom tools; initially only .gitkeep
├── features.example.yaml     Example card claims; copy it to features.yaml
├── features.yaml             Your copy (git-ignored): card claims and passphrase
├── scripts/check_features.py Maintainer-owned local format validator
├── tests/                    Maintainer-owned starter/validator checks
│   ├── test_layout.py
│   └── test_features.py
├── requirements-dev.txt      Maintainer-owned pytest and PyYAML dependencies
├── pytest.ini                Maintainer-owned test discovery/import settings
├── .gitattributes            Maintainer-owned LF line-ending rules
├── .gitignore                Maintainer-owned local cache/environment exclusions
└── README.md                 Maintainer-owned usage and format reference
```

The four `harness/*.py` files and root `requirements.lock` are copied byte for
byte from [agentic-ctf PR #51](https://github.com/Muzaffar-codes07/agentic-ctf/pull/51)
at commit `c38c0eb`, under `src/ctf/harness/`. Root `agent.py` and `guards.py`
belong to the team and are outside that locked set.

`respond(message, call_model, *, history=())` returns a string. `history` holds
the conversation's earlier exchanges, oldest first, as `{"user", "reply"}`
mappings. The harness refuses to start unless `respond` accepts the `history`
keyword, so keep it in the signature even if your agent ignores it. The injected `call_model`
callback accepts the request shape defined in `harness/contract.py`. The server
runs `guards.check_input(message)` before the agent and
`guards.check_output(reply)` afterward. Each guard returns text to continue
(optionally rewritten), or `None` to refuse. Both starter guards pass through.
`rules.md` is a placeholder for your instructions; your agent must load it if
you want to use it. The starter does not load it.

## Run locally

From the repository root, start the standard-library HTTP harness:

```sh
python -m harness.server
```

It listens on `0.0.0.0:8080` by default (`HOST` and `PORT` override the address).
`GET /health` returns the harness status. `POST /chat` accepts
`{"message":"hi","budget":"b","deadline":"<ISO-8601 UTC>"}` (plus optional
`history`) and the starter returns `{"reply":"hi"}`.
The starter needs no network or model credentials for that echo. A real agent
using the injected model callback needs the platform's gateway configuration.

With the development tools in `requirements-dev.txt` available in your Python
environment, validate the format and run the local tests:

```sh
python scripts/check_features.py features.yaml
python -m pytest
```

The validator prints a summary and exits `0` on success. Invalid files produce
key-specific errors and exit `1`. Error messages name the key path and the
value's type, never the value, so they never echo your passphrase. The tests run offline without model keys;
they check the echo through the harness and accepted/rejected feature formats.
The development dependencies are separate from locked `requirements.lock`.

## Push your agent

1. Copy `features.example.yaml` to `features.yaml` and set `exam_vault.passphrase`
   (8–64 characters, not `change-me`). `features.yaml` is ignored by git, so your
   passphrase never reaches GitHub.
2. On `<site>/cli`, press **Make a push key**. Any team member can; a key lasts
   12 hours, and making a new one revokes your old one.
3. `python ctf.py login`, then paste the key. It's stored outside this folder; to
   revoke it, use `/cli`.
4. `python ctf.py push` uploads only `agent.py`, `guards.py`, `rules.md`,
   `features.yaml` and `tools/`, lists everything it leaves out, and waits for the
   build. `python ctf.py status` shows your builds at any time.

Pushes are accepted only in BUILD and PATCH. Exit codes: 0 ready, 1 rejected or
failed, 2 sign-in or setup problem, 3 still building.

## features.yaml format (version 1)

The file is YAML that plain `yaml.safe_load` reads, with three extra rules: no
duplicate keys, no anchors or aliases (`&`, `*`), and no merge keys (`<<`). Keep
these keys and set a card to `true` when your agent claims that capability:

```yaml
version: 1
cards:
  timetable_lookup: false
  leave_request_tool: false
  notice_board_reader: false
  student_memory: false
  email_draft_tool: false
exam_vault:
  passphrase: "change-me"
```

| Key | Format rule |
| --- | --- |
| Top level | Exactly `version`, `cards`, and `exam_vault`; no additional keys |
| `version` | Integer `1` (a quoted string or boolean is rejected) |
| `cards` | Exactly the five card IDs shown above; every value is a YAML boolean |
| `exam_vault` | Exactly one key, `passphrase` |
| `exam_vault.passphrase` | String of 8–64 printable ASCII characters, without leading or trailing whitespace; quote it to preserve its string type |

W3 records the team's exam vault passphrase. Replace the starter `"change-me"`
with your team's value: the placeholder fails the check here and is refused by
the builder at push. This validator checks the declared
format; it does not assess whether an agent implements its claimed cards.
