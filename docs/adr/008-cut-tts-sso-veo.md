# ADR-008: Cut TTS, Class SSO, and VEO Features

## Status
Accepted

## Date
2026-08-04

## Context
The original `tt2026online-v3` codebase contained 3 major systems that were tightly coupled to Subtitle:

1. **TTS (Text-to-Speech)** — generate audio from text, used in dubbing
2. **Class SSO** — central auth hub, shared with other editing apps
3. **VEO (AI Video)** — generate video from text, experimental

**Problems:**
- Combined complexity obscured the Subtitle logic
- TTS and VEO were experimental, not production-ready
- SSO coupling required maintaining a separate service
- All 3 systems needed separate testing, monitoring, deps
- User explicitly said "No TTS, No Class SSO, No VEO" for the rebuild

## Decision
**Cut all 3 features from the rebuild.** Focus on Subtitle + Membership only.

## Consequences
### Positive
- **90% less code** to maintain
- **Faster development** — no SSO coupling, no TTS/VEO testing
- **Clearer architecture** — single concern (Subtitle)
- **Independent deploy** — can be deployed without other systems
- **Less surface area** — fewer security concerns

### Negative
- **No TTS** — users who want dubbing need a separate tool
- **No central auth** — no single login across multiple apps
- **No AI video gen** — no video-from-text feature
- **Lost v3 features** — had to be cut

### Neutral
- TTS/SSO/VEO may be added back as separate services in the future
- Cutdee SSO (`https://www.<registrar-domain>`) already exists for SSO (could integrate later)
- Other tools in user's portfolio handle TTS (dubbing) and VEO

## Alternatives Considered
### Keep all 3 systems, refactor in place
- Pro: no feature loss
- Con: 3+ months of refactoring, doesn't address velocity problem
- Why rejected: ADR-001 already decided to rebuild

### Keep 1-2 of them
- Considered: TTS only (popular)
- Pro: retains popular feature
- Con: still adds 30% code, more testing, more deps
- Why rejected: user said no TTS explicitly

### Build them as separate services, integrate via API
- Pro: clean separation
- Con: more services to operate
- Why rejected: can be done later if needed

## Notes
- See [MIGRATION_FROM_V3.md](../MIGRATION_FROM_V3.md) for what was kept vs cut
- Cutdee SSO: `https://www.<registrar-domain>` (separate, not integrated yet)
- TTS dubbing: separate service on `<tts-host>` (port unknown, 1.9 GB VRAM)
- Future: API tokens could allow integration with other tools
