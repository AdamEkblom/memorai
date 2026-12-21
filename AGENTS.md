# AGENTS.md

This file provides guidance to any coding agent (Claude Code, Codex, Cursor, Zed, Pi, Gemini CLI,
and others) working with code in this repository. It is the canonical instruction file for the
project: tool-specific files (`CLAUDE.md`, `.cursorrules`, `GEMINI.md`, …) should not exist —
update this document instead.

## Development Approach

This project is built pedagogically. The process works as follows:

- Before implementing each component, explain what it does, why it's designed that way, and how it fits into the broader system.
- At defined points, the user writes the code manually based on the explanation provided.
- The agent (or a review subagent) then verifies the implementation — checking correctness, adherence to project conventions, and understanding.
- Use leading questions to prompt thinking rather than handing over finished code. The goal is understanding, not just a working codebase.
- When providing skeleton or partial code, leave `# TODO:` comments at every point where the user is expected to add or complete an implementation.

## Technical Requirements

- **Purpose:** Local-first spaced-repetition agent that turns Wikipedia articles into durable memory via daily LLM-generated questions over a 7-day window. All inference and storage happen on-device; no content leaves the machine.
- **Platform:** macOS, Windows, Linux (cross-platform desktop daemon).
- **Devices:** Single-user personal laptop/desktop (M-series Mac is the primary perf target).
- **Language:** Python 3.12+ (3.13 preferred).
- **UI:** MVP — system tray (`pystray`) + OS notifications + `PySide6` answer dialog. Future — Tauri 2.x (Rust + TypeScript/React webview) as an optional shell over the same HTTP API.
- **Build tooling:** `uv` for dependency and virtualenv management; `ruff` for linting and formatting; `ty` (Astral) for type checking; `pytest` for tests.

## Core Framework Libraries

Platform-independent libraries used across the backend regardless of OS or device:

| Library | Role |
|---|---|
| `pydantic` + `pydantic-settings` | Data validation, structured LLM output schemas, config (`~/.memorai/config.toml`) |
| `pydantic-ai` | Installed but unused: prompts are `.jinja2` templates and LLM calls go through `memorai.llm.client.LLMClient` |
| `ladybug` (official Python package) | Embedded graph database — file-based, no server; all reads and writes via Cypher |
| `fastapi` + `uvicorn` | Local HTTP API server (bound to `127.0.0.1`) |
| `sqlmodel` | SQLite ORM for questions, answers, and scheduler state (`~/.memorai/memorai.db`) |
| `apscheduler` | In-process job scheduler for daily question delivery and retention sweeps; SQLite jobstore for restart-safe persistence |
| `transformers` + `torch` | `bge-small-en-v1.5` encoder for 384-dim chunk embeddings and the MNLI cross-encoder used for entailment checks |
| `httpx` | Async HTTP client for Wikipedia REST API and Ollama |
| `loguru` | Logging throughout the application |
| `typer` | CLI entry point (`python -m memorai`) |
| `pytest` | Test runner |
| `pytest-asyncio` | Async test support for FastAPI endpoints and ingestion pipeline |
| `pytest-cov` | Coverage reporting |
| `respx` | Mock `httpx` calls to Wikipedia REST API and Ollama |
| `testcontainers-python` | Throwaway containers for integration tests (e.g. future services) |

> Note: platform-specific UI/notification libraries (`pystray`, `PySide6`, `pync`, `winrt`, `notify2`) are intentionally excluded here — see the **Architecture** section.

## Firefox Extension

The extension at `extension/firefox/` must be signed and published on addons.mozilla.org (AMO) before shipping. During onboarding the install script should direct the user to the AMO page to install it permanently. Temporary loading via `about:debugging` is for development only — the extension does not survive a browser restart when loaded that way.

## LLM

**Model: Gemma 4 E4B** (`ollama pull gemma4:e4b`)

Gemma 4 E4B is Google's edge-optimised, 4-bit quantised instruction-tuned variant. It is the correct choice for this machine and use case:

- **Hardware fit:** requires ~12 GB RAM; the Apple M4 with 16 GB unified memory covers this with headroom for the OS and Python daemon. The M4's unified memory architecture (CPU and GPU share the same pool) makes it significantly more efficient than discrete-GPU setups at this memory size.
- **Capability fit:** 128K context window, native structured/JSON output (function calling), and multilingual support — all required by the ingestion and question-generation pipelines.
All LLM calls go through `memorai.llm.client.LLMClient` (a Protocol) so the model/server can be swapped without touching the rest of the codebase.

