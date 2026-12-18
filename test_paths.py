"""DEV01: one resolver decides where project data lives and whether it may be written."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import paths

BASE = Path(__file__).resolve().parent
UID = os.getuid()

def real(p):
    return Path(os.path.realpath(p))

class Tmp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = real(t.name)

def marker(root, kind='production', rid='r1', fmt=0):
    root.mkdir(parents=True, exist_ok=True)
    (root / paths.MARKER).write_text(json.dumps(dict(schema=1, kind=kind, id=rid, format=fmt)), encoding='utf8')

class DevLocation(Tmp):
    def loc(self, home=None, base=BASE):
        env = {'STUDIO_HOME': str(home)} if home else {}
        return paths.locate(base=base, env=env, tmp=self.tmp / 'tmp')

    def test_default_is_a_marked_sandbox_outside_the_source(self):
        loc = self.loc()
        self.assertEqual((loc.mode, loc.problem), ('dev', ''))
        self.assertEqual(loc.root, real(self.tmp / 'tmp' / f'diyu-studio-sandbox-{UID}' / 'Projects'))
        self.assertEqual(json.loads((loc.root / paths.MARKER).read_text())['kind'], 'sandbox')
        self.assertNotIn(BASE, loc.root.parents)
        self.assertEqual(self.loc().root, loc.root)

    def test_an_ambient_git_placeholder_does_not_close_the_sandbox(self):
        # a host sandbox mounts a read-only .git in the writable roots it hands out (/tmp, --add-dir), above and beside paths
        (self.tmp / '.git').mkdir()
        (self.tmp / 'a').mkdir()
        (self.tmp / 'a' / '.git').write_text('')
        for home in (None, self.tmp / 'a' / 'Projects'):
            loc = self.loc(home)
            self.assertEqual(loc.problem, '', home)
            self.assertIsNotNone(loc.root)

    def test_never_falls_back_to_the_source_projects(self):
        self.loc()
        self.assertFalse((BASE / 'Projects').exists())

    def test_explicit_empty_or_new_directory_becomes_a_sandbox(self):
        new = self.tmp / 'a' / 'Projects'
        self.assertEqual(self.loc(new).root, new)
        empty = self.tmp / 'b'
        empty.mkdir()
        self.assertEqual(self.loc(empty).root, empty)
        self.assertTrue((empty / paths.MARKER).is_file())

    def test_refused_roots_are_closed_with_a_diagnosis(self):
        full = self.tmp / 'full'
        full.mkdir()
        (full / 'x').write_text('data')
        prod = self.tmp / 'prod'
        marker(prod, 'production')
        link = self.tmp / 'link'
        link.symlink_to(self.tmp)
        code = self.tmp / 'code'
        code.mkdir()
        for name in ('studio.py', 'VERSION'):(code / name).write_text('x')
        cases = {
            '非空目录': full, '生产': prod, '生产(子目录)': prod / 'sub', '符号链接': link,
            '源码': BASE / 'Projects', '源码(自身)': BASE, '源码(祖先)': BASE.parent, '源码(代码目录内)': code / 'p',
        }
        for word, path in cases.items():
            loc = self.loc(path)
            self.assertIsNone(loc.root, word)
            self.assertTrue(loc.problem, word)
        self.assertIn('生产', self.loc(prod).problem)
        self.assertIn('链接', self.loc(link).problem)
        self.assertIn('源码', self.loc(BASE / 'Projects').problem)

    def test_old_projects_next_to_the_code_are_only_reported(self):
        base = self.tmp / 'src'
        (base / 'Projects').mkdir(parents=True)
        (base / 'Projects' / 'keep.txt').write_text('old')
        loc = self.loc(base=base)
        self.assertEqual(loc.problem, '')
        self.assertTrue(any('Projects' in n and '迁移' in n for n in loc.notes))
        self.assertEqual([p.name for p in (base / 'Projects').iterdir()], ['keep.txt'])

class RuntimeLocation(Tmp):
    def setUp(self):
        super().setUp()
        self.install = self.tmp / 'Runtime'
        self.base = self.install / 'releases' / '1.0.2-rc.5'
        self.base.mkdir(parents=True)
        (self.base / 'runtime.json').write_text(json.dumps(dict(schema=1, id='1.0.2-rc.5', data_format=2)))
        self.projects = self.tmp / 'Workspace' / 'Projects'

    def bind(self, path=None, **kw):
        path = path or self.projects
        marker(path, **kw)
        (self.install / 'binding.json').write_text(json.dumps(dict(schema=1, projects=str(path), id=kw.get('rid', 'r1'))))

    def loc(self, **env):
        return paths.locate(base=self.base, env=env, tmp=self.tmp / 'tmp')

    def test_unbound_is_closed(self):
        loc = self.loc()
        self.assertEqual(loc.mode, 'runtime')
        self.assertIsNone(loc.root)
        self.assertIn('绑定', loc.problem)

    def test_bound_directory_is_the_only_root(self):
        self.bind()
        loc = self.loc()
        self.assertEqual((loc.root, loc.problem), (real(self.projects), ''))

    def test_environment_cannot_redirect_production(self):
        self.bind()
        other = self.tmp / 'other'
        other.mkdir()
        for value in (str(other), str(self.projects), ''):
            loc = self.loc(STUDIO_HOME=value)
            self.assertIsNone(loc.root)
            self.assertIn('STUDIO_HOME', loc.problem)

    def test_snapshot_outside_releases_is_closed(self):
        self.bind()
        loose = self.tmp / 'loose'
        loose.mkdir()
        (loose / 'runtime.json').write_text('{}')
        loc = paths.locate(base=loose, env={}, tmp=self.tmp)
        self.assertIsNone(loc.root)
        self.assertIn('releases', loc.problem)

    def test_bad_bindings_are_closed(self):
        code = self.tmp / 'checkout'
        code.mkdir()
        for name in ('studio.py', 'VERSION'):(code / name).write_text('x')
        link = self.tmp / 'link'
        self.projects.mkdir(parents=True)
        link.symlink_to(self.projects)
        cases = {
            '安装根内': self.install / 'data', '快照内': self.base / 'data', '工作树内': code / 'Projects',
            '链接': link, '缺失': self.tmp / 'missing',
        }
        for word, path in cases.items():
            if word != '缺失':marker(path)
            (self.install / 'binding.json').write_text(json.dumps(dict(schema=1, projects=str(path), id='r1')))
            loc = self.loc()
            self.assertIsNone(loc.root, word)
            self.assertTrue(loc.problem, word)

    def test_an_ambient_git_placeholder_does_not_close_the_binding(self):
        (self.tmp / '.git').mkdir()
        (self.projects.parent).mkdir(parents=True)
        (self.projects.parent / '.git').write_text('')
        self.bind()
        (self.projects / '.git').write_text('')
        loc = self.loc()
        self.assertEqual((loc.root, loc.problem), (real(self.projects), ''))

    def test_marker_must_match_the_binding(self):
        for kw, word in [(dict(kind='sandbox'), '沙箱'), (dict(rid='other'), '标识')]:
            self.bind(**kw)
            (self.install / 'binding.json').write_text(json.dumps(dict(schema=1, projects=str(self.projects), id='r1')))
            loc = self.loc()
            self.assertIsNone(loc.root, kw)
            self.assertIn(word, loc.problem)
        (self.projects / paths.MARKER).unlink()
        self.assertIn('标记', self.loc().problem)

    def test_newer_data_format_blocks_this_version(self):
        self.bind(fmt=paths.DATA_FORMAT + 1)
        loc = self.loc()
        self.assertIsNone(loc.root)
        self.assertIn('数据格式', loc.problem)

class Authorize(Tmp):
    def runtime(self):
        install = self.tmp / 'Runtime'
        base = install / 'releases' / 'v1'
        base.mkdir(parents=True)
        (base / 'runtime.json').write_text('{}')
        projects = self.tmp / 'Projects'
        marker(projects)
        (install / 'binding.json').write_text(json.dumps(dict(schema=1, projects=str(projects), id='r1')))
        return base, projects

    def test_runtime_accepts_only_direct_children_of_the_bound_root(self):
        base, projects = self.runtime()
        loc = paths.locate(base=base, env={}, tmp=self.tmp)
        ok = projects / 'abcdef123456'
        self.assertEqual(paths.authorize(ok, base=base, loc=loc), real(ok))
        (projects / 'real').mkdir()
        (projects / 'alias').symlink_to(projects / 'real')
        for bad in (projects, projects / 'a' / 'b', self.tmp / 'elsewhere', base / 'p', projects / 'alias',
                    projects / '..' / 'x'):
            with self.assertRaises(ValueError, msg=str(bad)):
                paths.authorize(bad, base=base, loc=loc)

    def test_closed_location_refuses_everything_with_the_diagnosis(self):
        loc = paths.Location('runtime', None, '尚未绑定项目目录', (), None)
        with self.assertRaisesRegex(ValueError, '尚未绑定'):
            paths.authorize(self.tmp / 'x', loc=loc)

    def test_dev_refuses_source_and_production_data(self):
        prod = self.tmp / 'prod'
        marker(prod)
        for bad in (BASE / 'p1', BASE / 'qa' / 'p', BASE, prod / 'abcdef123456'):
            with self.assertRaises(ValueError, msg=str(bad)):
                paths.authorize(bad)
        with self.assertRaisesRegex(ValueError, '沙箱标记'):
            paths.authorize(self.tmp / 'unmarked')       # an existing real project folder is not a sandbox either
        marker(self.tmp / 'sb', 'sandbox')
        self.assertEqual(paths.authorize(self.tmp / 'sb' / 'ok'), real(self.tmp / 'sb' / 'ok'))

    def test_write_targets_stay_out_of_the_code(self):
        prod = self.tmp / 'prod'
        marker(prod)
        for bad in (BASE / 'backup', prod / 'copy'):
            with self.assertRaises(ValueError, msg=str(bad)):
                paths.guard_target(bad)
        self.assertEqual(paths.guard_target(self.tmp / 'backup'), real(self.tmp / 'backup'))

    def test_a_newer_build_raises_the_marker_so_older_builds_stop(self):
        base, projects = self.runtime()
        loc = paths.locate(base=base, env={}, tmp=self.tmp)
        paths.authorize(projects / 'abcdef123456', write=False, base=base, loc=loc)
        self.assertEqual(json.loads((projects / paths.MARKER).read_text())['format'], 0)
        paths.authorize(projects / 'abcdef123456', write=True, base=base, loc=loc)
        self.assertEqual(json.loads((projects / paths.MARKER).read_text())['format'], paths.DATA_FORMAT)

    def test_every_write_into_the_root_records_the_format(self):
        base, projects = self.runtime()
        loc = paths.locate(base=base, env={}, tmp=self.tmp)
        marked = lambda: json.loads((projects / paths.MARKER).read_text())['format']
        paths.guard_target(projects / 'abcdef123456', base=base, loc=loc)   # only a check: it changes nothing
        paths.record_format(self.tmp / 'elsewhere', base=base, loc=loc)    # outside the root: nothing to record
        self.assertEqual(marked(), 0)
        paths.record_format(projects / 'abcdef123456', base=base, loc=loc)  # a restore into the root
        self.assertEqual(marked(), paths.DATA_FORMAT)

class Entrypoints(Tmp):
    def run_py(self, *args, env=None):
        base_env = {'PATH': os.environ['PATH'], 'TMPDIR': str(self.tmp), 'PYTHONDONTWRITEBYTECODE': '1',
                    'PYTHONUTF8': '1', **(env or {})}
        return subprocess.run([sys.executable, *args], cwd=BASE, env=base_env, capture_output=True, text=True)

    def test_cli_defaults_to_the_sandbox_and_leaves_the_source_clean(self):
        r = self.run_py('workspace.py', 'list')
        self.assertEqual((r.returncode, json.loads(r.stdout)), (0, {}), r.stderr)
        self.assertTrue(list(self.tmp.glob('diyu-studio-sandbox-*/Projects/' + paths.MARKER)))
        self.assertFalse((BASE / 'Projects').exists())

    def test_doctor_reports_the_resolution(self):
        r = self.run_py('workspace.py', 'doctor')
        info = json.loads(r.stdout)
        self.assertEqual((r.returncode, info['mode'], info['problem'], info['imports']), (0, 'dev', '', 'ok'), r.stderr)
        self.assertEqual(info['version'], (BASE / 'VERSION').read_text().strip())

    def test_direct_cli_cannot_write_into_the_source(self):
        r = self.run_py('studio.py', str(BASE / 'p1'), 'init', '--title', 't', '--brief', str(BASE / 'sample/brief.md'),
                        '--deliver', 'd', '--accept', 'a', '--use', 'pitch')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('源码', r.stderr)
        self.assertFalse((BASE / 'p1').exists())

    def test_backup_target_inside_the_source_is_refused(self):
        env = {'STUDIO_HOME': str(self.tmp / 'home')}
        made = json.loads(self.run_py('workspace.py', 'new', '--title', 't', '--brief', str(BASE / 'sample/brief.md'),
                                      '--deliver', 'd', '--accept', 'a', '--use', 'pitch', env=env).stdout)
        r = self.run_py('workspace.py', made['id'], 'backup', str(BASE / 'bk'), env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((BASE / 'bk').exists())
        ok = self.run_py('workspace.py', made['id'], 'backup', str(self.tmp / 'bk'), env=env)
        self.assertEqual(ok.returncode, 0, ok.stderr)

class Marking(Tmp):
    def test_a_failed_marking_leaves_no_staging_file_behind(self):
        from unittest import mock
        d = self.tmp / 'root'
        d.mkdir()
        for broken in ('write_text', 'replace'):
            def half_written(self_, *a, **k):                      # the staging file exists and holds some bytes when the write fails
                open(self_, 'w').write('{')
                raise OSError('disk')
            target = mock.patch.object(Path, 'write_text', half_written) if broken == 'write_text' else mock.patch.object(paths.os, 'replace', side_effect=OSError('disk'))
            with target, self.assertRaises(OSError):paths.mark_root(d, 'production')
            self.assertEqual(list(d.iterdir()), [], broken)          # nothing that would make the empty directory look used
        self.assertEqual(paths.mark_root(d, 'production')['kind'], 'production')       # and the same directory can be marked afterwards


if __name__ == '__main__':unittest.main()
