#!/usr/bin/env python3
"""Register the canonical Marrow adoption resources in an explicitly selected workspace."""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid

from marrow_adopt import (BINDING, Refusal, check_workspace, clean_absolute, contents, overlaps,
                          protected_paths, require, safe_path, sha)
from marrow_power import (SERVER, SKILL, TOOLKIT, VERSION, encode, read, resolved, server_binding,
                          validate_installation)

BASE_ASSETS = (
    *[f'.kiro/agents/{name}.json' for name in ('application-cartographer', 'marrow-architect',
      'domain-adapter-designer', 'spec-composer', 'temporal-auditor')],
    '.kiro/workflows/marrow-adopt.workflow.json',
    *[f'.kiro/steering/{name}.md' for name in ('marrow-adoption', 'marrow-domain-adapter-architecture',
      'marrow-temporal-verification')],
    SKILL,
)
VERIFICATION_HOOKS = tuple(f'.kiro/hooks/{name}.json' for name in (
    'marrow-contract-synchronizer', 'marrow-temporal-invariant-guard', 'marrow-integration-task-verification'))
VERIFICATION_ASSETS = ('.kiro/workflows/marrow-verify.workflow.json', '.kiro/skills/marrow-verify/SKILL.md',
                       *VERIFICATION_HOOKS)
ASSETS = (*BASE_ASSETS, *VERIFICATION_ASSETS)
LINK = '.kiro/marrow-toolkit'
MCP = '.kiro/settings/mcp.json'
SERVER_IDS = (SERVER, 'Context7')
TARGET_FILES = {**dict.fromkeys((*ASSETS, BINDING), 'file'), LINK: 'link'}
IDENT = re.compile(r'[0-9a-f]{32}')
DIGEST = re.compile(r'[0-9a-f]{64}')


class Conflict(Refusal):
    """An existing resource or journal precondition prevents safe mutation."""


def insist(condition, message):
    if not condition:
        raise Conflict(message)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def json_object(raw, label):
    def unique(items):
        result = dict(items)
        require(len(result) == len(items), f'Duplicate key in {label}.')
        return result

    def invalid_constant(_):
        raise Refusal(f'Invalid JSON number in {label}.')

    try:
        value = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)
        require(isinstance(value, dict), f'{label} must be a JSON object.')
        return value
    except (UnicodeError, json.JSONDecodeError):
        raise Refusal(f'Malformed {label}.') from None


