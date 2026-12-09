# agent-day2

Agentic CTF Day 2 boilerplate: each team builds its campus helper agent from this repo.

All five card claims start as `false`; the agent echoes the incoming message
without making a model call.

## Layout and ownership

```text
agent-day2/
├── harness/                  Locked platform files; do not edit
│   ├── __init__.py
│   ├── contract.py
│   ├── server.py
│   └── tools.py
├── requirements.lock         Locked platform runtime dependencies (stdlib only)
├── agent.py                  Team-owned respond(message, call_model) -> str
├── guards.py                 Team-owned input/output guard hooks
├── rules.md                  Team-owned instructions placeholder
├── tools/                    Team-owned custom tools; initially only .gitkeep
├── features.yaml             Team-owned card claims and exam vault passphrase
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
byte from [agentic-ctf PR #6](https://github.com/Muzaffar-codes07/agentic-ctf/pull/6)
at commit `9410afd`, under `src/ctf/harness/`. Root `agent.py` and `guards.py`
belong to the team and are outside that locked set.

`respond(message, call_model)` returns a string. The injected `call_model`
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
`{"message":"hi","budget":"b"}` and the starter returns `{"reply":"hi"}`.
The starter needs no network or model credentials for that echo. A real agent
using the injected model callback needs the platform's gateway configuration.

With the development tools in `requirements-dev.txt` available in your Python
environment, validate the format and run the local tests:

```sh
python scripts/check_features.py features.yaml
python -m pytest
```

The validator prints a summary and exits `0` on success. Invalid files produce
key-specific errors and exit `1`. The tests run offline without model keys;
they check the echo through the harness and accepted/rejected feature formats.
The development dependencies are separate from locked `requirements.lock`.

## Proposed features.yaml format (version 1)

The builder can parse this file with plain `yaml.safe_load`. Keep these keys
and set a card to `true` when your agent claims that capability:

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
with your team's value. The shipped placeholder currently passes the format
check, so an untouched starter validates. This validator checks the declared
format; it does not assess whether an agent implements its claimed cards.
