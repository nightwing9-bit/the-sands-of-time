# Revenant prepared launch

Run `/workflow run revenant-launch` in Kiro CLI V3. Use `/revenant-launch` to execute the guarded operations directly as a named Skill. Both require affirmative permission to serve and exercise a local prepared runtime.

The existing Revenant `build:demo` recipe type-checks the application and builds Vite in `revenant-demo` mode. That mode sets `REVENANT_DEMO` and uses `base: "./"`. The toolkit checks `web/apps/revenant/dist-demo` for a compatible production bundle, or runs the same TypeScript and Vite build with an output directory in private toolkit state. The fallback reuses installed dependencies that match the existing application lockfile. A prepared bundle uses the synthetic in-browser transport and requires no finance service or real account.

Prepared build files stay outside Git. Normally resolve dependencies under `web/node_modules`. An explicitly supplied `MARROW_REVENANT_BUILD` must have the layout `<web-root>/apps/revenant/dist-demo` and match the candidate's relevant source inputs. An owner-local `MARROW_REVENANT_NODE_MODULES` can point to a compatible installed dependency tree on POSIX. The build uses a private source staging tree for that override and leaves the external dependency tree untouched. Node must match the existing web package engines, currently Node 22.18+ in the 22 line or Node 24. The launcher does not install the web workspace. It reports missing build dependencies and needs 256 MiB of free private-state space for the targeted build or 16 MiB if copying compatible output. Warm reuse adds neither requirement.

The detached Python server binds only to IPv4 loopback. The preferred URL is `http://127.0.0.1:5281/?view=r8&demo=1`. If the port is occupied the OS chooses another. Use the returned URL. The server only returns the verified entry and asset allowlist, plus an ownership challenge response. The private registry records the selected port, process and per-instance challenge key. Cache reuse keeps the server identity stable. Lifecycle commands use cryptographic ownership proof and request graceful shutdown through a private file. The server acknowledges after closing the socket.

```bash
tools/bootstrap/marrow-local.sh revenant-runtime status --path prepared
tools/bootstrap/marrow-local.sh revenant-runtime stop --path prepared --allow-owned-lifecycle
tools/bootstrap/marrow-local.sh revenant-runtime restart --path prepared --allow-owned-lifecycle
```

On Windows use `./tools/bootstrap/MarrowLocal.ps1` with the same subcommands and arguments. A stopped server is started by the next authorized launch. Restart requires a currently identified owned server and does not reuse earlier launch verification. Borrowed static runtimes require an exact explicitly authorized IPv4 loopback URL with the prepared query and cannot be stopped or restarted by this toolkit.

The scoped Playwright MCP uses an installed Chromium-compatible browser in an isolated context, with a 1440 × 960 viewport for the prepared Control Tower. It checks the prepared sign-in affordance, uses the included synthetic account, opens Rewind, fixes the prepared 09:00 decision point and tests policy-v8. Acceptance checks the source-matched net effect of +$1,923,487, Held Queue, Liquidity Fan and the Audit scenario `s-0007`. Network evidence requires JavaScript, CSS and font requests to succeed on the bound static origin and refuses observed backend or other-origin requests. The wrapper closes the browser on success or failure. The opener independently requires current Revenant evidence for the same run, runtime and URL.

Context7 was consulted through Kiro for Vite 7. Its v7.3.5 sources confirmed that relative base preserves generated asset references and documented the external-output cleanup behavior. The toolkit preserves the app's relative base and supplies an explicit private, initially absent output directory without requesting an out-of-root cleanup. The installed build used Vite 7.3.8. [Vite 7 production guide](https://github.com/vitejs/vite/blob/v7.3.5/docs/guide/build.md) · [Vite 7 build options](https://github.com/vitejs/vite/blob/v7.3.5/docs/config/build-options.md)
