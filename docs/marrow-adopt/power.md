# Marrow Power 0.1.0

The Power supplies reviewed Marrow contracts, history semantics, adapter patterns and temporal invariants through the eight read-only Intelligence tools. Its source lives in `powers/marrow`. The Agent Plugins v1.0.0 manifest uses the local package ID `marrow`, the MIT license, and activation terms specific to Marrow and temporal work. The `marrow-adoption` Skill bundles the existing adoption knowledge and points to the standalone workspace adoption Skill.

## Install from a local toolkit

Set `toolkit` to the canonical checkout path. Set `engine` to the canonical reviewed source root, or use the toolkit root if it contains the source. Use an owner-private directory outside both roots for `private`.

```sh
npm --prefix "$toolkit/tools/marrow-runtime-mcp" run prepare-local
python3 -B "$toolkit/tools/adopt/marrow_power.py" \
  --engine "$engine" --output "$private/Marrow Power"
kiro-cli powers install "$private/Marrow Power"
```

Use the preparation command if pinned packages are absent. Stage 09A reused the installed dependency tree. Materialization checks Node 20+, the pinned dependencies, shared files and current engine source fingerprints. It emits `plugin.json`, plugin-format `mcp.json`, the Power Skill, seven guidance documents and the canonical workspace Skill as a reference. Reference links within the guidance bundle remain relative. Repository-root links become local file URIs to the toolkit or engine. The MCP config uses a bare `node` command with individually bound absolute argument and environment values. The generated package shares the installed runtime, catalog and dependencies. Repeating materialization at the same destination returns `unchanged` for identical contents. For an update or relocated installation, materialize to a new destination and uninstall the existing Marrow Power before installing the replacement.

Kiro CLI 3.7.0 V3 copies the materialized files into its managed Power registry. Run `/powers` in interactive V3 to see the installed Power. The standalone executable exposes `install` and `uninstall`. Uninstall with `kiro-cli powers uninstall marrow`. Keep workspace registration when other Marrow workflows still need it.

The native probe used the installed Power in an external target with workspace registration removed. Kiro displayed the approval origin `power → marrow/marrow-intelligence/inspect_engine_contracts` and completed the public `ITimelineEngine` lookup. Selector presentation varies by surface. The native workflow profiles use the ordinary workspace MCP identifier and disable Power inheritance. See the [registration guide](registration.md) to install those workspace bindings. [Agent Plugins v1.0.0](https://agent-plugins.org/specification) · [Kiro Power authoring](https://kiro.dev/docs/powers/create/) · [Kiro installation](https://kiro.dev/docs/powers/installation/)

Native verification covers macOS with CLI 3.7.0 V3. Agent Plugins defines placeholder rules. The generated package uses literal local bindings with the verified native configuration, so startup is independent of the caller directory and placeholder support.
