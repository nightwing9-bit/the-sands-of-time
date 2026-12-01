#!/usr/bin/env python3
"""Produce a local, installable Agent Plugins package from the shared toolkit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from marrow_adopt import Refusal, contents, require

TOOLKIT = Path(__file__).resolve().parents[2]
MCP_DIR = 'tools/marrow-runtime-mcp'
SCHEMA = 'https://agent-plugins.org/schemas/1.0.0/'
SERVER = 'marrow-intelligence'
VERSION = '0.1.0'
KNOWLEDGE = ('adoption-contract', 'engine-contracts', 'history-model', 'integration-patterns',
             'intelligence-mcp', 'invariants', 'workflow', 'verification', 'verification-contract', 'property-testing')
SKILL = '.kiro/skills/marrow-adopt/SKILL.md'
REPO_LINK = re.compile(r'(?<=\]\()\.\./\.\./([^\s)#]+)(#[^\s)]+)?(?=\))')
RUNTIME_FILES = ('launch.mjs', 'dependencies.mjs', 'package.json', 'package-lock.json',
                 'intelligence/server.mjs', 'intelligence/tools.mjs',
                 'intelligence/catalog-validation.mjs', 'intelligence/catalog/engine.json')


def encode(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()


def resolved(path, label):
    try:
        canonical = path.resolve(strict=True)
        require(canonical.is_dir(), f'{label} must be a directory.')
        return canonical
    except (RuntimeError, OSError):
        raise Refusal(f'{label} is unavailable.') from None


def read(toolkit, relative):
    try:
        path = toolkit / relative
        require(path.resolve(strict=True).is_relative_to(toolkit), f'Resource escapes toolkit: {relative}')
        return contents(path)
    except (RuntimeError, OSError):
        raise Refusal(f'Missing toolkit resource: {relative}') from None


def checked_node():
    node = shutil.which('node')
    require(node, 'Node.js 20 or newer is required.')
    result = subprocess.run([node, '--version'], capture_output=True, text=True, timeout=10)
    require(result.returncode == 0 and result.stdout.startswith('v')
            and result.stdout[1:].split('.')[0].isdigit()
            and int(result.stdout[1:].split('.')[0]) >= 20, 'Node.js 20 or newer is required.')
    return node


def validate_installation(toolkit, engine):
    for relative in (*[f'{MCP_DIR}/{name}' for name in RUNTIME_FILES], 'tools/adopt/marrow_adopt.py',
                     *[f'docs/marrow-adopt/{name}.md' for name in KNOWLEDGE]):
        read(toolkit, relative)
    node = checked_node()
    runtime = toolkit / MCP_DIR
    readiness = subprocess.run([node, '--input-type=module', '-e',
                                "const {missingPackages} = await import('./dependencies.mjs'); "
                                "console.log(JSON.stringify(missingPackages()));"],
                               cwd=runtime, capture_output=True, text=True, timeout=20)
    require(readiness.returncode == 0 and readiness.stdout.strip() == '[]',
            'Pinned MCP dependencies are missing or mismatched. Run prepare-local in the toolkit.')
    catalog = f'{MCP_DIR}/intelligence/catalog/engine.json'
    fingerprint = hashlib.sha256(read(toolkit, catalog)).hexdigest()
    check = subprocess.run([node, str(runtime / 'intelligence/catalog-validation.mjs')],
                           cwd=toolkit, env={**os.environ, 'MARROW_ENGINE_ROOT': str(engine)},
                           capture_output=True, text=True, timeout=20)
    try:
        result = json.loads(check.stdout)
    except ValueError:
        result = {}
    require(check.returncode == 0 and result.get('code') == 'OK',
            f"Engine catalog validation failed ({result.get('code', 'CATALOG_VALIDATOR_FAILED')}).")
    require(hashlib.sha256(read(toolkit, catalog)).hexdigest() == fingerprint,
            'Engine catalog changed during validation.')
    return fingerprint


def server_binding(toolkit, engine):
    return {'command': 'node', 'args': [str(toolkit / MCP_DIR / 'launch.mjs'), 'intelligence'],
            'env': {'MARROW_ENGINE_ROOT': str(engine)}}


def power_reference(body, toolkit, engine):
    def local_link(match):
        relative, fragment = match.groups()
        base = toolkit if relative.startswith(('.kiro/', 'tools/')) else engine
        return (base / relative).as_uri() + (fragment or '')
    return REPO_LINK.sub(local_link, body.decode()).encode()


def package_files(toolkit, engine):
    catalog_sha = validate_installation(toolkit, engine)
    manifest = read(toolkit, 'powers/marrow/plugin.json')
    body = json.loads(manifest)
    require(isinstance(body, dict) and body.get('name') == 'marrow' and body.get('version') == VERSION
            and body.get('$schema') == SCHEMA + 'plugin.schema.json'
            and isinstance(body.get('author'), dict) and body['author'].get('name')
            and isinstance(body.get('description'), str) and body['description']
            and isinstance(body.get('keywords'), list) and body['keywords']
            and all(isinstance(x, str) and x for x in body['keywords']), 'Unsupported Marrow Power manifest.')
    skill = 'skills/marrow-adoption'
    files = {
        'plugin.json': manifest,
        'mcp.json': encode({'$schema': SCHEMA + 'mcp.schema.json',
                            'mcpServers': {SERVER: {'type': 'stdio', **server_binding(toolkit, engine)}}}),
        skill + '/SKILL.md': read(toolkit, f'powers/marrow/{skill}/SKILL.md'),
    }
    for name in KNOWLEDGE:
        source = read(toolkit, f'docs/marrow-adopt/{name}.md')
        files[f'{skill}/references/{name}.md'] = power_reference(source, toolkit, engine)
    files[f'{skill}/references/adopt.md'] = read(toolkit, SKILL)
    return files, catalog_sha


def materialize(toolkit, engine, output):
    files, catalog_sha = package_files(toolkit, engine)
    output = output.absolute()
    require(output.parent.resolve(strict=True) == output.parent and not output.is_symlink(),
            'Use a canonical, existing parent for the local Power.')
    require(not output.is_relative_to(toolkit) and not output.is_relative_to(engine),
            'Keep the local Power outside the toolkit and engine.')
    if output.exists():
        require(output.is_dir() and {p.relative_to(output).as_posix() for p in output.rglob('*')
                                     if p.is_file() or p.is_symlink()} == files.keys()
                and all(not (output / rel).is_symlink() and (output / rel).is_relative_to(output)
                        and (output / rel).resolve() == output / rel
                        and contents(output / rel) == body for rel, body in files.items()),
                'Power destination already exists with different contents. Select a new destination.')
        return {'outcome': 'unchanged', 'package': str(output), 'catalogSha256': catalog_sha}
    with tempfile.TemporaryDirectory(prefix='.marrow-power-', dir=output.parent) as tmp:
        package = Path(tmp) / 'package'
        package.mkdir(mode=0o700)
        for rel, body in files.items():
            path = package / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        os.rename(package, output)
    return {'outcome': 'materialized', 'package': str(output), 'catalogSha256': catalog_sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolkit', type=Path, default=TOOLKIT)
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        toolkit = resolved(args.toolkit, 'Toolkit root')
        engine = resolved(args.engine or toolkit, 'Engine root')
        print(json.dumps({'ok': True, **materialize(toolkit, engine, args.output)}))
    except (Refusal, OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'ok': False, 'error': str(error) if isinstance(error, Refusal)
                          else 'Unable to read installation resources or write the local Power.'}))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
