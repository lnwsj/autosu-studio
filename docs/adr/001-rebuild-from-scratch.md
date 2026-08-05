# ADR-001: Rebuild from Scratch (Not Trim Existing Codebase)

## Status
Accepted

## Date
2026-08-04

## Context
The original AutoSu Studio was based on the 334-file `tt2026online-v3` codebase, a monolithic app containing:
- TTS (text-to-speech)
- Class SSO (central auth)
- VEO (AI video)
- Membership + Subtitle systems
- Multiple conflicting dependencies
- 3+ years of accumulated code

**Problems:**
- Build times: 8+ minutes for any change
- Test coverage: ~0% (impossible to add)
- Documentation: scattered, outdated
- Multiple systems coupled (changing TTS broke Subtitle)
- 5 GB `node_modules` (irrelevant to Subtitle)
- Single-developer velocity: 1 feature per week

**Options considered:**
1. Continue with v3, fix critical bugs only
2. Refactor v3 in-place (incremental improvement)
3. Rebuild Subtitle + Membership from scratch (cut TTS/SSO/VEO)
4. Rebuild everything from scratch

## Decision
**Rebuild Subtitle + Membership from scratch**, cut TTS, Class SSO, and VEO. Build with strict 5-layer architecture, modern stack, and ~10% the code size.

## Consequences
### Positive
- **Code size:** 8,722 LoC (vs 334 files in v3)
- **Build time:** 0 (vanilla JS, no build)
- **Test coverage:** possible (small surface area)
- **Documentation:** comprehensive (this docs set)
- **Velocity:** 4 sprints in 1 day (vs 1 feature/week)
- **Maintenance:** clear architecture, no legacy

### Negative
- **Initial time investment:** 1 day for core (vs 0 for option 1)
- **Lost features:** TTS, SSO, VEO (deferred or cut)
- **No v3 features:** had to rebuild what we needed

### Neutral
- Same domain (Thai subtitle generation)
- Same business (creator/marketer)
- Different stack (FastAPI vs Node, MySQL vs Postgres)

## Alternatives Considered
### Option 1: Continue with v3, fix critical bugs
- Pro: 0 new code
- Con: velocity stays 1 feature/week, bugs pile up
- Why rejected: not sustainable

### Option 2: Refactor v3 in-place
- Pro: keep all features
- Con: 3+ months of refactoring with no new features; risky
- Why rejected: scope too large, blocked on architecture decisions

### Option 4: Rebuild everything from scratch
- Pro: clean slate
- Con: lose proven TTS/SSO/VEO code
- Why rejected: those features are not core to the product

## Notes
- Original v3 still runs in dev (dev branch, 44441 port)
- TTS/SSO/VEO may be added back later via separate services
- See [MIGRATION_FROM_V3.md](../MIGRATION_FROM_V3.md) for the rebuild history