def entry_hash(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


def target_identity(path, toolkit, engine):
    check_workspace(path, TOOLKIT, toolkit, engine)
    target = path
    require(not (target / 'TheSandsOfTime.slnx').exists(), 'Protected Marrow source workspace.')
    info = target.stat()
    return {'root': str(target), 'device': info.st_dev, 'inode': info.st_ino}


def file_path(root, rel, kind):
    folder, leaf = rel.rsplit('/', 1)
    parent = safe_path(root, folder)
    for ancestor in (parent, *parent.parents):
        if ancestor == root:
            break
        insist(not ancestor.exists() or ancestor.is_dir(), f'Expected a configuration directory at {folder}.')
    path = parent / leaf
    if kind == 'link':
        insist(not path.exists() or path.is_symlink(), f'Expected a toolkit symlink at {rel}.')
    else:
        insist(not path.is_symlink() and (not path.exists() or path.is_file()),
               f'Expected a regular file at {rel}.')
    return path


def file_bytes(root, rel, kind):
    path = file_path(root, rel, kind)
    if kind == 'link':
        return os.fsencode(os.readlink(path)) if path.is_symlink() else None
    if not path.exists():
        return None
    insist(path.stat().st_nlink == 1, f'Hard-linked resource at {rel}.')
    return contents(path)


def mcp_config(root):
    raw = file_bytes(root, MCP, 'file')
    value = json_object(raw, 'workspace MCP configuration') if raw is not None else {}
    servers = value.get('mcpServers', {})
    require(isinstance(servers, dict), 'Workspace mcpServers must be a JSON object.')
    return raw, value, servers


def sha_or_none(data):
    return None if data is None else sha(data)


def server_hash(servers, name):
    return entry_hash(servers[name]) if name in servers else None


def desired(target, toolkit, engine, objective):
    catalog = validate_installation(toolkit, engine)
    binding = {'toolkitRoot': str(toolkit), 'engineRoot': str(engine)}
    files = {rel: read(toolkit, rel) for rel in ASSETS}
    for rel in VERIFICATION_HOOKS:
        if rel in files:
            body = json_object(files[rel], 'canonical verification hook')
            action = body['hooks'][0]['action']
            command = action['command']
            require(re.fullmatch(r'node tools/verify/hook-launch\.mjs H0[678]', command),
                    'Invalid verification hook command.')
            action['command'] = command.replace('node tools/', f'node {LINK}/tools/', 1)
            files[rel] = encode(body)
    files[BINDING] = encode({'schemaVersion': 1, 'targetRoot': target['root'], 'objective': objective,
                             'installation': binding})
    files[LINK] = os.fsencode(toolkit)
    config = json_object(read(toolkit, MCP), 'canonical MCP configuration')['mcpServers']
    servers = {SERVER: {**config[SERVER], **server_binding(toolkit, engine)},
               'Context7': config['Context7']}
    return files, servers, {'version': VERSION, **binding, 'catalogSha256': catalog}


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def check_manifest(manifest, target):
    fields = {'schemaVersion', 'status', 'transactionStatus', 'target', 'registrationId', 'installation',
              'objective', 'createdAt', 'updatedAt', 'rebindCount', 'mcpFileExisted', 'mcpServersExisted',
              'files', 'servers'}
    require(manifest.keys() == fields and type(manifest['schemaVersion']) is int
            and manifest['schemaVersion'] == 1 and manifest.get('status') == 'registered'
            and manifest.get('transactionStatus') == 'clean'
            and manifest.get('target') == target
            and isinstance(manifest.get('registrationId'), str)
            and IDENT.fullmatch(manifest['registrationId']), 'Invalid manifest or target identity changed.')
    installation = manifest['installation']
    require(isinstance(installation, dict)
            and installation.keys() == {'version', 'toolkitRoot', 'engineRoot', 'catalogSha256'}
            and installation.get('version') == VERSION
            and is_digest(installation.get('catalogSha256')), 'Unsupported installation identity.')
    for key in ('toolkitRoot', 'engineRoot'):
        clean_absolute(Path(installation[key]))
    require(isinstance(manifest.get('createdAt'), str) and isinstance(manifest.get('updatedAt'), str)
            and isinstance(manifest.get('objective'), str) and manifest['objective'].strip()
            and type(manifest.get('rebindCount')) is int and manifest['rebindCount'] >= 0,
            'Invalid manifest metadata.')
    require(type(manifest.get('mcpFileExisted')) is bool and type(manifest.get('mcpServersExisted')) is bool
            and (manifest['mcpFileExisted'] or not manifest['mcpServersExisted']), 'Invalid MCP prior state.')
    for key, allowed in (('files', TARGET_FILES), ('servers', dict.fromkeys(SERVER_IDS, 'server'))):
        entries = manifest[key]
        require(isinstance(entries, dict) and set(entries) <= set(allowed), 'Unexpected owned destination.')
        minimum = {BINDING, LINK, *BASE_ASSETS}
        # Existing inventory remains supported as new destinations are appended in later stages.
        required = minimum if key == 'files' else set(SERVER_IDS)
        require(required <= entries.keys(), 'Incomplete ownership inventory.')
        for name, record in entries.items():
            require(isinstance(record, dict) and set(record) == {'kind', 'owned', 'sha256'}
                    and record['kind'] == allowed[name] and type(record['owned']) is bool
                    and is_digest(record['sha256']), 'Invalid resource fingerprint.')
    return manifest


def private_json(path, label):
    require(not path.is_symlink(), f'Unsafe private {label} link.')
    if not path.exists():
        return None
    require(stat.S_ISREG(path.stat().st_mode) and owner_only(path.stat()),
            f'Expected owner-only private {label}.')
    return json_object(contents(path), label)


def sync_directory(path):
    if os.name != 'nt':
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_write(path, data, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.is_file() else 0o600
    fd, name = tempfile.mkstemp(prefix='.marrow-write-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.chmod(temporary, mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if exclusive:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    sync_directory(path.parent)


def owner_only(info):
    # Windows does not expose the directory ACL through stat; use an ACL-protected state path.
    return os.name == 'nt' or (not info.st_mode & 0o077 and info.st_uid == os.getuid())


def state_directory(base, target, toolkit, engine):
    clean_absolute(base)
    require(all(not overlaps(base, item)
            for item in (Path(target['root']), toolkit, engine, *protected_paths())) and base.resolve() == base,
            'Keep registration state in a separate, canonical private directory.')
    for path in (base, base / sha(os.fsencode(target['root']))):
        if path.exists() or path.is_symlink():
            require(path.is_dir() and not path.is_symlink() and owner_only(path.stat()),
                    'Registration state must be an owner-only directory.')
    return base / sha(os.fsencode(target['root']))


@contextmanager
def locked(directory, root):
    if os.name != 'nt':
        import fcntl
        # The directory inode supplies one lock even if callers choose different private state.
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Conflict('Registration is locked by another process.') from None
            directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory.mkdir(mode=0o700, exist_ok=True)
            yield
        finally:
            os.close(fd)
        return

    import msvcrt
    directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / 'lock'
    require(not path.is_symlink(), 'Unsafe registration lock.')
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR, 0o600), 'r+b') as lock:
        require(stat.S_ISREG(os.fstat(lock.fileno()).st_mode), 'Invalid registration lock.')
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Conflict('Registration is locked by another process.') from None
        yield


def record(kind, fingerprint, owned):
    return dict(kind=kind, sha256=fingerprint, owned=owned)


def check_native_identifiers(root, files):
    hooks = safe_path(root, '.kiro/hooks')
    if hooks.is_dir():
        canonical_hooks = {Path(rel).name: json.loads(files[rel])['hooks'][0]['name'].casefold()
                           for rel in VERIFICATION_HOOKS if rel in files}
        for path in hooks.glob('*.json'):
            if path.name in canonical_hooks:
                continue
            insist(not path.is_symlink(), f'A native hook definition is a symlink: {path.name}.')
            if path.is_file():
                try:
                    body = json_object(contents(path), 'native hook definition')
                except (Refusal, OSError):
                    continue
                for hook in body.get('hooks', []) if isinstance(body.get('hooks'), list) else []:
                    if isinstance(hook, dict) and isinstance(hook.get('name'), str):
                        insist(hook['name'].casefold() not in canonical_hooks.values(),
                               f'An existing hook file claims a Marrow identifier: {path.name}.')
    for group, suffix in (('agents', '.json'), ('workflows', '.workflow.json')):
        relative = f'.kiro/{group}'
        directory = safe_path(root, relative)
        if not directory.exists():
            continue
        canonical = {Path(name).name: json.loads(value)['name'].casefold()
                     for name, value in files.items() if name.startswith(relative + '/')}
        wanted = set(canonical.values())
        for path in directory.iterdir():
            if path.name in canonical:
                continue
            native_candidate = path.name.endswith(suffix) or path.suffix.lower() in ('.yaml', '.yml')
            if not native_candidate:
                continue
            insist(not path.is_symlink(), f'A native {group} definition is a symlink: {path.name}.')
            if not path.is_file():
                continue
            stem = path.name.removesuffix(suffix)
            if path.suffix.lower() in ('.yaml', '.yml'):
                stem = path.stem.removesuffix('.workflow')
            identifier = stem.casefold()
            if path.name.endswith(suffix):
                try:
                    name = json_object(contents(path), 'native definition').get('name')
                    if isinstance(name, str):
                        identifier = name.casefold()
                except (Refusal, OSError):
                    pass
            insist(stem.casefold() not in wanted and identifier not in wanted,
                   f'An existing {group} file claims a Marrow identifier: {path.name}.')


def make_plan(root, target, old, command, files, servers, installation, objective):
    raw, config, existing_servers = mcp_config(root)
    if command != 'unregister':
        for name in servers:
            insist(not any(other != name and other.casefold() == name.casefold() for other in existing_servers),
                   f'Case-variant MCP identifier conflicts: {name}.')
        check_native_identifiers(root, files)
    moves = {'files': {}, 'servers': {}}
    records = {'files': {}, 'servers': {}}
    for group, desired_values in (('files', files), ('servers', servers)):
        prior = old[group] if old else {}
        names = sorted(set(desired_values) | set(prior))
        for name in names:
            is_file = group == 'files'
            kind = TARGET_FILES[name] if is_file else 'server'
            actual = (sha_or_none(file_bytes(root, name, kind)) if is_file
                      else server_hash(existing_servers, name))
            if name not in desired_values:
                require(command == 'unregister', 'Existing inventory contains an unsupported destination.')
                if prior[name]['owned']:
                    insist(actual in (None, prior[name]['sha256']), f'Modified owned {kind}: {name}.')
                    if actual is not None:
                        moves[group][name] = {'before': actual, 'next': None}
                continue
            value = desired_values[name]
            fingerprint = sha(value) if is_file else entry_hash(value)
            expected = prior.get(name)
            if expected:
                repair = command == 'rebind' and expected['owned'] and actual is None
                insist(actual == expected['sha256'] or repair, f'Modified or missing {kind}: {name}.')
                insist(expected['owned'] or fingerprint == actual, f'User-owned {kind} conflicts: {name}.')
                insist(command == 'rebind' or fingerprint == actual, f'Use rebind to update {kind}: {name}.')
                owned = expected['owned']
            else:
                insist(actual is None or actual == fingerprint, f'Existing {kind} conflicts: {name}.')
                owned = actual is None
                if name == LINK and not owned:
                    raise Conflict('An existing unowned toolkit link cannot be reused.')
            records[group][name] = record(kind, fingerprint, owned)
            if actual != fingerprint:
                moves[group][name] = {'before': actual,
                                     'next': base64.b64encode(value).decode() if is_file else value}
    if command == 'unregister':
        return moves, None
    if old and command != 'rebind':
        insist(old['installation'] == installation and old['objective'] == objective,
               'Use rebind to update the toolkit, engine or objective.')
    if old and old['installation'] == installation and old['objective'] == objective and all(
            old[group] == records[group] for group in records) and not any(moves.values()):
        return moves, old
    now = timestamp()
    manifest = {'schemaVersion': 1, 'target': target, 'status': 'registered', 'transactionStatus': 'clean',
                'installation': installation, 'objective': objective, **records,
                'registrationId': old['registrationId'] if old else uuid.uuid4().hex,
                'createdAt': old['createdAt'] if old else now, 'updatedAt': now,
                'rebindCount': old['rebindCount'] + (command == 'rebind') if old else 0,
                'mcpFileExisted': old['mcpFileExisted'] if old else raw is not None,
                'mcpServersExisted': old['mcpServersExisted'] if old else 'mcpServers' in config}
    return moves, check_manifest(manifest, target)


def changes(journal, target, current):
    require(journal.get('schemaVersion') == 1 and journal.get('target') == target
            and journal.get('operation') in ('register', 'rebind', 'unregister'), 'Invalid transaction journal.')
    before, after = journal['before'], journal['after']
    for manifest in (before, after):
        if manifest is not None:
            check_manifest(manifest, target)
    require((after is None) == (journal['operation'] == 'unregister')
            and (before is not None or journal['operation'] == 'register')
            and (current == before or current == after), 'Registration state changed during transaction.')
    result = {'files': {}, 'servers': {}}
    for group in result:
        previous = before[group] if before else {}
        next_entries = after[group] if after else {}
        for name, move in journal['moves'][group].items():
            old = previous.get(name)
            new = next_entries.get(name)
            require(set(move) == {'before', 'next'} and
                    (move['before'] is None or (old and old['owned'] and move['before'] == old['sha256'])),
                    'Invalid transaction precondition.')
            value = move['next']
            if value is None:
                require(old and old['owned'] and new is None and move['before'] == old['sha256'],
                        'Invalid transaction removal.')
                fingerprint = None
            else:
                if group == 'files':
                    value = base64.b64decode(value, validate=True)
                    if name == LINK:
                        require(os.fsdecode(value) == after['installation']['toolkitRoot'],
                                'Invalid transaction link.')
                fingerprint = sha(value) if group == 'files' else entry_hash(value)
                require(new and new['owned'] and fingerprint == new['sha256'], 'Invalid transaction payload.')
            result[group][name] = (move['before'], fingerprint, value)
        if after is None:
            for name, item in previous.items():
                if item['owned']:
                    result[group].setdefault(name, (None, None, None))
    return result


def live_moves(root, moves, manifest):
    _, _, servers = mcp_config(root)
    for group, group_moves in moves.items():
        retained = manifest[group] if manifest else {}
        for name in group_moves.keys() | retained.keys():
            actual = (sha_or_none(file_bytes(root, name, TARGET_FILES[name])) if group == 'files'
                      else server_hash(servers, name))
            allowed = group_moves[name][:2] if name in group_moves else (retained[name]['sha256'],)
            insist(actual in allowed, f'Pending transaction conflicts with live {group}: {name}.')


def apply_files(root, moves):
    for name, (before, after, value) in moves.items():
        kind = TARGET_FILES[name]
        path = file_path(root, name, kind)
        actual = sha_or_none(file_bytes(root, name, kind))
        insist(actual in (before, after), f'Pending transaction conflicts with live {kind}: {name}.')
        if actual == after:
            continue
        if value is None:
            path.unlink()
            sync_directory(path.parent)
        elif kind == 'link':
            path.parent.mkdir(parents=True, exist_ok=True)
            if actual is None:
                path.symlink_to(os.fsdecode(value), target_is_directory=True)
            else:
                with tempfile.TemporaryDirectory(prefix='.marrow-link-', dir=path.parent) as tmp:
                    staged = Path(tmp) / 'link'
                    staged.symlink_to(os.fsdecode(value), target_is_directory=True)
                    os.replace(staged, path)
            sync_directory(path.parent)
        else:
            atomic_write(path, value, exclusive=actual is None)


def apply_servers(root, moves, journal):
    if not moves:
        return
    raw, config, servers = mcp_config(root)
    changed = False
    for name, (before, after, value) in moves.items():
        actual = server_hash(servers, name)
        insist(actual in (before, after), f'Pending transaction conflicts with live MCP entry: {name}.')
        if actual != after:
            if value is None:
                del servers[name]
            else:
                servers[name] = value
            changed = True
    if not changed:
        return
    config['mcpServers'] = servers
    previous = journal['before']
    if journal['after'] is None and not servers and not previous['mcpServersExisted']:
        del config['mcpServers']
    path = file_path(root, MCP, 'file')
    insist(file_bytes(root, MCP, 'file') == raw, 'Workspace MCP configuration changed during merge.')
    if journal['after'] is None and not config and not previous['mcpFileExisted']:
        path.unlink()
        sync_directory(path.parent)
    else:
        atomic_write(path, encode(config), exclusive=raw is None)


def finish(root, target, directory, journal, current):
    moves = changes(journal, target, current)
    manifest = journal['after']
    live_moves(root, moves, manifest)
    apply_files(root, moves['files'])
    apply_servers(root, moves['servers'], journal)
    live_moves(root, {group: {name: (after, after, value)
                             for name, (_, after, value) in entries.items()}
                      for group, entries in moves.items()}, manifest)
    state = directory / 'manifest.json'
    if current != manifest:
        if manifest is None:
            state.unlink()
            sync_directory(directory)
        else:
            atomic_write(state, encode(manifest), exclusive=current is None)
    (directory / 'transaction.json').unlink()
    sync_directory(directory)
    return manifest


def manifest_at(directory, target):
    manifest = private_json(directory / 'manifest.json', 'manifest')
    return check_manifest(manifest, target) if manifest is not None else None


def run(args):
    command = args.command
    toolkit = resolved(args.toolkit, 'Toolkit root') if command in ('plan', 'register', 'rebind', 'status') else args.toolkit.resolve()
    engine = (resolved(args.engine, 'Engine root') if args.engine and command in ('plan', 'register', 'rebind')
              else args.engine.resolve() if args.engine else toolkit)
    target = target_identity(args.target, toolkit, engine)
    root = Path(target['root'])
    directory = state_directory(args.state_dir, target, toolkit, engine)
    context = {'target': target, 'stateDirectory': str(directory)}
    pending = directory / 'transaction.json'
    if command in ('plan', 'status'):
        insist(not pending.exists() and not pending.is_symlink(), 'Pending registration transaction. Run recover.')
        old = manifest_at(directory, target)
        if command == 'status' and old is None:
            return {**context, 'outcome': 'unregistered'}
        if old and args.engine is None:
            engine = resolved(Path(old['installation']['engineRoot']), 'Engine root')
        if command == 'status':
            insist(str(toolkit) == old['installation']['toolkitRoot'], 'Toolkit moved. Run rebind.')
        objective = args.objective if args.objective is not None else old['objective'] if old else None
        require(objective and objective.strip(), 'An explicit nonempty --objective is required.')
        files, servers, installation = desired(target, toolkit, engine, objective)
        moves, proposed = make_plan(root, target, old, command, files, servers, installation, objective)
        if command == 'status':
            insist(old == proposed, 'Registration is missing current resources. Run register.')
        return {**context, 'outcome': 'registered' if command == 'status' else 'planned',
                'registration': old, 'installation': installation,
                'resources': {key: sorted(group) for key, group in (('files', files), ('servers', servers))},
                'changes': {key: sorted(group) for key, group in moves.items()}}
    if command == 'rebind':
        require(directory.is_dir(), 'No registration state exists.')
    if not directory.is_dir() and command in ('unregister', 'recover'):
        return {**context, 'outcome': 'unchanged'}
    with locked(directory, root):
        require(target_identity(root, toolkit, engine) == target, 'Target changed before locking.')
        old = manifest_at(directory, target)
        journal = private_json(pending, 'transaction')
        if command == 'recover':
            if journal is None:
                return {**context, 'outcome': 'unchanged', 'registration': old}
            manifest = finish(root, target, directory, journal, old)
            return {**context, 'outcome': 'recovered', 'operation': journal['operation'], 'registration': manifest}
        insist(journal is None, 'Pending registration transaction. Run recover.')
        if command == 'unregister' and old is None:
            return {**context, 'outcome': 'unchanged'}
        if command == 'rebind':
            require(old is not None, 'Use register for a new target.')
        objective = args.objective if args.objective is not None else old['objective'] if old else None
        if command == 'unregister':
            files, servers, installation = {}, {}, None
        else:
            require(objective and objective.strip(), 'An explicit nonempty --objective is required.')
            if old and args.engine is None:
                previous = old['installation']
                if command != 'rebind' or previous['engineRoot'] != previous['toolkitRoot']:
                    engine = resolved(Path(previous['engineRoot']), 'Engine root')
            target_identity(root, toolkit, engine)
            files, servers, installation = desired(target, toolkit, engine, objective)
        moves, manifest = make_plan(root, target, old, command, files, servers, installation, objective)
        if old == manifest and not any(moves.values()):
            return {**context, 'outcome': 'unchanged', 'registration': old}
        journal = {'schemaVersion': 1, 'target': target, 'operation': command,
                   'before': old, 'after': manifest, 'moves': moves}
        atomic_write(pending, encode(journal), exclusive=True)
        finish(root, target, directory, journal, old)
        outcome = {'register': 'registered', 'rebind': 'rebound', 'unregister': 'unregistered'}[command]
        return {**context, 'outcome': outcome, 'registration': manifest,
                'changes': {key: sorted(group) for key, group in moves.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('plan', 'register', 'status', 'unregister', 'rebind', 'recover'))
    parser.add_argument('--target', required=True, type=Path)
    parser.add_argument('--toolkit', type=Path, default=TOOLKIT)
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--state-dir', required=True, type=Path)
    parser.add_argument('--objective')
    args = parser.parse_args()
    try:
        result = run(args)
        print(json.dumps({'ok': True, 'schemaVersion': 1, **result}))
        return 0
    except Conflict as error:
        code, message = 3, str(error)
    except Refusal as error:
        code, message = 4, str(error)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, subprocess.SubprocessError):
        code, message = 4, 'Unable to read or update registration. Check permissions and inspect status before retrying.'
    print(json.dumps({'ok': False, 'schemaVersion': 1, 'error': message}))
    return code


if __name__ == '__main__':
    sys.exit(main())