## Validation After Changes

After every source code change, run tests and build the solution to confirm tests pass and the build succeeds before considering the task complete. This does not apply to documentation-only changes (e.g. edits to `.md` files).

```bash
uv run ruff check . && uv run ty check && uv run pytest
```

## What This Is

Memorai is a local-first spaced-repetition daemon. It ingests Wikipedia articles, builds a LadybugDB knowledge graph, and delivers daily questions via OS notifications over a 7-day window. All inference runs locally via Ollama (Gemma 4 E4B). Article data is purged after the retention window — it is a training aid, not an archive.

## Commands

All commands must be run inside the virtual environment. Use `uv run` to execute within it, or activate it first with `source .venv/bin/activate`.

```bash
# Setup
uv sync --group dev

# Run daemon
uv run python -m memorai serve

# CLI enroll
uv run python -m memorai enroll https://en.wikipedia.org/wiki/Hippocampus

# Tests
uv run pytest
uv run pytest tests/unit/path/to/test_file.py::test_name   # single test

# Lint / format
uv run ruff check .
uv run ruff format .

# Type check
uv run ty check

# pi subagent model ids must be provider-qualified (e.g. opencode-go/deepseek-v4.1-flash)
# bare ids are ambiguous across providers; same rule in ~/.pi/agent/settings.json and agent .md files

# Infrastructure (first-time)
ollama pull gemma4:e4b
# LadybugDB is embedded — no server to start. The .lbug file is created
# automatically at ~/.memorai/memorai.lbug on first enroll.

# Schema migration (M2: Chunk.embedding FLOAT[512] -> FLOAT[384], CLIP retired).
# LadybugDB has no ALTER for a column type: delete the dev DB and re-enroll.
rm ~/.memorai/memorai.lbug
```

## Architecture

The app is a single Python daemon (`src/memorai/`) with five subsystems communicating via function calls and APScheduler jobs — not separate processes.

**Data flow:**
1. `memorai.ingestion.enroll(url)` → downloads article via Wikipedia REST API, chunks text, embeds chunks with `bge-small-en-v1.5` (384-dim), writes to LadybugDB. Entity/claim extraction via structured LLM output is not implemented yet.
2. APScheduler registers 7 jobs at enrollment time. Each fires `orchestrator.generate_and_deliver(article_id, day_index)`.
3. Question generator (`qgen.py`) asks the model for a search query, retrieves the top-k chunks with FTS (`QUERY_FTS_INDEX`), prompts the model with a Jinja2 template, and self-checks the item against the source chunks.
4. Answer validator (`validator.py`) grades MCQ trivially; grades free-text by asking Gemma 4 against the stored rubric.
5. Retention sweep runs nightly: deletes Chunk, Image, then Article nodes by `article_id` (three separate `DETACH DELETE` statements — LadybugDB requires explicit node table labels).

**Storage split:**
- LadybugDB (`~/.memorai/memorai.lbug`): knowledge graph (articles, chunks, entities, claims, images + embeddings as node properties)
- SQLite (`~/.memorai/memorai.db`): questions, answers, APScheduler jobstore
- Filesystem (`~/.memorai/images/`): article images
- Config: `~/.memorai/config.toml`

**LLM interface:** All model calls go through `memorai.llm.client.LLMClient` (a Protocol). The Ollama impl is `memorai/llm/ollama.py`. Swap the impl without touching callers.

**HTTP API:** FastAPI on `127.0.0.1` only. Key routes: `POST /ingest`, `GET /questions/pending`, `POST /questions/{id}/answer`, `POST /articles/{id}/satisfied`.

**Frontend:** MVP uses `pystray` (tray) + `PySide6` (answer dialog) + platform notification libs. A Tauri shell is deferred to M7; the backend is frontend-agnostic via the HTTP API.

## Key Conventions

