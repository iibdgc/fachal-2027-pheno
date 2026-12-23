# Domain Documentation Layout – Single‑Context

The repository follows a **single‑context** structure:

- A single `CONTEXT.md` file (you may add one at the repo root to describe domain terminology, data sources, etc.).
- Architecture decision records live under `docs/adr/`.
- All engineering‑skill agents will read `CONTEXT.md` (if present) and the ADR directory to understand project‑specific language and past decisions.

If the project later becomes a monorepo with multiple contexts, create a `CONTEXT-MAP.md` at the repo root and adjust this file accordingly.
