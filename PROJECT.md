# README Truth Checker

Working name. A command line tool that checks whether someone who follows a project's README on a clean machine ends up with a working project.

## The problem

READMEs fall behind the code. A required environment variable is added, a command is renamed, a dependency is missed. The author does not notice because their machine is already set up. The next developer loses hours.

Example:

1. The README says to clone, install requirements and run `uvicorn app.main:app`.
2. In an empty container, the last step fails with `KeyError: 'DATABASE_URL'`.
3. The tool traces the variable in the code, finds `.env.example` and identifies the missing step.
4. It proposes a README change, then runs every step again from the start in a new container.
5. Only if that clean run passes is the problem reported as fixed.

## Who it is for

1. Open source maintainers who want to know their setup instructions work.
2. Developers joining a project who want to know where setup breaks.
3. Teams that want this checked in CI.

## Core rules

1. Success is decided by code, never by a model.
2. A fix counts only after a clean run in a fresh container.
3. Anything that cannot be checked is reported as not verified, never as passed.
4. The tool does not change application code. If the code is at fault, it reports that.
5. The original repository is never modified. Fixes are delivered as a patch file.

## How it works

| Part | Type | Job |
|-|-|-|
| Extractor | Model | Turns the README into ordered steps, each with an expected result |
| Runner | Code | Runs steps in a container and records output and exit codes |
| Diagnoser | Model | Reads the failing output and relevant files to find the cause |
| Fixer | Model | Proposes a README change |
| Verifier | Code | Runs the corrected steps in a fresh container |

Flow: extract, run, diagnose, fix, verify. The diagnose, fix and verify loop stops at a configured number of attempts.

### Step types

| Type | Example | How it is checked |
|-|-|-|
| command | `pip install -r requirements.txt` | Exit code |
| service | `uvicorn app.main:app` | Process stays up and its port accepts connections |
| http_check | Open `/docs` | Response status |
| manual | Create a key in a dashboard | Not run, reported as not verified |

A step file looks like this:

```yaml
image: python:3.12-slim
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
    url: http://localhost:8000/docs
    expect_status: 200
```

State such as the working directory, environment variables and an activated virtual environment must carry from one step to the next, as it would in a developer's terminal.

### Results

| Status | Meaning | Exit code |
|-|-|-|
| passed | Every step was run and checked | 0 |
| failed | At least one step failed | 1 |
| partial | Nothing failed, but some steps were not verified | 2 |
| error | The tool itself could not complete the run | 3 |

## Scope of version one

Included:

1. Python repositories.
2. Linux containers.
3. Command line use with a local path or a public repository URL.
4. A report in Markdown and JSON, plus a README patch.

Not included:

1. Other languages.
2. Windows or macOS specific instructions.
3. Steps that need paid services, real credentials or a browser dashboard.
4. A web interface or hosted service.

## Stack

| Need | Choice |
|-|-|
| Language | Python 3.12, managed with uv |
| Command line | Typer |
| Data models and validation | Pydantic |
| Containers | Docker SDK for Python, on Docker Desktop for development |
| Model access | Any OpenAI compatible API, starting with Groq |
| Run state | Files saved per run, so an interrupted run can resume |
| Tests | pytest |

No agent framework. The flow is small enough to write and debug in plain Python.

## Model use and limits

Users supply their own API key. Provider, base URL and model are set per role in configuration, so nothing is tied to one vendor.

Groq free plan limits, from its documentation as checked on 13 December 2026, for `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`:

| Limit | Value |
|-|-|
| Requests per minute | 30 |
| Requests per day | 1,000 |
| Tokens per minute | 8,000 |
| Tokens per day | 200,000 |

These can change. Check https://console.groq.com/settings/limits for your account.

Tokens are the main constraint. A rough, unmeasured estimate is 20,000 to 60,000 tokens for a README that fails. To stay within limits:

1. A README that passes needs only the extraction call.
2. Send only the end of a failing log and the files that relate to it.
3. Cache extraction results by README content.
4. Respect the `retry-after` header and the remaining token headers.
5. Record tokens used per run from the first version that calls a model.

## Security

The tool runs commands from repositories that may be hostile, so this is part of the design, not a later addition.

1. No host directories mounted. The repository is copied into the container.
2. No Docker socket, no host secrets and no API keys inside the container.
3. Non-root user by default, with limits on memory, CPU, processes and time.
4. Package installs need network access. Access to the host machine and local network must be blocked explicitly, because Docker does not do this by default. This must be solved and tested before running repositories you do not trust.
5. README and repository text are untrusted input to the models. Model output is validated against a schema, and models get no tools that act outside the container.
6. Secrets are redacted from logs before they are stored or sent to a provider.
7. Users are told that parts of the repository are sent to their model provider.

Some READMEs need system packages or root. Version one reports these as not verified unless the user allows it in configuration.

## Build plan

### Phase 1: Runner

Build the step file format, container lifecycle, step execution, checks and report. No models.

Done when: it correctly passes a working sample repository, fails a broken one with the right step and output, and leaves no containers behind.

### Phase 2: Extractor

Turn a README into the step file format. First, write the expected steps by hand for 10 real READMEs, to use as the test set.

Done when: extracted steps match the hand written ones to an accuracy target you set before running the test.

Release point: a check only version other developers can install and use.

### Phase 3: Diagnoser

Classify each failure as a documentation problem, a code problem, an environment limit or unknown, with evidence.

Done when: it names the correct cause on repositories you broke on purpose.

### Phase 4: Fixer and verifier

Produce a README patch and verify it with a clean run. Run a failing step again before diagnosing it, to catch flaky failures.

Done when: every patch reported as fixed passes from a fresh container.

### Phase 5: Release

Package it, document configuration, handle rate limits and resume, and complete the security tests.

Done when: another developer installs and runs it without your help, and the tool passes its check on its own README.

### Phase 6: Reach

Add a GitHub Action and run a benchmark on 20 small repositories.

Done when: the results are published. Review every patch yourself before opening a pull request.

## Measures of success

| Measure | Why it matters |
|-|-|
| Extraction accuracy | A wrong step gives a wrong verdict |
| False passes | The most harmful error, target zero |
| False failures | Too many and people stop trusting it |
| Fix rate on documentation problems | Shows whether the fixer is useful |
| Tokens and minutes per repository | Shows whether the free tier is practical |

## Before building

Try Runme and Doc Detective, which also run steps taken from documentation. Write down what they do well and what this tool does differently. The intended difference is that it works on an ordinary README with no special markup, then diagnoses and fixes what fails.

## Open questions

1. Final name.
2. Licence.
3. Whether to allow network access during service and check steps, or only during installs.
4. How to handle a README with several alternative setup paths, such as pip, Docker and Poetry.
