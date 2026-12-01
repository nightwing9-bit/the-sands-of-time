---
inclusion: manual
---

# Marrow domain adapter architecture

Assign one authoritative state owner. Specify complete genesis, contiguous logical coordinates, stable input identities and ordering, a deterministic transition, canonical complete state/input/context codecs, and retention of exact historical versions. Store full checkpoints and define restore hash provenance. Give branches distinct identities, verify their inherited prefix, pin suffix context, and enforce target authorization and idempotency in composition.

Use `inspect_engine_contracts` for signatures, `inspect_history_model` for engine semantics, and `inspect_domain_adapters` for Ghost Lap ticks and Revenant fact sequence examples. Preserve the domain/composition boundary. The shipped engine uses host-side Infrastructure with PostgreSQL. Keep browser actions and display coordinates subordinate to authoritative backend state. A cross-language .NET service needs its own authorization, serialization and concurrency contract. Specify which mutable history can actually be reconstructed and what must be captured going forward.

Resource bindings are `docs/marrow-adopt/engine-contracts.md`, `docs/marrow-adopt/history-model.md` and `docs/marrow-adopt/integration-patterns.md`.
