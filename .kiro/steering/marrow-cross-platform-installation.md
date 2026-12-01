---
inclusion: manual
---
# Marrow local installation

The Bash entry point `tools/bootstrap/marrow-local.sh` supports macOS and Linux. The PowerShell 7 entry point `tools/bootstrap/MarrowLocal.ps1` serves Windows. Both support interpreter-independent `host-check APPLICATION` and explicitly authorized `host-prepare APPLICATION COMPONENT --allow-install`. Use the shared Python 3.10+ bootstrap after the interpreter is available. Prepared Revenant uses a separate static route and does not require Docker. Discover Docker, its local Linux engine and Compose using the bootstrap. Report missing prerequisites and the platform installation action before retrying. Docker Desktop setup, Docker Engine installation, elevation and system restarts follow the developer's platform and approvals.

The Provisioner checks the pinned MCP package under `tools/marrow-runtime-mcp` and prepares it through `prepare-local` when required. Use an installed Chromium-compatible executable for isolated browser checks. Preserve the application's dependencies and the developer's existing browser profiles.

Fresh Ghost Lap provisioning requires the bootstrap storage floor and explicit consent. This stage exercises macOS reuse. Linux and native Windows workflow execution and clean-machine provisioning await acceptance.
