# README Truth Checker

Check whether someone who follows a project's README on a clean machine ends up with a working project.

`rmtc` runs the setup steps from a step file inside a disposable Docker container, records every exit code and output, and reports whether the instructions actually work. Nothing is judged by a model: a step passes only if its check passes.

> Status: phase 1 (runner). The README extractor, diagnoser and fixer come next.

## Install

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync
uv run rmtc --help
```

Or install it as a tool:

```bash
uv tool install git+https://github.com/Jaywestty/RMTC
rmtc --help
```

## Use

Write a step file (YAML) that describes the README's instructions, then run it against a local project directory or a public repository URL:

```bash
uv run rmtc run steps.yaml --repo path/to/project --report-dir rmtc-reports
uv run rmtc run steps.yaml --repo https://github.com/owner/project.git
```

Exit codes: `0` passed, `1` failed, `2` partial (nothing failed, but some steps were not verified), `3` error.

`rmtc validate steps.yaml` checks a step file without running anything, and `rmtc schema` prints the step file's JSON schema.

### With an agent

If you already have a coding agent (Claude Code, Codex, OpenCode, ...), it can drive the whole loop without a model API key: the agent writes the step file from the README, runs the tool, reads the JSON report and patches the README until a clean rerun passes. Point your agent at [AGENTS.md](AGENTS.md) for the loop and its rules.

```bash
rmtc run steps.yaml --repo . --json   # JSON report on stdout, for the agent to read
rmtc schema                          # JSON schema, so the agent can write a valid step file
```

## Step file

| Key | Default | Meaning |
|-|-|-|
| `image` | `python:3.12-slim` | Container image |
| `workdir` | `/workspace` | Where the repository is copied |
| `env` | `{}` | Environment variables for every step |
| `network` | `installs-only` | `always`, `installs-only` or `never` |
| `allow_host_network` | `false` | Skip host/LAN isolation (trusted repositories only) |
| `run_as` | `nonroot` | `nonroot` or `root` |
| `steps` | required | Ordered list of steps |

Each step has `id`, `type`, `timeout_seconds` (default 300) and `env`, plus:

| Type | Extra fields | How it is checked |
|-|-|-|
| `command` | `run` | Exit code must be 0 |
| `service` | `run`, `port` | Stays up and the port accepts connections |
| `http_check` | `url`, `expect_status` (default 200) | Response status |
| `manual` | - | Not run; reported as not verified |

All steps share one shell, so the working directory, environment variables and an activated virtual environment carry from one step to the next like in a developer's terminal.

## Network and isolation

By default (`network: installs-only`) the container has network access only while `command` steps run; `service` and `http_check` steps run with the network disconnected, since they only need loopback. `always` and `never` are also available.

Unless `allow_host_network: true` is set, the runner installs firewall rules inside the container so steps cannot reach the host machine or the local network, and executes steps as a non-root user that cannot change those rules.

## Security model

- The repository is copied into the container; no host directory is mounted.
- No Docker socket, host secrets or API keys inside the container.
- Non-root user, plus memory, CPU, process and time limits.
- The container is removed at the end of every run, even when the run fails.

## Development

```bash
uv run pytest
uv run rmtc run steps.yaml --repo .   # the tool's own check on itself
```

Container tests need a running Docker engine and are skipped otherwise.
