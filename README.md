# The Sands of Time

**An open-source C#/.NET engine for recording history, returning to an exact past state and exploring alternative decisions — without changing the original.**

Built with **Kiro** for **Kiroween 2026 · Skeleton Crew**. Two complete applications demonstrate the same reusable engine: a competitive arcade game and a synthetic financial network.

**[Visit the Sands of Time website ↗](https://nightwing9-bit.github.io/sands-of-time-website/)**

[Run the applications](#run-either-application-with-kiro-cli) · [Ghost Lap](#ghost-lap) · [Revenant](#revenant) · [Integrate the engine](#sands-of-time-for-kiro) · [Built with Kiro](#built-with-kiro) · [Engineering evidence](#engineering-evidence) · [Repository structure](#repository-structure)

## The idea in 30 seconds

Imagine an application that can return to a particular moment, restore everything exactly as it was, make a different decision and compare what happens next. The original history remains available, no matter how many alternatives you explore.

**Sands of Time gives developers that functionality without having to build a history engine from scratch.**

```mermaid
flowchart LR
    A([Recorded past]) --> B((Restore a moment))
    B --> C[Original future]
    B --> D[New decisions]
    D --> E[Alternate future]
    C --> F[Compare outcomes]
    E --> F
    classDef past fill:#eee7d5,stroke:#9a7949,color:#372a17
    classDef original fill:#dbeafe,stroke:#487bb1,color:#163d64
    classDef alternate fill:#d7f1e7,stroke:#34866d,color:#174b3b
    class A,B past
    class C original
    class D,E alternate
```

| **[Ghost Lap](#ghost-lap)** | **[Revenant](#revenant)** |
| :--- | :--- |
| A real 2–4-player arcade arena with solo history, rewind and ghost challenges. | A six-bank financial operations application with fraud screening, ledger, audit and policy replay. |
| Return to a game tick, play differently and compete against your recorded self. | Return to a financial decision, apply another policy and compare its consequences. |
| [Game source](web/apps/ghost-lap/) | [Finance source](web/apps/revenant/) |

The two applications have different interfaces, data, rules and clocks. **Both use the same `ITimelineEngine` implementation.** Kiro makes that engine accessible to other developers as well.

---

## Run either application with Kiro CLI

**Powered by Kiro CLI** — no need to manually piece together the application stack, remember service ports or work through a long installation guide.

Install [Kiro CLI](https://kiro.dev/docs/getting-started/installation/), sign in and open your terminal. With Git available, copy this command:

```bash
git clone https://github.com/nightwing9-bit/the-sands-of-time.git && cd the-sands-of-time && kiro-cli chat
```

Already cloned the repository? Simply run `kiro-cli chat` from its root.

### Play Ghost Lap

Paste this single workflow command **inside Kiro**:

```text
/workflow run ghostlap-launch
```

Kiro prepares the real C# game services, verifies authoritative gameplay and opens the local game in your browser. Create a guest profile, start a solo run or invite friends into a multiplayer room.

### Explore Revenant

Paste this workflow command **inside Kiro**:

```text
/workflow run revenant-launch
```

Kiro builds and verifies the prepared financial experience, starts its local server and opens the application. The demo identity is prefilled; select **Sign in** and explore the six-bank network.

### What happens after you run the command?

```mermaid
flowchart TD
    A([Kiro CLI workflow]) --> B[Scout: discover your environment]
    B --> C[Provisioner: prepare dependencies]
    C --> D[Runtime: start or reuse services]
    D --> E[Sentinel: test the actual application]
    E --> F[Launcher: open the verified localhost URL]
    classDef kiro fill:#eae1ff,stroke:#8957c7,color:#38205d
    classDef done fill:#dcf3e7,stroke:#398466,color:#174b3b
    class A kiro
    class F done
```

Five specialized Kiro agents coordinate the launch. They inspect your machine, prepare the appropriate runtime, confirm service readiness and test the application before opening the browser. Compatible running services can be reused rather than rebuilt unnecessarily.

**The goal is a working application in minutes, not a collection of setup commands.** Recorded native launches completed in roughly 1.5–3.7 minutes for Ghost Lap and 4.8 minutes for Revenant on the tested environment.

[Launch workflow source](.kiro/workflows/) · [How launch works](docs/marrow-local/workflow.md) · [Platform and setup FAQ](#frequently-asked-questions)

---

## What exactly is Sands of Time?

Sands of Time is a **reusable deterministic history engine**, not a game framework, banking framework or visual timeline widget. It works with applications that have an authoritative state, ordered changes and rules that can reconstruct how their state evolves.

### What functionality can it provide to your application?

| Capability | What your application gains |
| :--- | :--- |
| **Record & checkpoint** | Capture ordered inputs or events and complete state checkpoints, rather than saving only the latest state. |
| **Restore** | Reconstruct a verified state at a precise historical position, including the information needed to continue from it. |
| **Replay** | Reproduce the recorded sequence using the original rules and versioned context. |
| **Fork & continue** | Create a separate child history from a selected moment and advance it using new decisions. |
| **Compare** | Inspect original and alternative states at aligned historical positions and calculate domain-specific outcome differences. |
| **Preserve & verify** | Maintain original identity, integrity evidence and independent child histories, rejecting invalid historical evidence. |

**You provide:** your application's state, commands or events, transition rules, ordering, versioned context and business invariants.

**Sands of Time provides:** the common recording, reconstruction, verification, branching and comparison machinery. It does not dictate your interface, business logic or interpretation of time.

The engine is written in strongly typed C#/.NET, supports PostgreSQL-backed histories and exposes typed results and errors. A checkpoint represents complete domain state, not a screenshot. A fork creates a new history, not an edit to the existing one.

*The engine was initially called Marrow; that name remains in internal source paths and executable workflow identifiers.*

[Explore the shared engine](src/Marrow.Timeline/) · [Engine contracts](docs/marrow-adopt/engine-contracts.md)

---

## Ghost Lap

**A 90-second competitive arcade game where you can replay a real solo run, return to an exact moment and play against your own past.**

Built with C#, ASP.NET Core, realtime transport, React and PixiJS. The game server controls movement, pickups, collisions, abilities, timing and scores.

### Multiplayer arena

Two to four players compete in a top-down arena, collecting candles and charging Soulfire. Once fully charged, a player can use Burst to affect nearby rivals. Private rooms, spectators, match results and rematches are part of the real multiplayer experience.

<p align="center">
  <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/gameplay_main.mp4"><img src="https://nightwing9-bit.github.io/sands-of-time-website/previews/gameplay_main.gif" alt="Ghost Lap multiplayer arena: four players collecting candles in a live 2–4-player match" width="100%"></a>
</p>
<p align="center"><sub>Silent preview · <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/gameplay_main.mp4">Watch the full recording</a></sub></p>

### Record a solo run

Play a complete 90-second round. The server verifies and saves the original in **My Histories**, including the authoritative state and recorded inputs. A full run contains 2,700 simulation ticks at 30 Hz.

<p align="center">
  <img src="https://nightwing9-bit.github.io/sands-of-time-website/media/solo.png" alt="Ghost Lap solo run recorded and saved in My Histories" width="100%">
</p>

### Rewind to a precise moment

Open a saved run and move the hourglass history dock to an earlier tick. Sands of Time restores the world, including player position, score, Soulfire, candle availability and timing state.

<p align="center">
  <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rewind.mp4"><img src="https://nightwing9-bit.github.io/sands-of-time-website/previews/rewind.gif" alt="Ghost Lap history dock rewinding a saved solo run to an earlier tick" width="100%"></a>
</p>
<p align="center"><sub>Silent preview · <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rewind.mp4">Watch the full recording</a></sub></p>

### Play against your own ghost

Choose **Fork here** to continue from that restored state. The arena switches to midnight blue and the original player appears as a cyan ghost, following the recorded path. It is your actual historical trace, not an AI opponent, and cannot collect your candles or alter the new world.

<p align="center">
  <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/ghost_race.mp4"><img src="https://nightwing9-bit.github.io/sands-of-time-website/previews/ghost_race.gif" alt="Ghost Lap fork in the midnight-blue arena, racing the cyan ghost of the original run" width="100%"></a>
</p>
<p align="center"><sub>Silent preview · <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/ghost_race.mp4">Watch the full recording</a></sub></p>

### Compare and save both outcomes

The game compares original and current scores at the same tick. At the end, the server verifies the new result and displays the score difference. Both histories remain available for later replay and comparison.

<p align="center">
  <img src="https://nightwing9-bit.github.io/sands-of-time-website/media/compare12.png" alt="Ghost Lap results comparing the original and forked run scores" width="100%">
</p>

**Source:** [Frontend](web/apps/ghost-lap/) · [C# game domain](src/GhostLap/) · [Game contracts](src/GhostLap.Contracts/) · [Realtime host](src/Hosts.Realtime/)

[Run Ghost Lap with Kiro CLI](#play-ghost-lap)

---

## Revenant

**A synthetic financial operations and decision-analysis application that explores what would happen if a different screening policy were applied to the same recorded payment history.**

Six banks exchange payments. Some transfers are flagged for review. A different fraud policy could prevent more fraud, but might also delay legitimate payments or place pressure on bank liquidity. Revenant makes those trade-offs visible.

### Investigate a six-bank payment network

The **Control Tower** shows interbank transfers, bank positions, payment activity and alerts. Follow a suspicious circular payment route through Meridian, Oster and Corvane and inspect the associated financial activity.

<p align="center">
  <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rev1.mp4"><img src="https://nightwing9-bit.github.io/sands-of-time-website/previews/rev1.gif" alt="Revenant Control Tower showing payments across the six-bank network and a suspicious circular route" width="100%"></a>
</p>
<p align="center"><sub>Silent preview · <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rev1.mp4">Watch the full recording</a></sub></p>

### Rewind and test another screening policy

Open **Rewind**, select a moment such as 09:00, choose **Fork here** and press **Test New Policy**. The original policy and alternative policy are presented as separate trajectories. Compare fraud prevented, false-positive cost, legitimate payments delayed and net financial effect.

<p align="center">
  <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rev2.mp4"><img src="https://nightwing9-bit.github.io/sands-of-time-website/previews/rev2.gif" alt="Revenant Rewind forking at 09:00 and comparing the original policy with an alternative screening policy" width="100%"></a>
</p>
<p align="center"><sub>Silent preview · <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rev2.mp4">Watch the full recording</a></sub></p>

### Review a flagged payment

The **Held Queue** exposes payment routes, risk scores, screening reasons, evidence and approval requirements. Inspect a flagged transfer and understand how a review decision fits into the payment lifecycle.

<p align="center">
  <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rev3.mp4"><img src="https://nightwing9-bit.github.io/sands-of-time-website/previews/rev3.gif" alt="Revenant Held Queue reviewing a flagged payment with risk score, evidence and approval requirements" width="100%"></a>
</p>
<p align="center"><sub>Silent preview · <a href="https://nightwing9-bit.github.io/sands-of-time-website/media/rev3.mp4">Watch the full recording</a></sub></p>

### Inspect liquidity and audit history

The **Liquidity Fan** shows availability and potential pressure against a minimum liquidity threshold. **Audit** exposes event records, evidence and original-versus-alternative provenance. The real backend separately verifies ledger and journal integrity.

<p align="center">
  <img src="https://nightwing9-bit.github.io/sands-of-time-website/media/rev4.png" alt="Revenant Liquidity Fan showing available liquidity against the minimum threshold" width="100%">
</p>

### What has been implemented behind the interface?

- **Financial correctness:** PostgreSQL-backed double-entry accounting, exact money amounts, payment lifecycle, reservations, idempotency and transactional state changes.
- **Security and review:** authenticated staff roles, MFA, versioned cases and multi-person approval controls.
- **Machine learning:** pinned ML.NET FastTree fraud classification and SSA-based transaction-velocity anomaly detection.
- **Historical policy replay:** an isolated Worker applies an alternative policy to recorded synthetic facts, keeping the original ledger and history intact.
- **Audit and provenance:** distinct source and child identities, policy/model versioning and record/state integrity checks.

The Kiro quick-start opens the polished **prepared browser scenario**, which illustrates the full product journey with deterministic fixtures. The separate C# backend implements the actual financial and ML workflows and has executable integration tests. All financial data is synthetic.

<details>
<summary><strong>Machine learning and financial replay evidence</strong></summary>

| Component | Implementation and evidence |
| :--- | :--- |
| Fraud classification | ML.NET FastTree, pinned model artifact and feature schema; approximately **0.838 ROC-AUC** and **0.635 average precision** on prior held-out synthetic data. |
| Velocity anomaly detection | ML.NET SSA anomaly/spike path, used as advisory screening evidence. |
| Native runtime | Linux x64 model load, inference and Worker health verified against **7 scoring references**. |
| Liquidity | An explicitly limited eight-point persistence baseline in the backend; the prepared visual fan is illustrative. |
| Policy comparison | Actual isolated v7-to-v8 replay, with a recorded backend scenario producing **+$1,496** net financial effect under its synthetic inputs and cost policy. |

The prepared browser demo presents a different curated scenario, including a **+$1,923,487** net effect. Its amounts and model-stage animations are illustrative, not live model execution or externally validated financial forecasts. The backend result above comes from a separate executed test scenario.

</details>

**Source:** [Frontend](web/apps/revenant/) · [C# finance domain](src/Revenant/) · [Finance contracts](src/Revenant.Contracts/) · [Worker host](src/Hosts.Worker/)

[Run Revenant with Kiro CLI](#explore-revenant)

---

## How do both applications use the same engine?

This is the central technical achievement of the Skeleton Crew submission. Ghost Lap and Revenant are not variations of the same frontend. Their independent C# domains use the same strongly typed history implementation while providing entirely different business rules.

```mermaid
flowchart TD
    subgraph Apps[Two independent applications]
        G["Ghost Lap<br/>Arena, scoring, game inputs"]
        R["Revenant<br/>Ledger, screening, policy"]
    end
    G --> GA["Game adapter<br/>30 Hz ticks"]
    R --> RA["Finance adapter<br/>Ordered business events"]
    GA --> T["Sands of Time<br/>Shared ITimelineEngine"]
    RA --> T
    T --> K[Kernel: typed primitives]
    I[Infrastructure: persistence and composition] --> T
    I --> P[(PostgreSQL)]
    classDef game fill:#dcecff,stroke:#5a88bf,color:#15395d
    classDef finance fill:#d8efe6,stroke:#418f78,color:#17483c
    classDef core fill:#f5e8ce,stroke:#a37b40,color:#4b351a
    class G,GA game
    class R,RA finance
    class T,K,I core
```

| Shared operation | Ghost Lap | Revenant |
| :--- | :--- | :--- |
| Record | Player inputs and complete world evolution | Payment observations and financial events |
| Checkpoint | Every 60 positions in the game recorder | Every 32 positions in the observed-finance path |
| Restore | Exact historical tick | Ordered financial event boundary |
| Fork | New player inputs | Alternative screening policy |
| Compare | Scores and world state at aligned ticks | Financial and operational consequences |
| Preserve | Original verified game history | Source history and authoritative ledger |

### Structure of the reusable skeleton

| Shared project | Responsibility |
| :--- | :--- |
| [`Marrow.Kernel`](src/Marrow.Kernel/) | Dependency-free typed primitives, canonical encoding helpers, result and error foundations. |
| [`Marrow.Timeline`](src/Marrow.Timeline/) | Generic engine, history identity, state and input contracts, reconstruction, replay, fork and aligned comparison. |
| [`Marrow.Infrastructure`](src/Marrow.Infrastructure/) | Actual engine composition, PostgreSQL persistence and shared integration infrastructure. |
| [`web/packages/contracts`](web/packages/contracts/) | Typed browser boundary contracts shared by both applications. |
| [`web/packages/timeline-ui`](web/packages/timeline-ui/) | Reusable timeline UI package used in documented integration and test paths. Each main product has its own tailored history controls. |

The public engine interface is `ITimelineEngine<TState, TInput, TContext>`. Its core operations include `CreateSourceAsync`, `AppendAsync`, `CompleteAsync`, `RestoreAsync`, `ReplayAsync`, `ForkAsync` and `CompareAlignedAsync`.

<details>
<summary><strong>Inspect the actual C# API and the two domain adapters</strong></summary>

```csharp
Task<Result<VerifiedState<TState>, TimelineError>> RestoreAsync(
    TimelineId history, long position, CancellationToken ct);

Task<Result<TimelineId, TimelineError>> ForkAsync(
    TimelineId source, long forkPosition, string operationKey,
    TContext pinnedBranchContext, CancellationToken ct);

Task<Result<IReadOnlyList<AlignedState<TState>>, TimelineError>> CompareAlignedAsync(
    TimelineId source, TimelineId alternative, IReadOnlyList<long> positions,
    CancellationToken ct);
```

These are actual method signatures from the [shared engine declaration](src/Marrow.Timeline/TimelineEngine.cs), not pseudocode.

- **Ghost Lap:** [`TickRecorder.cs`](src/GhostLap/Solo/TickRecorder.cs) records authoritative ticks; [`SoloBranches.cs`](src/GhostLap/Solo/SoloBranches.cs) restores, forks and retrieves aligned states.
- **Revenant:** [`ObservedFinanceV4.cs`](src/Revenant/Timeline/ObservedFinanceV4.cs) and [`V4ReplayWorker.cs`](src/Revenant/Counterfactual/V4ReplayWorker.cs) use the shared engine to construct and verify a separate financial continuation.

The engine's dependency direction keeps the game and finance domains independent. A game tick and a business event do not need to share a clock, data model or transition function.

</details>

---

## Where else could you use Sands of Time?

Any application with a meaningful sequence of state changes can potentially benefit from the same pattern. These are ten examples of integrations a developer could build with their own domain adapters:

| Application domain | A decision you could revisit |
| :--- | :--- |
| **Logistics** | Reroute deliveries after a disruption and compare arrival times. |
| **Warehouse inventory** | Change a stock reservation and inspect its effect on later orders. |
| **Manufacturing** | Test a different production schedule following a machine breakdown. |
| **Energy dispatch** | Compare different production and storage decisions under the same demand. |
| **Transit operations** | Reconsider a transfer or timetable strategy following a delay. |
| **Hospital resource planning** | Compare staffing and bed allocation in a planning simulation. |
| **Sports tactics** | Revisit a tactical decision with a different formation in a simulation. |
| **Robotics simulation** | Restore a robot's simulated state and test another control sequence. |
| **Traffic planning** | Explore alternate signal policies from the same congestion scenario. |
| **Supply chains** | Change sourcing or allocation decisions after a supplier disruption. |

These are potential uses of the open-source engine, not additional shipped applications.

---

## Sands of Time for Kiro

### Can you integrate Sands of Time into your own application?

If the answer to these questions is yes, the engine is worth exploring:

- Does your application change state over time?
- Would returning to an earlier decision be useful?
- Would comparing different outcomes improve testing, analysis or the user experience?

**You do not need to work out the integration architecture alone.** Sands of Time for Kiro provides native workflows, a reusable Power, engine-specific knowledge and executable verification that adapt to your existing project.

### 1. Register your project

Use the [Power installation](docs/marrow-adopt/power.md) and [project registration](docs/marrow-adopt/registration.md) guides to prepare one shared toolkit installation and register your application. Registration adds the relevant Kiro capabilities while preserving your existing configuration. Open Kiro CLI in the registered application's own directory.

### 2. Generate a personalized integration specification

Inside Kiro, run:

```text
/workflow run marrow-adopt
```

Describe what you want your application to record, restore or compare. Kiro examines your actual code and designs the appropriate integration rather than imposing a generic template.

```mermaid
flowchart TD
    A["Application Cartographer<br/>Inspect your source and state"] --> B["Architect<br/>Choose an integration boundary"]
    B --> C["Domain Adapter Designer<br/>Define state, events and rules"]
    C --> D["Spec Composer<br/>Generate native Kiro specs"]
    D --> E["Temporal Auditor<br/>Independently review the plan"]
    E --> F[Reviewed integration specification]
    classDef kiro fill:#eae1ff,stroke:#8957c7,color:#38205d
    classDef done fill:#d8efe6,stroke:#418f78,color:#17483c
    class A,B,C,D,E kiro
    class F done
```

Kiro generates four concrete artifacts:

| File | Purpose |
| :--- | :--- |
| `requirements.md` | What your integration needs to accomplish. |
| `design.md` | Architecture, state ownership, persistence and temporal behavior. |
| `tasks.md` | Native, actionable implementation tasks with traceable requirements. |
| `integration-blueprint.md` | Integration-specific source evidence and decisions for subsequent implementation. |

An independent auditor reviews the specification against the actual engine contracts. You receive a plan tailored to your codebase and its domain rules, including where you need new work and where the existing engine can be reused.

### 3. Implement the reviewed tasks

Compatible .NET applications can reference the actual engine projects and implement typed adapters. Applications in Python, JavaScript or other languages can integrate through a designed .NET service boundary and suitable event capture. The Kiro specification explains which approach fits your existing architecture.

### 4. Verify the integration

Inside the registered project, run:

```text
/workflow run marrow-verify
```

Kiro identifies relevant invariants and runs applicable trusted tests. Verification checks whether reconstruction is deterministic, checkpoints agree with history, forks preserve the original and alternative histories remain independent. The workflow reviews actual executable evidence rather than treating a generated success message as proof.

### Has adoption been tested outside the two main applications?

| Target application | Recorded outcome |
| :--- | :--- |
| **C# Shelf Reservations** | 14 native spec tasks; independent audit passed. A real reference integration exercises record, restore, replay, sibling forks, comparison and persistence. |
| **Python TaskBoard** | 12 native spec tasks; independent audit passed. A personalized design preserves SQLite authority and proposes a transactional capture boundary and .NET service. This is an accepted plan, not a completed integration. |
| **Ordered Counter** | Portable registration and native adoption exercised in an external Python workspace with existing Kiro configuration and a path containing spaces. |

The Shelf reference also proves that verification can catch real defects: a deliberate two-unit reservation changed to one unit caused three tests to fail; restoring the adapter made all five tests pass again.

[Adoption workflow](docs/marrow-adopt/workflow.md) · [Integration patterns](docs/marrow-adopt/integration-patterns.md) · [Verification guide](docs/marrow-adopt/verification.md) · [Installable Power](powers/marrow/)

---

## Built with Kiro

**Kiro is both the tool used to build the project and the interface through which others can launch, adopt and verify it.** The development and orchestration resources are retained in the integrated project distribution.

| **13** specifications | **11** steering documents | **11** hook definitions | **10** custom agents |
| :---: | :---: | :---: | :---: |
| Foundation and both apps | Persistent engineering context | Event-driven engineering checks | Launch and adoption specialists |

| **4** native workflows | **4** workspace Skills | **4** MCP integrations | **1** installable Power |
| :---: | :---: | :---: | :---: |
| Launch, adopt and verify | Named reusable capabilities | Runtime and engine intelligence | Portable developer integration |

### How each Kiro capability is used

| Kiro capability | Role in the project |
| :--- | :--- |
| [Specifications](.kiro/specs/) | 13 structured specifications retain requirements, design and tasks across the foundation and both application domains. |
| [Steering](.kiro/steering/) | 11 documents guide architectural boundaries, determinism, game authority, financial integrity, launch and integration decisions. |
| [Agents](.kiro/agents/) | Five specialized launch agents and five adoption/verification agents exchange structured evidence and review one another's outputs. |
| [Workflows](.kiro/workflows/) | Four native recipes coordinate launch of each application, personalized adoption and integration verification. |
| [Hooks](.kiro/hooks/) | 11 logical definitions (including scoped agent hooks) cover environment discovery, preflight, dependencies, readiness, guarded opening, contract changes, temporal invariants and spec-task checks (including preserved baseline definitions). |
| [Skills](.kiro/skills/) | Four named workspace Skills package the same launch, adoption and verification engineering contracts. |
| [MCP](.kiro/settings/mcp.json) | Two custom MCP servers plus official Playwright and Context7 integrations connect Kiro to actual runtime, source knowledge, browser inspection and framework documentation. |
| [Power](powers/marrow/) | A locally installable native Power packages reusable engine knowledge and Intelligence access for other registered projects. |

### Four native workflows

| Workflow command (inside Kiro) | What it delivers |
| :--- | :--- |
| `/workflow run ghostlap-launch` | A verified, running Ghost Lap game opened locally. |
| `/workflow run revenant-launch` | A verified, running Revenant prepared experience opened locally. |
| `/workflow run marrow-adopt` | A personalized, independently reviewed native integration specification. |
| `/workflow run marrow-verify` | Executable integration checks and an evidence-based verification result. |

### Custom MCP: Runtime and Intelligence

Two project-specific MCP implementations expose **16 source- and runtime-grounded tools** — eight each — to Kiro. The Runtime server reports real service identity, readiness and authorized URLs. The Intelligence server resolves actual engine capabilities, typed contracts, integration requirements and temporal invariants. All 16 tools were exercised through native Kiro.

Microsoft Playwright MCP independently inspects real browser behavior; Context7 provides framework documentation for architecture decisions. Deterministic scripts, scoped permissions and current-run receipts ensure the workflows cannot legitimately mark a failed functional check as a successful launch.

[Explore all Kiro resources](.kiro/) · [Runtime MCP](docs/marrow-local/mcp.md) · [Intelligence MCP](docs/marrow-adopt/intelligence-mcp.md)

---

## Engineering evidence

The game, finance backend, shared engine and Kiro toolkit are backed by executable tests. The figures below bring their recorded verification evidence together.

| Verification area | Recorded result |
| :--- | ---: |
| .NET solution unit tests | **576 passed** |
| PostgreSQL integration tests | **203 passed** |
| Playwright browser end-to-end tests | **53 passed** |
| Kiro toolkit consolidated regression suite | **131 passed** |
| Ghost Lap frontend tests | **133 passed** |
| Shared browser contract tests | **56 passed** |
| Shared timeline UI tests | **17 passed** |
| Architecture tests | **11 passed** |
| Targeted determinism and multiplayer tests | **18 passed** |
| Load-instrumentation tests | **7 passed** |
| Reference integration C# tests | **5 passed** |
| FsCheck generated pure cases | **200 verified** |
| PostgreSQL-backed generated histories | **12 verified** |
| Native ML.NET scoring references | **7 verified** |
| Standard GitHub Actions jobs | **7/7 passed** |

**Zero warnings and zero errors** in the recorded .NET Release build. The consolidated toolkit regression batch recorded zero failures and zero skips. The public application CI run also validated production frontend builds, strict TypeScript, shared contracts, native Linux ML.NET execution and architecture boundaries.

These counts describe their respective recorded suites and generated cases; some overlap, and conditional skips exist. The linked CI run covers the integrated applications; the toolkit and reference verification results were recorded separately.

[Inspect the public GitHub Actions run](https://github.com/nightwing9-bit/the-sands-of-time/actions/runs/45215858378) · [Test source](tests/) · [Verification tooling](tools/verify/) · [CI configuration](.github/workflows/ci.yml)

**What the tests establish:** authoritative multiplayer and solo gameplay, exact historical restoration, independent branches, original preservation, balanced financial effects, approval authorization, isolated policy replay, pinned model execution and reusable engine integration.

---

## Repository structure

### Skeleton Crew: two separate application folders

The submission contains **two independently structured applications**, each with its own frontend entry point, package configuration, components and C# domain. Both use the shared engine rather than duplicating it.

- **Application 1 — Ghost Lap:** [`web/apps/ghost-lap/`](web/apps/ghost-lap/) and [`src/GhostLap/`](src/GhostLap/)
- **Application 2 — Revenant:** [`web/apps/revenant/`](web/apps/revenant/) and [`src/Revenant/`](src/Revenant/)

The following is the main source layout of the integrated toolkit distribution, omitting incidental files.

```text
the-sands-of-time/
├── .kiro/
│   ├── specs/                  # 13 structured specifications
│   ├── steering/               # Persistent project guidance
│   ├── hooks/                  # Event-driven engineering checks
│   ├── agents/                 # 10 specialized agents
│   ├── workflows/              # 4 native workflow recipes
│   ├── skills/                 # 4 workspace Skills
│   └── settings/               # MCP configuration
├── src/
│   ├── Marrow.Kernel/          # Shared typed primitives
│   ├── Marrow.Timeline/        # Shared history engine
│   ├── Marrow.Infrastructure/  # Shared persistence and composition
│   ├── GhostLap/               # Application 1: game domain
│   ├── GhostLap.Contracts/
│   ├── Revenant/               # Application 2: financial domain
│   ├── Revenant.Contracts/
│   ├── Hosts.Api/              # HTTP API and authentication
│   ├── Hosts.Realtime/         # Authoritative multiplayer and solo history
│   └── Hosts.Worker/           # Background finance and isolated replay
├── web/
│   ├── apps/
│   │   ├── ghost-lap/          # APPLICATION 1: React + PixiJS
│   │   └── revenant/           # APPLICATION 2: React finance interface
│   └── packages/
│       ├── contracts/          # Shared browser contracts
│       └── timeline-ui/        # Reusable timeline UI
├── tools/
│   ├── bootstrap/              # Local runtime discovery and launch
│   ├── marrow-runtime-mcp/     # Runtime and Intelligence servers
│   ├── adopt/                  # Power, registration and spec tooling
│   └── verify/                 # Executable verification and evidence
├── powers/
│   └── marrow/                 # Installable Kiro Power source
├── tests/                      # Domain, integration, architecture and E2E
├── deploy/                     # Docker and local service configuration
├── scripts/                    # Database and engineering checks
├── docs/                       # Architecture, runtime and adoption guides
├── .github/workflows/          # Continuous integration
├── .env.example
├── TheSandsOfTime.slnx
├── global.json
├── LICENSE
└── README.md
```

### Technology stack

| Layer | Technologies |
| :--- | :--- |
| Shared engine and domains | C# 14, .NET 10, ASP.NET Core |
| Persistence and services | EF Core, Npgsql, PostgreSQL, Redis, realtime hub transport, Docker Compose |
| Browser applications | React 19, TypeScript, Vite, PixiJS 8 (Ghost Lap) |
| Finance intelligence | ML.NET FastTree and SSA |
| Verification | xUnit, FsCheck, Playwright, Python/Node regression suites, GitHub Actions |
| Developer experience | Kiro V3 CLI, agents, workflows, steering, hooks, Skills, MCP and Power; Python, Bash and PowerShell orchestration |

### Technical entry points

| If you want to understand… | Start here |
| :--- | :--- |
| Core history contracts and architecture | [Engine contracts](docs/marrow-adopt/engine-contracts.md) · [History model](docs/marrow-adopt/history-model.md) |
| Local runtime and service ownership | [Runtime architecture](docs/marrow-local/runtime.md) · [Launch commands](docs/marrow-local/commands.md) |
| Portable adoption | [Registration](docs/marrow-adopt/registration.md) · [Power](docs/marrow-adopt/power.md) |
| Verification and properties | [Invariants](docs/marrow-adopt/invariants.md) · [Property testing](docs/marrow-adopt/property-testing.md) |
| Original service setup and local development | [Compose setup](deploy/compose/README.md) · [CI workflow](.github/workflows/ci.yml) |

<details>
<summary><strong>Developer build and test commands</strong></summary>

From the repository root, using the SDK specified by [`global.json`](global.json):

```bash
dotnet build TheSandsOfTime.slnx
dotnet test tests/Architecture/Architecture.Tests.csproj
```

From `web/`, with a supported Node.js version:

```bash
npm ci
npm run typecheck
npm run build
npm run build:demo -w @sands/revenant
npm run check:bundles
```

For service-backed development and database-dependent tests, follow the [Compose setup](deploy/compose/README.md) and [CI configuration](.github/workflows/ci.yml). Keep local `.env` secrets private. The native finance ML.NET verification environment is Linux x64.

</details>

---

## Frequently asked questions

<details>
<summary><strong>1. Is Sands of Time a game or banking framework?</strong></summary>

Neither. It is a generic deterministic history engine. Ghost Lap and Revenant demonstrate how the same underlying implementation works with unrelated domain rules, data and time models.

</details>

<details>
<summary><strong>2. Does rewinding change or delete the original history?</strong></summary>

No. Restoring reconstructs a previous state. Forking creates a distinct child identity that can evolve independently. The original remains intact and available for replay and comparison.

</details>

<details>
<summary><strong>3. Is Ghost Lap's ghost an AI opponent?</strong></summary>

No. It is the recorded trace of your actual original run. It follows its historical path and does not collide with the new player or consume resources in the alternate world.

</details>

<details>
<summary><strong>4. Can I rewind a multiplayer game?</strong></summary>

Ghost Lap has genuine server-authoritative 2–4-player multiplayer. The complete history, exact rewind and fork experience currently uses recorded solo originals.

</details>

<details>
<summary><strong>5. Is Revenant a real backend or just a frontend?</strong></summary>

Revenant has a real C# financial backend with PostgreSQL accounting, ML.NET screening, authenticated review and isolated policy replay. The quick-start launches the prepared browser scenario so you can experience the full interface without setting up the financial infrastructure. Its displayed results are curated synthetic values; the separate backend tests execute actual policy comparisons.

</details>

<details>
<summary><strong>6. Why do the applications run locally?</strong></summary>

Ghost Lap relies on authoritative C# services, persistent game histories and realtime communication. Revenant's service-backed version also has financial persistence and a native ML environment. Kiro orchestrates these local testing experiences and discovers the correct browser URL rather than requiring a publicly deployed application stack. Local services can continue running after Kiro exits.

</details>

<details>
<summary><strong>7. Do judges need application login credentials or paid AI access?</strong></summary>

The Ghost Lap guest flow and Revenant prepared demo do not require private application credentials. Kiro's native workflows use an authenticated Kiro CLI session and may consume credits. The applications themselves are free to test; an independent deterministic launch route is documented below for visitors who prefer not to use an AI workflow.

</details>

<details>
<summary><strong>8. Can I integrate the engine with a language other than C#?</strong></summary>

Yes. Compatible .NET projects can directly reference the engine source. Other languages can use a designed .NET service integration and their own event-capture boundary; the toolkit does not claim to ship a native binding for every language. The adoption workflow tailors the design to the actual project.

</details>

<details>
<summary><strong>9. What if my application doesn't record history yet?</strong></summary>

Kiro can design a consistent starting snapshot, authoritative event capture and an ordering strategy for your application. History becomes reconstructible from that cutover forward; missing historical states cannot be recovered simply from today's database values.

</details>

<details>
<summary><strong>10. How do I know the integration preserves history correctly?</strong></summary>

The verification workflow maps the integration to source-defined invariants and executes applicable trusted checks. The Shelf Reservations reference uses an independent expected-state oracle, FsCheck-generated cases, real PostgreSQL-backed histories and deliberate defect detection. Evidence distinguishes reviewed plans from verified implementations.

</details>

<details>
<summary><strong>11. What if I am setting up Kiro or the applications for the first time?</strong></summary>

Use the [platform guide](docs/marrow-local/platforms.md). The launcher has macOS, Linux and PowerShell 7 paths; recorded native workflow executions were on macOS arm64, with additional platform fixtures. Depending on the selected runtime, setup may need Git, Node.js, Python, Docker/Compose, adequate storage and installation or tool approvals. Kiro discovers the relevant environment and guides preparation. Cold installs can take longer than the recorded launch sessions. For an older shell without `&&` support, execute the clone, change-directory and `kiro-cli chat` commands separately. Full authenticated finance operation needs its documented staff context and isolated worker setup; the prepared experience avoids those requirements.

</details>

<details>
<summary><strong>12. Can I test without running an AI workflow?</strong></summary>

Yes. The same deterministic local tooling is available through the [launch command reference](docs/marrow-local/commands.md). See the [Compose setup](deploy/compose/README.md) for direct full-stack development. For the prepared Revenant experience, with Git and Node.js 22.18+ or compatible 24.x, run `npm ci` and `npm run dev:demo -w @sands/revenant` from `web/`, then open `http://127.0.0.1:5173/?view=r8&demo=1`. No private credentials or AI calls are needed for that demo.

</details>

---

## License

The Sands of Time is open source under the [MIT License](LICENSE). You are welcome to inspect, reuse and extend the engine and its reference integrations. All banking scenarios and data in Revenant are synthetic.

Built with Kiro for **Kiroween 2026 — Skeleton Crew**.
