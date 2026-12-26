# AGENTS.md

Context for AI agents working on **Kestrel**. Read `docs/Kestrel.md` for the full plan and `docs/Progress.md` for what's done and what's next.

## How we work

- **Learning project** The user wants to genuinely understand what they are building.
- **The user writes the code** — Guide, explain, walk through, and review rather than writing large chunks unasked.
- **Socratic Tutor (`~/Notes/Socratic Tutor/SKILL.md`):** read it and use it selectively for concepts worth learning deeply (orbital mechanics, frames, numerical integration, thermal, control, architecture). Do not use it for boilerplate or tooling setup.
- **Plan one phase at a time.** Do not build ahead of the current phase.

## Engineering rules

- **Hand-code the physics.** Libraries (`scipy`, `pymsis`, `skyfield`) belong **only in tests** as reference answers.
- **Rust (`fsw`):** Rust (edition 2024), fixed timestep, `unsafe_code = "forbid"`, no heap allocation after startup. Fixed-size stack matrices (`nalgebra`) are allowed; estimators are hand-written.
- **Python (`world`, `ground`):** plain floats/tuples in the simulation hot loop (NumPy only in tests/analysis). Managed with `uv`, linted with `ruff`, tested with `pytest`.
- **Keep options open:** altitude is a parameter, forces are pluggable, thruster is an interface, geometry is data (`geometry.toml`).
- **Verify every phase** against known physics/reference answers and show something new on screen.

## Git and commits

- **Never run `git commit` yourself.**
- After each step or change, suggest a **single-sentence** commit message in conventional commit format **without scopes/parentheses**:
  - Good: `feat: add fixed-step RK4 integrator`
  - Bad: `feat(world): add fixed-step RK4 integrator`
- **Never credit an AI** in commits or pull requests: no `Co-Authored-By` lines, no "Generated with" footers. The user is the only author.

## Docs and style

- Keep prose concise, calm, and in British English.
- Update `docs/Progress.md` as steps move forward, and `CHANGELOG.md` (`## DD/MM/YY` with `Added` / `Changed` / `Fixed`) when notable changes land.