- **Prompts** live in `memorai/prompts/` as `.jinja2` templates — never inline prompts in Python.
- **Embeddings:** `bge-small-en-v1.5` produces 384-dim float32, L2-normalised (`memorai/embed.py`). Only `Chunk` is embedded. Retrieval uses FTS, not vector search. The stored vectors serve evaluation jobs and validator checks only. PolarQuant compression (`memorai/quant/`) is deferred to M6.
- **Graph cleanup:** every node stores `article_id` for direct `DETACH DELETE` — do not rely on relationship traversal.
- **Graph queries:** all Cypher lives in `memorai/graph/queries.py`, parameterized. No raw query strings elsewhere.
- **Config:** `memorai.config` uses Pydantic Settings reading `~/.memorai/config.toml`.
- **Logging:** `structlog`, structured, written to `~/.memorai/logs/memorai.log`.
- **Type checking:** `ty` (Astral) is primary; fall back to `mypy --strict` if `ty` is too immature for a specific feature.
- Line length: 100. Target: Python 3.12+ (3.13 preferred).

## Writing Style

All prose you write — explanations, docs, comments, commit messages, review notes — MUST follow
ASD-STE100 Simplified Technical English (Issue 9). The full standard is at
`docs/ASD-STE100_ISSUE9.pdf` (Part 1 = writing rules, Part 2 = dictionary).

**Words (Section 1)**
- Use words that are approved in the dictionary, technical nouns, or technical verbs (1.1).
- Use an approved word only as the dictionary part of speech, and only with the approved meaning
  (1.2, 1.3).
- Use one technical noun for one item. Do not use different terms for the same item, and do not use
  regional, slang, or jargon words (1.11, 1.10).
- Use American English spelling (1.14).
- Use "must" for requirements. The dictionary maps "shall" and "should" to MUST, and "may" to
  CAN (Part 2 dictionary).

**Multi-word nouns (Section 2)**
- Write multi-word nouns of no more than three words (2.1). If a technical noun is longer, write it
  in full, then use a short form (2.2).

**Verbs (Section 3)**
- Use only these forms: infinitive, imperative, simple present, simple past, simple future, and past
  participle as an adjective (3.2). Do not use perfect or progressive tenses (3.2).
- Do not make complex verb constructions with auxiliary verbs (3.4). Use an approved verb for an
  action, not a noun (3.7).
- Use the "-ing" form only as a technical noun or as a modifier in a technical noun (3.5).
- Use the active voice. In descriptive writing, use the passive voice only when the agent is
  unknown (3.6).

**Sentences and paragraphs (Sections 4-6)**
- Procedural sentence: 20 words maximum. Descriptive sentence and note sentence: 25 words maximum
  (5.1, 6.3, 5.5).
- Write one instruction in each sentence, unless two actions occur at the same time (5.2).
- Write instructions in the imperative form (5.3). Do not use the imperative in descriptive writing
  (Section 6).
- If the reader must know a condition first, write the condition, a comma, then the command (5.4).
- Do not leave out words and do not use contractions (4.2).
- Use a vertical list for complex text (4.3). Use connecting words to connect related sentences
  (4.4). Use an article or demonstrative adjective where applicable (4.5).
- Give each paragraph one topic and no more than six sentences (6.5, 6.6).
- Write notes to give information only, not instructions (5.5).

**Punctuation (Section 8)**
- Do not use the semicolon. Write two sentences (8.1).
- Use hyphens to connect directly related words (8.2).
- A parentheses block counts as one word in the sentence (8.5).

**Exempt:** code, identifiers, file paths, quoted text, and `.jinja2` prompt templates.

## Testing

- Unit tests: pure functions (chunker, parser, embedder wrappers, validator rubric logic).
- Integration tests: use an in-memory LadybugDB instance (`lb.Database(":memory:")`) + `memorai.llm.FakeClient` (canned responses) — no real Ollama calls in CI.
- Golden-file tests: prompt generator output must match a JSON schema given fixture chunks.
- E2E smoke: `scripts/smoke.py` — enroll → advance scheduler clock → answer → expire → assert graph clean.
- Performance budget: ingestion of a 10k-word article < 60s on M-series Mac; question generation < 10s.

## Current Milestone

M0 (skeleton) → M1 (ingestion) → M2 (question gen) → M3 (scheduler + retention) → M4 (pystray shell) → M5 (free-text + rubric) → M6 stretch (TurboQuant) → M7 stretch (Tauri).
