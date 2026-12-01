# Shelf Reservations verification fixture

This directory ships the Shelf Reservations domain, original reducer test, and Marrow adapter and host used for the finite Stage 10 integration proof. The source files under `shelf/` match that fixture. The test harness is in [`../shelf`](../shelf). Run it from the toolkit root with the .NET 10 SDK selected by [`global.json`](../../../global.json) and the NuGet sources required for the project's pinned dependencies.

```sh
toolkit="$(pwd -P)"
artifacts="$(mktemp -d)"
dotnet test "$toolkit/tools/verify/shelf/ShelfReservations.Marrow.Tests.csproj" \
  "-p:ShelfTarget=$toolkit/tools/verify/reference/shelf" \
  "-p:MarrowCheckoutDir=$toolkit" --artifacts-path "$artifacts" --filter Profile=Pure
```

Expect two passing tests, including 200 seeded FsCheck transition cases. With the requisite NuGet packages already in the default local cache, add `"-p:RestoreSources=$HOME/.nuget/packages" -p:NuGetAudit=false` for an offline run. Build output stays in the selected scratch directory. Neither PostgreSQL nor Kiro is required for the pure run.

For all five tests, use the existing [isolated PostgreSQL helper](../shelf/postgres.py). With explicit authorization, a local Docker engine, the cached `postgres:18.6-alpine3.24` image, and a free dedicated loopback port, run its setup in a new owner-private directory. For example, from the toolkit root on POSIX:

```sh
umask 077
private="$(mktemp -d)"
private="$(cd "$private" && pwd -P)"
python3 -B tools/verify/shelf/postgres.py setup --state "$private/db" --port 55437 --approved
MARROW_STAGE10_DATABASE="$private/db/ready.json" \
  dotnet test "$toolkit/tools/verify/shelf/ShelfReservations.Marrow.Tests.csproj" \
  "-p:ShelfTarget=$toolkit/tools/verify/reference/shelf" \
  "-p:MarrowCheckoutDir=$toolkit" --artifacts-path "$artifacts"
python3 -B tools/verify/shelf/postgres.py remove --state "$private/db"
```

Use the removal command after failed tests too, once the ownership record exists. The database profile adds 12 generated histories and one finite cold-composition case. The full run also includes the original reducer test. [Property coverage](../../../docs/marrow-adopt/property-testing.md)

The source copy carries no historical specs or audit receipts. To exercise the registered verifier, use an externally located target, its own independently accepted plan or explicitly approved derivation, and owner-authorized inputs. Direct harness results provide test evidence. The registered verifier additionally binds the plan, target identity, exact inputs and independent review. [Verifier and hook commands](../../../docs/marrow-adopt/verification.md)
