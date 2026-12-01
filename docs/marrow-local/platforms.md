# Platform preparation

Start with the shell supplied by the machine. Host discovery runs before Python or Node is installed.

```bash
tools/bootstrap/marrow-local.sh host-check revenant
tools/bootstrap/marrow-local.sh host-prepare revenant python
tools/bootstrap/marrow-local.sh host-prepare revenant python --allow-install
```

```powershell
./tools/bootstrap/MarrowLocal.ps1 host-check revenant
./tools/bootstrap/MarrowLocal.ps1 host-prepare revenant python
./tools/bootstrap/MarrowLocal.ps1 host-prepare revenant python --allow-install
```

Choose `ghostlap` for Ghost Lap. The known components are `python`, `node`, `browser`, `mcp`, and `docker` for Ghost Lap. Preparation probes the existing component first. A missing component reports its method, next action and completion evidence. Rerun the same command after interruption, installer approval or PATH refresh. A verified component is reused. Normal Kiro permissions still govern each installation. Running `host-check` reports system browser candidates. Final browser selection also checks installed Playwright Chromium and the configured `MARROW_BROWSER_EXECUTABLE`.

| Component | Required by |
|---|---|
| Git and authenticated Kiro CLI V3 | Native Kiro orchestration and Skills |
| Python 3.10+ | Shared launch operations, lifecycle and host inspection beyond the initial shell check |
| Node and npm | Pinned local MCP packages and isolated browser verification. Node 24 LTS is the supported installation line. Node 22.18+ in the 22 line also supports the existing Revenant build. |
| Installed Chromium, Chrome or Edge | Isolated functional browser verification |
| Local Docker Linux engine and Compose | Ghost Lap runtime readiness or fresh provisioning. The selected runtime probes the actual local daemon, ownership and application contracts. |
| Graphical session and OS opener | Automatic opening. Verification can run headlessly. |
| .NET SDK and application development tools | Optional for development. Containerized Ghost Lap and prepared Revenant do not use host .NET. |

| Platform | Implemented preparation | Stage 06 validation |
|---|---|---|
| macOS Apple Silicon | Architecture-specific Node archive. Optional existing Homebrew for Python, Chrome and Docker Desktop, or official installers. | Native Bash discovery and reuse, browser, owned runtime and both launch paths. No missing dependency installer run. |
| macOS Intel | Intel Node archive and corresponding official installers or available Homebrew. | Bash selection fixtures. Native Intel unverified. |
| Windows x64/ARM64 | PowerShell 7 discovery, Python interpreter resolution, exact Winget package IDs, direct Windows npm argument handling and official manual fallback. | Argument and hook fixtures using Windows-style selections and paths containing spaces. PowerShell runtime/parser unavailable on the owner Mac. Native Windows unverified. |
| Linux x64/ARM64 | Bash discovery, official Node archive, Python through the configured apt or dnf repositories, and manual official Docker Engine/Compose or browser setup. | Bash Linux fixtures including missing interpreters, permission, failed installation and resume. Native Linux unverified. |

On supported POSIX platforms `host-prepare APP node --allow-install` installs the checksum-pinned official Node archive in user-owned toolkit storage when the required archive tools are present. It leaves the shell configuration unchanged. Add the printed `bin` directory to PATH before starting Kiro. The archive transaction requires 256 MiB of free user-state storage. If an installer is unavailable, use its official platform-specific path. Windows installers may require UAC, Winget source or package acceptance, a reopened shell or a restart. Docker Desktop requires first-run setup, and Windows may require virtualization. Linux Docker requires a supported distribution repository and access to the local daemon. Complete those OS steps before resuming. [Node.js release checksums](https://nodejs.org/en/blog/release/v24.21.0) · [Official Python downloads](https://www.python.org/downloads/) · [Winget install](https://learn.microsoft.com/en-us/windows/package-manager/winget/install) · [Docker Engine installation](https://docs.docker.com/engine/install/)

Pinned MCP preparation uses the existing lockfile and rechecks installed versions. An incomplete package transaction can be repeated with the same command. A missing toolkit package tree requires 128 MiB of free checkout space when prepared through the launch helper. Prepared Revenant uses its own static build checks and storage floor. Fresh Ghost Lap builds retain the existing 12 GiB minimum and remain deferred on the owner Mac. The Linux and Windows platform rows describe implemented paths and fixture coverage. Clean-machine installation and acceptance still require native execution.
