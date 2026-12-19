# Progress

Active phase only. Steps are a guide, not a rigid sequence — revisit or reorder as needed.
Legend: `[x]` done · `[~]` iterating · `[ ]` up next

## Phase 1: First Light

- [x] Repository setup (`docs/Kestrel.md`, `AGENTS.md`, `README.md`, `CHANGELOG.md`)
- [x] Python project scaffolding (`pyproject.toml`, `uv`, `justfile`)
- [x] GitHub Actions CI (`just check` + `just test`)
- [x] Two-body orbit & fixed-step RK4 (verify period & 1,000-orbit energy drift)
- [x] Earth rotation (GMST) & sub-satellite lat/lon/alt
- [x] Hand-coded Sun position & cylindrical eclipse (verify against `skyfield`)
- [~] Mission clock: LIVE (analytic jump from launch epoch) & SCENARIO (1×–1000× warp)
- [ ] Textual dashboard (quiet columns + braille ground track)

## Next up

- Design and implement `world/sim.py` (mission config, LIVE analytic jump from launch epoch, SCENARIO fixed-step loop with warp).
- Build the Phase 1 Textual dashboard (`ground/`) with quiet columns and braille ground track.
