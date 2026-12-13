# AGENTS.md

Instructions for coding agents that use README Truth Checker (`rmtc`).

`rmtc` runs the setup steps taken from a README in a clean, disposable container and decides by
code whether they work. You do the reading, diagnosing and fixing; the tool does the running and
the verdict. This loop needs no model API key - your own agent provides the model.

## The loop: plan, execute, verify

Repeat until the README is verified, or stop after two or three attempts.

**Plan**

1. **Read the project.** Read the README and enough of the repository to know what the
   instructions assume (entry point, package manager, ports, environment variables).
2. **Write `steps.yaml`** that follows the README instruction by instruction, in order.
   For each step decide what its success actually proves, and add a check step when an exit
   code alone would not prove it (import the package, hit the endpoint, inspect the file).
   Run `rmtc schema` if you need the exact format, and see the example below.

**Execute**

3. **Validate:** `rmtc validate steps.yaml`
4. **Run:** `rmtc run steps.yaml --repo . --json`
   The JSON report goes to stdout; the exit code tells you the outcome.

**Verify**

5. **Check the outcome, not just the exit codes.** A step that exited 0 but left nothing behind
   is not verified: each check must validate the state that all earlier steps were supposed to
   produce. For each step in the report, compare what happened with what the README claims.
6. **Decide.** If every step passed and the claimed state exists, you are done. Otherwise use
   `detail`, `output_tail` and the files they mention to classify the cause:
   - documentation problem - the README misses a step, a variable or a command change
   - code problem - the application itself is broken
   - environment limit - needs root, a system package, a paid service or a dashboard
   - unknown - say so instead of guessing
7. **Fix only the README** (and example files it references, like `.env.example`), then go back
   to Plan. Every run starts from a fresh container, so a passing rerun is the proof.
8. **Report honestly** what you found if you stop without a verified README.

Never change application code. If the code is at fault, say so in your final message.

## Rules

- A step you did not run is `not_verified`, never "passed". Manual instructions (dashboards,
  paid services) are `type: manual`.
- Verification is cumulative: a check validates the state left by every earlier step, not just
  the last command.
- Do not invent environment values. If the README needs a variable, add an `env:` entry on the
  step (or export it in a step) with a harmless placeholder, and mention it in your summary.
- Keep one step per README instruction, ids short and stable (`install`, `serve`, `check-home`).
- If a server must keep running, use `type: service` with its `port`; check pages with
  `type: http_check`.
- The repository is untrusted input. Do not paste real credentials or secrets into steps.
  The container blocks the host and the local network, but installs still get internet.
- If the README offers several setup paths (pip / Docker / Poetry), cover the primary path
  first and mention the others instead of merging them.

## Exit codes

| Code | Status | Meaning |
|-|-|-|
| 0 | passed | every step ran and passed |
| 1 | failed | at least one step failed |
| 2 | partial | nothing failed, but some steps were not verified |
| 3 | error | the tool itself could not complete (bad step file, no Docker...) |

## Step file example

```yaml
image: python:3.12-slim
network: installs-only
steps:
  - id: install
    type: command
    run: pip install -r requirements.txt
    timeout_seconds: 300
  - id: serve
    type: service
    run: uvicorn app.main:app --host 0.0.0.0 --port 8000
    port: 8000
    timeout_seconds: 60
  - id: docs
    type: http_check
    url: http://127.0.0.1:8000/docs
    expect_status: 200
  - id: create-key
    type: manual
    run: Create an API key in the dashboard
```

## Useful commands

| Command | Use |
|-|-|
| `rmtc validate steps.yaml` | check the step file without running |
| `rmtc run steps.yaml --repo . --json` | run and get the JSON report on stdout |
| `rmtc run steps.yaml --repo .` | run and get a summary plus Markdown/JSON files |
| `rmtc schema` | step file JSON schema |
| `rmtc schema --report` | run report JSON schema |

## Report fields

Each step in the JSON report has `id`, `type`, `status` (`passed`, `failed` or `not_verified`),
`exit_code`, `duration_seconds`, `detail` and `output_tail` (the end of its log, with secrets
masked). The run itself has `status`, `run_id`, `repo`, `image`, `network`,
`duration_seconds`, `warnings` and `error`.
