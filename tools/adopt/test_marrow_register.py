"""Focused filesystem, recovery and Power tests. Temporary artifacts are synthetic fixtures."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import marrow_adopt as adopt
import marrow_power as power
import marrow_register as register


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix='marrow registration ')
        self.addCleanup(fixture.cleanup)
        self.base = Path(fixture.name).resolve()
        self.root = self.base / 'Ordered Target'
        self.root.mkdir()
        self.state = self.base / 'Private State'
        self.write('counter.py', b'# source bytes\n')
        self.objective = 'Plan exact restore for an ordered counter.'

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def put(self, relative, value):
        return self.write(relative, power.encode(value))

    def cmd(self, command, **overrides):
        options = dict(command=command, target=self.root, toolkit=register.TOOLKIT,
                       engine=None, state_dir=self.state, objective=self.objective)
        return register.run(SimpleNamespace(**(options | overrides)))

    def snapshot(self):
        return {str(p.relative_to(self.root)): os.readlink(p) if p.is_symlink() else p.read_bytes()
                for p in self.root.rglob('*') if p.is_symlink() or p.is_file()}

    def mcp(self, **servers):
        return self.put(register.MCP, {'unknown': {'keep': True}, 'mcpServers': servers})

    def review_sources(self, path):
        source = power.TOOLKIT
        catalog = json.loads((source / power.MCP_DIR / 'intelligence/catalog/engine.json').read_bytes())
        for relative in catalog['sourceHashes']:
            target = path / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, target)
        return path

    def test_plan_is_read_only_and_repeatable(self):
        before = self.snapshot()
        a = self.cmd('plan')
        self.assertEqual(a, self.cmd('plan'))
        self.assertEqual(a['outcome'], 'planned')
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.state.exists())
        self.assertEqual(self.cmd('status')['outcome'], 'unregistered')

    def test_register_repeat_and_canonical_assets(self):
        self.mcp(notes={'disabled': True, 'command': 'x'})
        a = self.cmd('register')
        before = self.snapshot()
        path = Path(a['stateDirectory']) / 'manifest.json'
        timestamps = {p: (self.root / p).lstat().st_mtime_ns for p in before} | {path: path.stat().st_mtime_ns}
        self.assertEqual(self.cmd('status')['registration'], a['registration'])
        self.assertEqual(self.cmd('register')['outcome'], 'unchanged')
        self.assertEqual(before, self.snapshot())
        self.assertTrue(all((self.root / p).lstat().st_mtime_ns == ts for p, ts in timestamps.items()))
        for relative in register.ASSETS:
            expected = (register.TOOLKIT / relative).read_bytes()
            if relative in register.VERIFICATION_HOOKS:
                expected = expected.replace(b'node tools/', b'node .kiro/marrow-toolkit/tools/')
            self.assertEqual(before[relative], expected)
        self.assertEqual((self.root / register.LINK).resolve(), register.TOOLKIT)
        self.assertEqual(register.mcp_config(self.root)[1]['unknown'], {'keep': True})
        self.assertIn('notes', register.mcp_config(self.root)[2])

    def test_agent_and_workflow_destination_collisions_refuse_all_writes(self):
        for relative in (register.ASSETS[0], '.kiro/workflows/marrow-adopt.workflow.json'):
            with self.subTest(relative=relative):
                path = self.put(relative, {'name': 'operator-owned'})
                before = self.snapshot()
                with self.assertRaisesRegex(register.Conflict, 'conflicts'):
                    self.cmd('register')
                self.assertEqual(before, self.snapshot())
                path.unlink()

    def test_alternate_native_identifier_collision(self):
        self.put('.kiro/agents/custom-name.json', {'name': 'application-cartographer'})
        with self.assertRaisesRegex(register.Conflict, 'claims a Marrow identifier'):
            self.cmd('register')

    def test_conflicting_mcp_identifier_does_not_rewrite_config(self):
        self.mcp(**{register.SERVER: {'command': 'operator-owned'}})
        before = self.snapshot()
        with self.assertRaisesRegex(register.Conflict, 'conflicts'):
            self.cmd('register')
        self.assertEqual(self.snapshot(), before)

    def test_matching_operator_assets_are_borrowed_and_preserved(self):
        rel = register.ASSETS[0]
        body = (register.TOOLKIT / rel).read_bytes()
        self.write(rel, body)
        context = json.loads((register.TOOLKIT / register.MCP).read_bytes())['mcpServers']['Context7']
        self.mcp(Context7=context)
        manifest = self.cmd('register')['registration']
        self.assertFalse(manifest['files'][rel]['owned'])
        self.assertFalse(manifest['servers']['Context7']['owned'])
        self.cmd('unregister')
        self.assertEqual((self.root / rel).read_bytes(), body)
        self.assertEqual(register.mcp_config(self.root)[2]['Context7'], context)

    def test_invalid_configuration_and_parent_type_fail_preflight(self):
        for payload in (b'{', b'{"mcpServers":[]}', b'{"mcpServers":{},"mcpServers":{}}',
                        b'{"mcpServers":{},"x":NaN}'):
            with self.subTest(payload=payload):
                path = self.write(register.MCP, payload)
                with self.assertRaises(adopt.Refusal):
                    self.cmd('register')
                self.assertEqual(path.read_bytes(), payload)
        self.write('.kiro/agents', b'file')
        with self.assertRaises(adopt.Refusal):
            self.cmd('plan')

    def test_protected_traversal_and_noncanonical_target_are_rejected(self):
        home = self.base / 'Operator Home'
        home.mkdir()
        policy = home / '.marrow-workspace-policy.json'
        protected = self.root / 'Protected Workspace'
        protected.mkdir()
        child = protected / 'Nested'
        child.mkdir()
        alias = self.base / 'Alias'
        alias.symlink_to(protected, target_is_directory=True)
        # Target-owned files cannot override the policy in the operator's home.
        self.put(register.MCP, {'mcpServers': {}, 'protected': [], 'readOnlyReferences': []})
        self.put('.marrow-workspace-policy.json', {'protected': [], 'readOnlyReferences': []})
        with patch.object(Path, 'home', return_value=home):
            self.assertEqual(self.cmd('plan')['outcome'], 'planned')
            self.put(adopt.BINDING, {'schemaVersion': 1, 'targetRoot': str(self.root), 'objective': self.objective})
            self.assertEqual(adopt.selected_target(self.root)[0], self.root)
            before = self.snapshot()
            adopt.put(policy, {'protected': [str(protected)], 'readOnlyReferences': []})
            policy.chmod(0o600)
            for target in (register.TOOLKIT, self.root, protected, child,
                           self.root / 'sub' / '..', alias):
                with self.subTest(target=target):
                    self.assertRaises(adopt.Refusal, self.cmd, 'register', target=target)
                    self.assertRaises(adopt.Refusal, adopt.selected_target, target)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.state.exists())

    def test_bad_policy_fails_closed_and_policy_is_never_read_from_a_symlink(self):
        home = self.base / 'Operator Home'
        home.mkdir()
        policy = home / '.marrow-workspace-policy.json'
        with patch.object(Path, 'home', return_value=home):
            for body in (b'{', b'{"protected":[],"protected":[],"readOnlyReferences":[]}',
                         b'{"protected":["relative"],"readOnlyReferences":[]}'):
                policy.write_bytes(body)
                policy.chmod(0o600)
                with self.assertRaisesRegex(adopt.Refusal, 'workspace policy'):
                    self.cmd('plan')
            policy.unlink()
            source = self.put('.marrow-workspace-policy.json', {'protected': [], 'readOnlyReferences': []})
            source.chmod(0o600)
            policy.symlink_to(source)
            with self.assertRaisesRegex(adopt.Refusal, 'owner-only regular file'):
                self.cmd('plan')
        self.assertFalse(self.state.exists())

    def test_symlink_parent_and_unowned_toolkit_link_are_rejected(self):
        external = self.base / 'Untouched'
        external.mkdir()
        parent = self.root / '.kiro'
        parent.symlink_to(external, target_is_directory=True)
        self.assertRaises(adopt.Refusal, self.cmd, 'register')
        self.assertEqual(list(external.iterdir()), [])
        parent.unlink()
        parent.mkdir()
        (self.root / register.LINK).symlink_to(register.TOOLKIT, target_is_directory=True)
        with self.assertRaisesRegex(register.Conflict, 'unowned'):
            self.cmd('register')

    def test_malformed_manifest_and_changed_target_identity_refuse_removal(self):
        result = self.cmd('register')
        directory = Path(result['stateDirectory'])
        manifest = directory / 'manifest.json'
        original = manifest.read_bytes()
        value = json.loads(original)
        value['files']['.kiro/../counter.py'] = value['files'][register.ASSETS[0]]
        manifest.write_bytes(power.encode(value))
        self.assertRaises(adopt.Refusal, self.cmd, 'unregister')
        manifest.write_bytes(original)
        self.root.rename(self.base / 'Old')
        self.root.mkdir()
        self.assertRaises(adopt.Refusal, self.cmd, 'unregister')

    def test_lock_contention_refuses_second_writer(self):
        target = register.target_identity(self.root, register.TOOLKIT, register.TOOLKIT)
        directory = register.state_directory(self.state, target, register.TOOLKIT, register.TOOLKIT)
        with register.locked(directory, self.root):
            with self.assertRaisesRegex(register.Conflict, 'locked'):
                self.cmd('register')
            if os.name != 'nt':
                with self.assertRaisesRegex(register.Conflict, 'locked'):
                    self.cmd('register', state_dir=self.base / 'Other State')
        self.assertEqual(self.cmd('register')['outcome'], 'registered')

    def interrupt_registration(self):
        script = '''
import os, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import marrow_register as reg
original = reg.apply_files
def interrupt(root, moves):
    original(root, dict([next(iter(moves.items()))]))
    os._exit(79)
reg.apply_files = interrupt
reg.run(SimpleNamespace(command="register", target=Path(sys.argv[2]), toolkit=reg.TOOLKIT,
                        engine=None, state_dir=Path(sys.argv[3]), objective=sys.argv[4]))
'''
        result = subprocess.run([sys.executable, '-B', '-c', script, str(Path(register.__file__).parent),
                                 str(self.root), str(self.state), self.objective], check=False)
        self.assertEqual(result.returncode, 79)
        self.assertTrue((self.root / register.ASSETS[0]).is_file())
        self.assertFalse((self.root / register.ASSETS[1]).is_file())

    def test_real_process_interruption_recovers_and_merges_current_user_edit(self):
        self.mcp(notes={'disabled': True})
        self.interrupt_registration()
        with self.assertRaisesRegex(register.Conflict, 'Run recover'):
            self.cmd('status')
        self.mcp(notes={'disabled': True}, late={'disabled': True, 'command': 'late'})
        receipt = self.cmd('recover')
        self.assertEqual(receipt['operation'], 'register')
        self.assertEqual(self.cmd('status')['registration'], receipt['registration'])
        self.assertIn('late', register.mcp_config(self.root)[2])
        self.assertEqual(self.cmd('recover')['outcome'], 'unchanged')

    def test_interrupted_registration_preserves_conflicting_user_edit(self):
        self.interrupt_registration()
        self.write(register.ASSETS[0], b'operator edit\n')
        before = self.snapshot()
        with self.assertRaisesRegex(register.Conflict, 'Pending transaction conflicts'):
            self.cmd('recover')
        self.assertEqual(self.snapshot(), before)

    def test_incomplete_unregistration_journal_refuses_live_owned_asset(self):
        result = self.cmd('register')
        with patch.object(register, 'finish', side_effect=OSError('simulated failure')):
            self.assertRaises(OSError, self.cmd, 'unregister')
        path = Path(result['stateDirectory']) / 'transaction.json'
        journal = json.loads(path.read_bytes())
        del journal['moves']['files'][register.ASSETS[0]]
        path.write_bytes(power.encode(journal))
        before = self.snapshot()
        with self.assertRaisesRegex(register.Conflict, 'Pending transaction conflicts'):
            self.cmd('recover')
        self.assertEqual(self.snapshot(), before)

    def test_interrupted_unregister_recovers_with_user_addition(self):
        self.cmd('register')
        original = register.apply_files
        def fail(root, moves):
            original(root, dict([next(iter(moves.items()))]))
            raise OSError('simulated failure')
        with patch.object(register, 'apply_files', side_effect=fail):
            self.assertRaises(OSError, self.cmd, 'unregister')
        _, config, servers = register.mcp_config(self.root)
        servers['later'] = {'disabled': True}
        self.put(register.MCP, config)
        self.assertEqual(self.cmd('recover')['operation'], 'unregister')
        self.assertEqual(register.mcp_config(self.root)[2], {'later': {'disabled': True}})

    def test_scoped_unregister_preserves_baselines_and_later_spec_and_config(self):
        self.mcp(notes={'disabled': True})
        self.write('.kiro/specs/marrow-integration/requirements.md', b'pre-existing placeholder\n')
        before = self.snapshot()
        registration = self.cmd('register')['registration']
        _, config, servers = register.mcp_config(self.root)
        servers['later'] = {'disabled': True}
        self.put(register.MCP, config)
        self.write('.kiro/specs/synthetic/tasks.md', b'- [ ] Preservation fixture\n')
        result = self.cmd('unregister')
        self.assertEqual(result['outcome'], 'unregistered')
        after = self.snapshot()
        self.assertEqual({k: v for k, v in before.items() if k != register.MCP},
                         {k: after[k] for k in before if k != register.MCP})
        self.assertIn('.kiro/specs/synthetic/tasks.md', after)
        self.assertEqual(register.mcp_config(self.root)[2], {'notes': {'disabled': True}, 'later': {'disabled': True}})
        self.assertTrue(set(registration['files']).isdisjoint(after))
        self.assertEqual(self.cmd('unregister')['outcome'], 'unchanged')
        self.assertEqual(self.cmd('register')['outcome'], 'registered')

    def test_modified_owned_file_or_entry_blocks_removal_without_mutation(self):
        self.cmd('register')
        path = self.write(register.ASSETS[0], b'user changes\n')
        before = self.snapshot()
        with self.assertRaisesRegex(register.Conflict, 'Modified owned'):
            self.cmd('unregister')
        self.assertEqual(self.snapshot(), before)
        path.write_bytes((register.TOOLKIT / register.ASSETS[0]).read_bytes())
        _, config, servers = register.mcp_config(self.root)
        servers[register.SERVER]['disabled'] = True
        self.put(register.MCP, config)
        before = self.snapshot()
        with self.assertRaisesRegex(register.Conflict, 'Modified owned'):
            self.cmd('unregister')
        self.assertEqual(self.snapshot(), before)

    def test_new_mcp_file_removed_and_empty_original_kept(self):
        self.cmd('register')
        self.cmd('unregister')
        self.assertFalse((self.root / register.MCP).exists())
        self.put(register.MCP, {})
        self.cmd('register')
        self.cmd('unregister')
        self.assertEqual(register.mcp_config(self.root)[1], {})

    def test_external_helper_uses_bound_engine_from_another_root(self):
        engine = self.review_sources(self.base / 'Separate Engine')
        receipt = self.cmd('register', engine=engine)['registration']
        occupied = self.write('.kiro/specs/marrow-integration/requirements.md', b'occupied')
        command = [sys.executable, '-B', f'{register.LINK}/tools/adopt/marrow_adopt.py', 'begin']
        call = subprocess.run(command, cwd=self.root, env={**os.environ, 'MARROW_ENGINE_ROOT': '/missing'},
                              capture_output=True, text=True, check=True)
        run = json.loads(call.stdout)
        self.assertTrue(run['ok'])
        self.assertEqual(run['specDir'], '.kiro/specs/marrow-integration-v2')
        self.assertEqual(occupied.read_bytes(), b'occupied')
        saved = json.loads((self.root / adopt.STATE / run['runId'] / 'run.json').read_bytes())
        self.assertEqual(saved['engine']['engineRoot'], str(engine))
        self.assertEqual(saved['engine']['toolkitRoot'], str(register.TOOLKIT))
        self.assertEqual(saved['engine']['catalogSha256'], receipt['installation']['catalogSha256'])
        absent = subprocess.run([*command[:-1], 'entry', '--run', run['runId'], '--stage', 'architect'],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(absent.returncode, 1)
        self.assertFalse(json.loads(absent.stdout)['ok'])

    def test_rebind_to_moved_engine_and_repair_missing_owned_link(self):
        engine = self.review_sources(self.base / 'Engine Before')
        initial = self.cmd('register', engine=engine)['registration']
        engine = engine.rename(self.base / 'Engine After')
        (self.root / register.LINK).unlink()
        self.assertRaises(adopt.Refusal, self.cmd, 'status')
        updated = self.cmd('rebind', engine=engine)['registration']
        self.assertEqual(initial['registrationId'], updated['registrationId'])
        self.assertEqual(updated['rebindCount'], 1)
        self.assertEqual(updated['installation']['engineRoot'], str(engine))
        self.assertEqual(self.cmd('status')['outcome'], 'registered')

    def test_rebind_to_a_relocated_minimal_toolkit(self):
        toolkit = self.base / 'Toolkit Before'
        sources = (*register.ASSETS, register.MCP, 'tools/adopt/marrow_adopt.py',
                   *[f'{power.MCP_DIR}/{file}' for file in power.RUNTIME_FILES],
                   *[f'docs/marrow-adopt/{name}.md' for name in power.KNOWLEDGE])
        for relative in sources:
            target = toolkit / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(register.TOOLKIT / relative, target)
        (toolkit / power.MCP_DIR / 'node_modules').symlink_to(
            register.TOOLKIT / power.MCP_DIR / 'node_modules', target_is_directory=True)
        original = self.cmd('register', toolkit=toolkit, engine=register.TOOLKIT)['registration']
        toolkit = toolkit.rename(self.base / 'Toolkit After')
        with self.assertRaisesRegex(register.Conflict, 'Toolkit moved'):
            self.cmd('status', toolkit=toolkit)
        rebound = self.cmd('rebind', toolkit=toolkit)['registration']
        self.assertEqual(rebound['registrationId'], original['registrationId'])
        self.assertEqual((self.root / register.LINK).resolve(), toolkit)
        self.assertEqual(register.mcp_config(self.root)[2][register.SERVER]['args'][0],
                         str(toolkit / power.MCP_DIR / 'launch.mjs'))
        self.assertEqual(self.cmd('status', toolkit=toolkit)['outcome'], 'registered')

    def test_upgrade_stage_09a_registration(self):
        auditor = '.kiro/agents/temporal-auditor.json'
        canonical = register.read
        def previous(toolkit, path):
            data = canonical(toolkit, path)
            return data.replace(b'Only in an explicit VERIFY IMPLEMENTATION', b'Legacy profile') if path == auditor else data
        with (patch.object(register, 'ASSETS', register.BASE_ASSETS),
              patch.object(register, 'read', side_effect=previous)):
            previous_id = self.cmd('register')['registration']['registrationId']
        self.put('.kiro/specs/marrow-integration/requirements.md', {'unchanged': True})
        before = self.snapshot()
        with self.assertRaisesRegex(register.Conflict, 'Use rebind'):
            self.cmd('register')
        result = self.cmd('rebind')
        self.assertEqual(result['registration']['registrationId'], previous_id)
        self.assertEqual(set(result['changes']['files']), {*register.VERIFICATION_ASSETS, auditor})
        self.assertEqual(before['.kiro/specs/marrow-integration/requirements.md'],
                         self.snapshot()['.kiro/specs/marrow-integration/requirements.md'])
        self.assertEqual(self.cmd('register')['outcome'], 'unchanged')
        self.cmd('unregister')

    def test_append_asset_to_existing_inventory(self):
        self.cmd('register')
        rel = '.kiro/workflows/example-verification.workflow.json'
        original = register.read
        def mock_read(toolkit, path):
            return power.encode({'name': 'example-verification'}) if path == rel else original(toolkit, path)
        with (patch.object(register, 'ASSETS', (*register.ASSETS, rel)),
              patch.dict(register.TARGET_FILES, {rel: 'file'}),
              patch.object(register, 'read', side_effect=mock_read)):
            with self.assertRaisesRegex(register.Conflict, 'missing current resources'):
                self.cmd('status')
            result = self.cmd('register')
            self.assertEqual(result['changes'], {'files': [rel], 'servers': []})
            self.assertTrue(result['registration']['files'][rel]['owned'])
            self.cmd('unregister')

    def test_materialize_power_has_shared_bindings_and_real_resources(self):
        output = self.base / 'Marrow Power'
        result = power.materialize(power.TOOLKIT, power.TOOLKIT, output)
        self.assertEqual(result['outcome'], 'materialized')
        self.assertEqual(power.materialize(power.TOOLKIT, power.TOOLKIT, output)['outcome'], 'unchanged')
        manifest = json.loads((output / 'plugin.json').read_bytes())
        self.assertEqual(manifest['version'], power.VERSION)
        mcp = json.loads((output / 'mcp.json').read_bytes())
        self.assertEqual(mcp['mcpServers'][power.SERVER],
                         {'type': 'stdio', **power.server_binding(power.TOOLKIT, power.TOOLKIT)})
        skill = output / 'skills/marrow-adoption'
        self.assertIn('name: marrow-adoption', (skill / 'SKILL.md').read_text())
        self.assertEqual((skill / 'references/adopt.md').read_bytes(), (power.TOOLKIT / power.SKILL).read_bytes())
        self.assertEqual(len(list((skill / 'references').iterdir())), len(power.KNOWLEDGE) + 1)
        workflow = (skill / 'references/workflow.md').read_text()
        self.assertIn((power.TOOLKIT / '.kiro/workflows/marrow-adopt.workflow.json').as_uri(), workflow)
        self.assertIn('](workflow.md)', (skill / 'references/adoption-contract.md').read_text())
        self.assertFalse(any(p.is_symlink() or p.name == 'node_modules' for p in output.rglob('*')))
        (output / 'mcp.json').write_text('{}')
        with self.assertRaisesRegex(adopt.Refusal, 'different contents'):
            power.materialize(power.TOOLKIT, power.TOOLKIT, output)

    def test_installation_failures_are_actionable(self):
        with self.assertRaisesRegex(adopt.Refusal, 'Missing toolkit resource'):
            power.validate_installation(self.base, power.TOOLKIT)
        with self.assertRaisesRegex(adopt.Refusal, 'ENGINE_ROOT_MISSING'):
            power.validate_installation(power.TOOLKIT, self.base)
        engine = self.review_sources(self.base / 'Review Copy')
        with (engine / 'global.json').open('a') as stream:
            stream.write(' ')
        with self.assertRaisesRegex(adopt.Refusal, 'STALE_CATALOG'):
            power.validate_installation(power.TOOLKIT, engine)
        with patch.object(power.subprocess, 'run', side_effect=[
            SimpleNamespace(returncode=0, stdout='v20.0.0'),
            SimpleNamespace(returncode=0, stdout='["zod"]'),
        ]):
            with self.assertRaisesRegex(adopt.Refusal, 'Pinned MCP dependencies'):
                power.validate_installation(power.TOOLKIT, power.TOOLKIT)
        with patch.object(power.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='v18.0.0')):
            with self.assertRaisesRegex(adopt.Refusal, 'Node.js 20'):
                power.checked_node()

    def test_manifest_version_refuses_incompatible_package(self):
        root = power.TOOLKIT
        manifest = json.loads((root / 'powers/marrow/plugin.json').read_bytes())
        manifest['version'] = 'bad'
        with (patch.object(power, 'validate_installation', return_value='unused'),
              patch.object(power, 'read', return_value=power.encode(manifest))):
            with self.assertRaisesRegex(adopt.Refusal, 'Unsupported Marrow Power manifest'):
                power.package_files(root, root)


if __name__ == '__main__':
    unittest.main()
