# Progress

Active phase only. Steps are a guide, not a rigid sequence — revisit or reorder as needed.
Legend: `[x]` done · `[~]` iterating · `[ ]` up next

## Phase 1: First Light

- [x] Repository setup (`docs/Kestrel.md`, `AGENTS.md`, `README.md`, `CHANGELOG.md`)
- [x] Python project scaffolding (`pyproject.toml`, `uv`, `justfile`)
- [x] GitHub Actions CI (`just check` + `just test`)
- [~] Two-body orbit & fixed-step RK4 (verify period & 1,000-orbit energy drift)
- [ ] Earth rotation (GMST) & sub-satellite lat/lon/alt
- [ ] Hand-coded Sun position & cylindrical eclipse (verify against `skyfield`)
- [ ] Mission clock: LIVE (analytic jump from launch epoch) & SCENARIO (1×–1000× warp)
- [ ] Textual dashboard (quiet columns + braille ground track)

## Next up

- Socratic warm-up on reference frames, two-body mechanics, orbital elements, and RK4.
- Implement two-body state vector + fixed-step RK4 in `world/` and verify period & 1,000-orbit energy conservation.
