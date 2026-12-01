# Marrow verification properties

| Property | Evidence | Profile |
| --- | --- | --- |
| P01 reconstruction | `INV-DET` and `INV-ORDER`, original ShelfLog fold and codec round trips | Pure and PostgreSQL |
| P02 checkpoints | `INV-CKPT`, stored checkpoint origins and positions between intervals against the oracle | PostgreSQL |
| P03 exact restore | `INV-EXACT`, every valid source position and independent replay | PostgreSQL |
| P04 fork prefix | `INV-FORK`, both siblings match the original prefix through their fork | PostgreSQL |
| P05 source preservation | `INV-SOURCE`, source manifest, records, inputs and checkpoints have identical digests | PostgreSQL |
| P06 sibling independence | `INV-BRANCH`, A's append leaves B's rows unchanged and both match independent oracles | PostgreSQL |
| P07 alignment | `INV-COMPARE`, same-root comparisons, ordering, repeated positions and invalid endpoints | PostgreSQL |
| P08 invalid cases | `INV-INVALID`, `INV-VERSIONS` and `INV-CAPTURE`, invalid commands and positions, missing historical registration, invalid codecs and unauthorized subject | Pure and PostgreSQL |

The harness uses FsCheck 3.6.0 and xUnit 2.9.3. Use seed pair `104729,130363`. The pure profile executes 200 cases and the full profile adds 12 generated histories plus the finite PostgreSQL scenario and the original domain test. Generated histories vary first stock, command mix, length, checkpoint interval and fork coordinate, starting at empty genesis. The suite checks declared counts and has no discarded or skipped cases. The transition mutation exercise demonstrated an underapplied reservation against the original ShelfLog oracle.

The focused harness runs under .NET. Use Kiro to help invoke or interpret the harness. The IDE Spec Correctness feature has its own execution and evidence. [FsCheck runner](https://fscheck.github.io/FsCheck/RunningTests.html) · [Kiro Spec Correctness](https://kiro.dev/docs/specs/correctness/)
