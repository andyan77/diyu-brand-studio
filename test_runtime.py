"""DEV01/DEV04: runtime package whitelist, install, activate, rollback and the isolation of a running snapshot."""
import hashlib, json, os, shutil, stat, subprocess, sys, tempfile, time, unittest, zipfile
from pathlib import Path
from unittest import mock
import paths
from tools import runtime

BASE = Path(__file__).resolve().parent
VERSION = (BASE / 'VERSION').read_text().strip()
GIT_ENV = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull,
           'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}
CLEAN_ENV = {'PATH': os.environ['PATH'], 'TMPDIR': tempfile.gettempdir(), 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'}

def git(cwd, *args):
    return subprocess.run(['git', '-C', str(cwd), *args], env=GIT_ENV, check=True, capture_output=True, text=True).stdout.strip()

def make_source(folder, edit=None):
    """A throw-away git repository holding the files that go into a runtime package, committed once."""
    folder.mkdir(parents=True)
    for rel in (*runtime.SOURCE, *runtime.GENERATED.values()):
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BASE / rel, folder / rel)
    for noise in ('test_x.py', 'CLAUDE.md', 'docs/DEVELOPMENT.md', 'qa/fixtures.py', 'sample/figure.png', 'demo.py'):
        (folder / noise).parent.mkdir(parents=True, exist_ok=True)
        (folder / noise).write_text('not for the runtime')
    if edit:edit(folder)
    git(folder, 'init', '-q')
    git(folder, 'add', '-A')
    git(folder, 'commit', '-q', '-m', 'source')
    return folder

def tree_hash(root, skip=()):
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob('*')):
        rel = p.relative_to(root).as_posix()
        if any(rel.startswith(s) for s in skip):continue
        h.update(rel.encode() + (b'D' if p.is_dir() else hashlib.sha256(p.read_bytes()).digest()))
    return h.hexdigest()

def unseal(folder):
    runtime.unseal(Path(folder))

class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.dir = Path(os.path.realpath(cls.t.name))
        cls.addClassCleanup(cls.t.cleanup)
        cls.addClassCleanup(unseal, cls.dir)
        cls.src_a = make_source(cls.dir / 'srcA')
        cls.src_b = make_source(cls.dir / 'srcB', lambda d: (d / 'requirements.txt').write_text(
            (d / 'requirements.txt').read_text(encoding='utf8') + '# snapshot B\n', encoding='utf8'))
        cls.pkg_a = runtime.build(cls.src_a, cls.dir / 'out')
        cls.pkg_b = runtime.build(cls.src_b, cls.dir / 'out')

    def setUp(self):
        self.n = getattr(Case, 'n', 0) + 1
        Case.n = self.n
        self.root = self.dir / f'install{self.n}'
        self.addCleanup(unseal, self.root)

    def fresh(self, name, edit=None, **kw):
        src = make_source(self.dir / f'{name}{self.n}', edit)
        return src, runtime.build(src, self.dir / 'out', **kw)

    def manifest(self, pkg):
        with zipfile.ZipFile(pkg) as z:return json.loads(z.read('runtime.json'))

    def py(self, cwd, *args, env=None, check=False):
        return subprocess.run([sys.executable, *args], cwd=cwd, env={**CLEAN_ENV, **(env or {})}, capture_output=True, text=True, check=check)

    def older_package(self, version, with_web=True, with_config=False):      # with_config is stated by the caller, not derived from the production version predicate
        with zipfile.ZipFile(self.pkg_a) as z:items = {i.filename: z.read(i.filename) for i in z.infolist()}
        manifest = json.loads(items['runtime.json'])
        if with_web:
            for name in sorted(runtime.RETIRED):
                items[name] = f'# {name} of an older version'.encode()
                manifest['files'][name] = hashlib.sha256(items[name]).hexdigest()
        if not with_config:                                 # the memory-boundary config first shipped in rc.9
            items.pop(runtime.BOUNDARY);manifest['files'].pop(runtime.BOUNDARY)
        items['VERSION'] = (version + '\n').encode()
        manifest['files']['VERSION'] = hashlib.sha256(items['VERSION']).hexdigest()
        manifest['version'] = version
        manifest['id'] = f"{version}+cand.{manifest['commit'][:12]}"
        items['runtime.json'] = json.dumps(manifest).encode()
        out = self.dir / f'older{self.n}-{version}-{with_web}.zip'
        with zipfile.ZipFile(out, 'w') as z:
            for n, d in items.items():z.writestr(n, d)
        return out

class Package(Case):
    def test_whitelist_only(self):
        with zipfile.ZipFile(self.pkg_a) as z:names = set(z.namelist())
        self.assertEqual(names, {*runtime.SOURCE, *runtime.GENERATED, 'runtime.json'})
        for bad in ('.git', '.claude', 'CLAUDE.md', 'test_', 'qa/', 'sample/', 'reports', 'docs/', 'demo', 'tools/', 'Projects', '.agents/skills/x'):
            self.assertFalse([n for n in names if bad in n], bad)
        for rel in runtime.SOURCE:
            self.assertTrue((BASE / rel).is_file(), rel)
        with zipfile.ZipFile(self.pkg_a) as z:
            self.assertEqual(z.read('AGENTS.md'), (BASE / 'runtime_templates/instructions.md').read_bytes())
            self.assertEqual(z.read('.agents/skills/visual-studio/SKILL.md'), (BASE / 'runtime_templates/visual-studio.skill.md').read_bytes())

    def test_manifest_records_commit_and_hashes(self):
        m = self.manifest(self.pkg_a)
        commit = git(self.src_a, 'rev-parse', 'HEAD')
        self.assertEqual((m['version'], m['channel'], m['commit'], m['tag']), (VERSION, 'candidate', commit, None))
        self.assertEqual(m['id'], f'{VERSION}+cand.{commit[:12]}')
        self.assertEqual(m['data_format'], paths.DATA_FORMAT)
        with zipfile.ZipFile(self.pkg_a) as z:
            self.assertEqual(m['files'], {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if n != 'runtime.json'})
        self.assertNotEqual(self.manifest(self.pkg_b)['id'], m['id'])

    def test_same_commit_builds_the_same_bytes(self):
        again = runtime.build(self.src_a, self.dir / 'again')
        self.assertEqual(again.read_bytes(), self.pkg_a.read_bytes())

    def test_candidate_needs_a_committed_tree(self):
        src, _ = self.fresh('dirty')
        (src / 'archive.py').write_text('changed')
        with self.assertRaisesRegex(ValueError, '未提交'):
            runtime.build(src, self.dir / 'o2')
        (src / 'archive.py').write_text((BASE / 'archive.py').read_text())
        (src / 'untracked.txt').write_text('x')
        self.assertTrue(runtime.build(src, self.dir / 'o3').is_file())

    def test_release_needs_clean_tree_and_matching_tag(self):
        src, _ = self.fresh('rel')
        with self.assertRaisesRegex(ValueError, '标签'):
            runtime.build(src, self.dir / 'o4', release=True)
        git(src, 'tag', f'v{VERSION}')
        (src / 'untracked.txt').write_text('x')
        with self.assertRaisesRegex(ValueError, '未提交|干净'):
            runtime.build(src, self.dir / 'o4', release=True)
        (src / 'untracked.txt').unlink()
        m = self.manifest(runtime.build(src, self.dir / 'o4', release=True))
        self.assertEqual((m['channel'], m['id'], m['tag']), ('release', VERSION, f'v{VERSION}'))

    def test_a_different_commit_under_the_same_tag_is_a_different_tag_target(self):
        src, _ = self.fresh('moved')
        git(src, 'tag', f'v{VERSION}')
        (src / 'VERSION').write_text(VERSION + '\n')
        (src / 'requirements.txt').write_text('# later\n')
        git(src, 'commit', '-qam', 'later')
        with self.assertRaisesRegex(ValueError, '标签'):
            runtime.build(src, self.dir / 'o5', release=True)

    def tamper(self, name, mutate):
        out = self.dir / f'tampered-{name}.zip'
        with zipfile.ZipFile(self.pkg_a) as z:
            items = {i.filename: z.read(i.filename) for i in z.infolist()}
        items = mutate(items) or items
        with zipfile.ZipFile(out, 'w') as z:
            for n, data in items.items():
                if isinstance(data, zipfile.ZipInfo):continue
                z.writestr(n, data)
        return out

    def test_verify_rejects_damaged_or_unsafe_packages(self):
        manifest = lambda items: json.loads(items['runtime.json'])
        def change(items):items['archive.py'] += b'#'
        def extra(items):items['extra.py'] = b'x'
        def missing(items):items.pop('benchmark.py')
        def traversal(items):items['../escape.py'] = b'x'
        def absolute(items):items['/abs.py'] = b'x'
        def mislabeled(items):
            m = manifest(items);m['id'] = '9.9.9';items['runtime.json'] = json.dumps(m).encode()
        def forged_hash(items):
            m = manifest(items);m['files']['archive.py'] = '0' * 64;items['runtime.json'] = json.dumps(m).encode()
        for name, mutate in dict(change=change, extra=extra, missing=missing, traversal=traversal,
                                 absolute=absolute, mislabeled=mislabeled, forged_hash=forged_hash).items():
            with self.assertRaises(ValueError, msg=name):
                runtime.verify(self.tamper(name, mutate))
        link = self.dir / 'symlink.zip'
        with zipfile.ZipFile(self.pkg_a) as z, zipfile.ZipFile(link, 'w') as out:
            for i in z.infolist():out.writestr(i, z.read(i.filename))
            info = zipfile.ZipInfo('evil')
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            out.writestr(info, '/etc/passwd')
        with self.assertRaises(ValueError):runtime.verify(link)
        self.assertEqual(runtime.verify(self.pkg_a)['id'], self.manifest(self.pkg_a)['id'])

class Lifecycle(Case):
    def start(self, pkg=None, sha256=None):
        self.projects = self.dir / f'Projects{self.n}'
        runtime.bind(self.root, self.projects)
        return runtime.install(pkg or self.pkg_a, self.root, sha256=sha256)

    def leftovers(self):
        return [p.name for p in (self.root / 'releases').iterdir() if p.name.startswith('.')]

    def test_install_does_not_activate_and_seals_the_snapshot(self):
        rid = self.start()
        self.assertEqual(rid, self.manifest(self.pkg_a)['id'])
        self.assertFalse((self.root / 'current').exists())
        release = self.root / 'releases' / rid
        self.assertFalse(os.access(release / 'archive.py', os.W_OK))
        self.assertFalse(os.access(release, os.W_OK))
        self.assertEqual(self.leftovers(), [])
        before = tree_hash(release)
        self.assertEqual(runtime.install(self.pkg_a, self.root), rid)
        self.assertEqual(tree_hash(release), before)

    def test_drill_install_a_build_b_activate_and_roll_back(self):
        a = self.start()
        runtime.activate(a, self.root)
        current = self.root / 'current'
        self.assertEqual(os.path.realpath(current), str(self.root / 'releases' / a))
        made = json.loads(self.py(current, 'workspace.py', 'new', '--title', 'T', '--brief', str(BASE / 'sample/brief.md'),
                                  '--deliver', 'd', '--accept', 'a', '--use', 'pitch', check=True).stdout)
        pid = made['id']
        data = tree_hash(self.projects)
        b = runtime.install(self.pkg_b, self.root)
        self.assertNotEqual(a, b)
        self.assertEqual(os.path.realpath(current), str(self.root / 'releases' / a))
        switched = runtime.activate(b, self.root)
        self.assertEqual((switched['was'], switched['current']), (a, b))       # the one place the version just left is shown
        self.assertEqual(os.path.realpath(current), str(self.root / 'releases' / b))
        self.assertEqual(json.loads(self.py(current, 'workspace.py', pid, 'status', check=True).stdout)['revision'], made['revision'])
        runtime.rollback(switched['was'], self.root)
        self.assertEqual(os.path.realpath(current), str(self.root / 'releases' / a))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['binding.json', 'current', 'releases'])   # no record that could go stale
        self.assertEqual(tree_hash(self.projects), data)
        self.assertNotIn('snapshot B', (self.root / 'releases' / a / 'requirements.txt').read_text(encoding='utf8'))
        self.assertIn('snapshot B', (self.root / 'releases' / b / 'requirements.txt').read_text(encoding='utf8'))

    def test_rollback_goes_only_to_an_installed_version_that_is_named(self):
        a = self.start()
        runtime.activate(a, self.root)
        with self.assertRaisesRegex(ValueError, '尚未安装'):runtime.rollback('1.0.2-rc.5+cand.000000000000', self.root)
        self.assertEqual(runtime.rollback(a, self.root), dict(current=a, changed=False))     # already there: nothing to do
        with self.assertRaises(SystemExit):runtime.main(['rollback', '--root', str(self.root)])   # a version must be named

    def test_rollback_reaches_an_older_snapshot_that_still_carries_the_retired_web_files(self):
        old_id = self.start(self.older_package('1.0.2-rc.7'))
        new_id = runtime.install(self.pkg_b, self.root)
        runtime.activate(new_id, self.root)
        self.assertEqual(runtime.rollback(old_id, self.root)['current'], old_id)      # the current tool accepts the older shape
        self.assertEqual(runtime.activate(new_id, self.root)['current'], new_id)      # and forward again
        self.assertEqual(runtime.verify(self.older_package('1.0.1'))['version'], '1.0.1')

    def test_the_memory_boundary_config_is_required_from_rc9_on_and_absent_before(self):
        old_id = self.start(self.older_package('1.0.2-rc.8', with_web=False))      # RC8 has no .codex/config.toml: going back to it must work
        new_id = runtime.install(self.pkg_b, self.root)
        runtime.activate(new_id, self.root)
        self.assertEqual(runtime.rollback(old_id, self.root)['current'], old_id)
        self.assertEqual(runtime.activate(new_id, self.root)['current'], new_id)
        with zipfile.ZipFile(self.pkg_a) as z:items = {i.filename: z.read(i.filename) for i in z.infolist()}
        for version, carries in (('1.0.2-rc.8', True), ('1.0.2-rc.9', False), ('1.0.2', False)):      # carried too early, or missing since
            bad = json.loads(items['runtime.json']);bad['version'] = version
            if not carries:bad['files'].pop(runtime.BOUNDARY)
            with self.assertRaisesRegex(ValueError, '固定集合', msg=version):runtime._shape(bad)

    def test_the_retired_web_files_are_only_accepted_from_versions_that_shipped_them(self):
        for version, with_config in (('1.0.2-rc.8', False), ('1.0.2-rc.9', True), ('1.0.2', True), ('1.0.3-rc.1', True)):
            with self.assertRaisesRegex(ValueError, '固定集合', msg=version):runtime.verify(self.older_package(version, with_config=with_config))
        with zipfile.ZipFile(self.older_package('1.0.2-rc.7')) as z:items = {i.filename: z.read(i.filename) for i in z.infolist()}
        for partial in (['app.py'], ['app.py', 'forms.py'], ['other.py']):            # not half of it, and not anything else
            bad = json.loads(items['runtime.json'])
            bad['files'] = {k: v for k, v in bad['files'].items() if k not in runtime.RETIRED}
            for name in partial:bad['files'][name] = hashlib.sha256(b'x').hexdigest()
            with self.assertRaisesRegex(ValueError, '固定集合'):runtime._shape(bad)

    def test_a_damaged_package_is_rejected_and_nothing_changes(self):
        a = self.start()
        runtime.activate(a, self.root)
        bad = self.dir / f'bad{self.n}.zip'
        with zipfile.ZipFile(self.pkg_b) as z:items = {i.filename: z.read(i.filename) for i in z.infolist()}
        items['archive.py'] += b'#'
        with zipfile.ZipFile(bad, 'w') as z:
            for n, d in items.items():z.writestr(n, d)
        before = tree_hash(self.root)
        with self.assertRaises(ValueError):runtime.install(bad, self.root)
        self.assertEqual(tree_hash(self.root), before)
        self.assertEqual(self.leftovers(), [])

    def test_a_package_that_cannot_start_never_reaches_releases(self):
        _, pkg = self.fresh('broken', lambda d: (d / 'workspace.py').write_text('def broken(:\n'))
        a = self.start()
        with self.assertRaisesRegex(ValueError, '启动检查'):
            runtime.install(pkg, self.root)
        self.assertEqual(sorted(p.name for p in (self.root / 'releases').iterdir()), [a])

    def test_same_version_with_different_content_is_refused(self):
        src, pkg = self.fresh('official', None)
        git(src, 'tag', f'v{VERSION}')
        first = runtime.build(src, self.dir / 'rel1', release=True)
        (src / 'requirements.txt').write_text('# other\n')
        git(src, 'commit', '-qam', 'other')
        git(src, 'tag', '-f', f'v{VERSION}')
        second = runtime.build(src, self.dir / 'rel2', release=True)
        self.assertEqual(self.manifest(first)['id'], self.manifest(second)['id'])
        digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        self.start(first, digest(first))
        before = tree_hash(self.root / 'releases')
        with self.assertRaisesRegex(ValueError, '拒绝覆盖'):
            runtime.install(second, self.root, sha256=digest(second))
        self.assertEqual(tree_hash(self.root / 'releases'), before)

    def test_a_formal_package_installs_only_against_a_trusted_digest(self):
        src, _ = self.fresh('trusted', None)
        git(src, 'tag', f'v{VERSION}')
        pkg = runtime.build(src, self.dir / 'rel3', release=True)
        digest = hashlib.sha256(pkg.read_bytes()).hexdigest()
        runtime.bind(self.root, self.dir / f'Projects{self.n}')
        for given, word in ((None, '--sha256'), ('0' * 64, '摘要')):
            with self.assertRaisesRegex(ValueError, word):runtime.install(pkg, self.root, sha256=given)
            self.assertFalse((self.root / 'releases').exists() and list((self.root / 'releases').iterdir()))
        self.assertEqual(runtime.install(pkg, self.root, sha256=digest.upper()), VERSION)
        self.assertEqual(runtime.install(self.pkg_a, self.root), self.manifest(self.pkg_a)['id'])   # a candidate needs none

    def test_a_package_cannot_vouch_for_itself(self):
        # a self-consistent forgery: an extra development file listed in the manifest, and a candidate relabelled as formal
        with zipfile.ZipFile(self.pkg_a) as z:items = {i.filename: z.read(i.filename) for i in z.infolist()}
        manifest = json.loads(items['runtime.json'])
        items['demo.py'] = b'print("not part of the runtime")'
        manifest['files']['demo.py'] = hashlib.sha256(items['demo.py']).hexdigest()
        items['runtime.json'] = json.dumps(manifest).encode()
        extra = self.dir / f'extra{self.n}.zip'
        with zipfile.ZipFile(extra, 'w') as z:
            for n, d in items.items():z.writestr(n, d)
        with self.assertRaisesRegex(ValueError, '固定集合'):runtime.verify(extra)
        runtime.bind(self.root, self.dir / f'Projects{self.n}')
        with self.assertRaisesRegex(ValueError, '固定集合'):runtime.install(extra, self.root)
        manifest = json.loads(items['runtime.json'])
        del manifest['files']['demo.py'];del items['demo.py']
        manifest.update(channel='release', id=manifest['version'], tag='v' + manifest['version'])
        items['runtime.json'] = json.dumps(manifest).encode()
        formal = self.dir / f'formal{self.n}.zip'
        with zipfile.ZipFile(formal, 'w') as z:
            for n, d in items.items():z.writestr(n, d)
        runtime.verify(formal)                       # internally consistent, which is all a package can prove about itself
        with self.assertRaisesRegex(ValueError, '--sha256'):runtime.install(formal, self.root)
        self.assertFalse((self.root / 'releases').exists() and list((self.root / 'releases').iterdir()))

    def test_activation_applies_the_manifest_rules_again(self):
        a = self.start()
        snap = self.root / 'releases' / a
        unseal(snap)
        manifest = json.loads((snap / 'runtime.json').read_text(encoding='utf8'))
        (snap / 'demo.py').write_text('x')
        manifest['files']['demo.py'] = hashlib.sha256(b'x').hexdigest()
        (snap / 'runtime.json').write_text(json.dumps(manifest), encoding='utf8')
        with self.assertRaisesRegex(ValueError, '固定集合'):runtime.activate(a, self.root)
        self.assertFalse((self.root / 'current').exists())

    def test_a_package_missing_a_required_dependency_never_reaches_releases(self):
        interpreter = self.dir / f'no-site{self.n}'
        interpreter.write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "$@"\n')   # no site-packages: Pillow cannot be imported
        interpreter.chmod(0o700)
        runtime.bind(self.root, self.dir / f'Projects{self.n}')
        with self.assertRaisesRegex(ValueError, '启动检查'):
            runtime.install(self.pkg_a, self.root, str(interpreter))
        self.assertEqual(list((self.root / 'releases').iterdir()), [])

    def test_an_interrupt_right_after_the_pointer_moved_leaves_nothing_inconsistent(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        runtime.activate(b, self.root)
        _, pkg = self.fresh('fourth', lambda d: (d / 'requirements.txt').write_text('# fourth\n'))
        c = runtime.install(pkg, self.root)
        real = os.replace
        def interrupt_after_pointer(src, dst, *args, **kw):
            real(src, dst, *args, **kw)
            if Path(dst).name == 'current':raise KeyboardInterrupt
        from unittest import mock
        with mock.patch('tools.runtime.os.replace', interrupt_after_pointer), self.assertRaises(KeyboardInterrupt):
            runtime.activate(c, self.root)
        self.assertEqual(runtime.status(self.root)['current'], c)       # the pointer is the whole truth
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['binding.json', 'current', 'releases'])
        runtime.rollback(b, self.root)                                  # going back by name works, whatever was interrupted
        self.assertEqual(runtime.status(self.root)['current'], b)

    def test_nothing_after_the_pointer_swap_can_make_a_switch_report_failure(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        committed, real_replace = [], os.replace
        def replace(src, dst, *args, **kw):
            real_replace(src, dst, *args, **kw)
            if Path(dst).name == 'current':committed.append(1)
        def broken_once_committed(name):
            real = getattr(os, name)
            def call(*args, **kw):
                if committed:raise OSError(5, f'injected I/O error in os.{name}')   # any filesystem call made after the commit
                return real(*args, **kw)
            return call
        from unittest import mock
        import contextlib
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch('tools.runtime.os.replace', replace))
            for name in ('stat', 'lstat', 'unlink', 'readlink', 'symlink', 'rmdir', 'scandir', 'open'):
                stack.enter_context(mock.patch(f'os.{name}', broken_once_committed(name)))
            result = runtime.activate(b, self.root)
        self.assertEqual((result['current'], result['was'], result['changed']), (b, a, True))
        self.assertEqual(runtime.status(self.root)['current'], b)

    def test_a_failed_switch_shows_the_original_error_even_when_cleanup_fails_too(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        real_replace, real_unlink = os.replace, Path.unlink
        def fail_on_pointer(src, dst, *args, **kw):
            if Path(dst).name == 'current':raise OSError(5, 'injected replace failure')
            return real_replace(src, dst, *args, **kw)
        def unlink(self_, *args, **kw):
            if self_.name == '.current.new':raise OSError(13, 'injected cleanup failure')
            return real_unlink(self_, *args, **kw)
        from unittest import mock
        with mock.patch('tools.runtime.os.replace', fail_on_pointer), mock.patch.object(Path, 'unlink', unlink), \
             self.assertRaisesRegex(OSError, 'injected replace failure'):
            runtime.activate(b, self.root)
        self.assertEqual(runtime.status(self.root)['current'], a)
        self.assertTrue((self.root / '.current.new').is_symlink())      # the leftover is harmless ...
        runtime.activate(b, self.root)                                   # ... and the next switch clears it
        self.assertFalse((self.root / '.current.new').is_symlink())
        self.assertEqual(runtime.status(self.root)['current'], b)

    def test_rollback_applies_every_check_activate_applies(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        runtime.activate(b, self.root)
        holder = subprocess.Popen(['sleep', '30'], cwd=self.root / 'current')
        try:
            with self.assertRaisesRegex(ValueError, str(holder.pid)):runtime.rollback(a, self.root)      # still in use
        finally:
            holder.kill();holder.wait()
        unseal(self.root / 'releases' / a)
        (self.root / 'releases' / a / 'requirements.txt').write_text('tampered', encoding='utf8')
        with self.assertRaisesRegex(ValueError, '已变更'):runtime.rollback(a, self.root)                 # damaged snapshot
        self.assertEqual(runtime.status(self.root)['current'], b)

    def test_install_reads_the_package_once(self):
        runtime.bind(self.root, self.dir / f'Projects{self.n}')
        reads, real = [], Path.read_bytes
        def counting(self_, *a, **kw):
            if self_ == self.pkg_a:reads.append(1)
            return real(self_, *a, **kw)
        from unittest import mock
        with mock.patch.object(Path, 'read_bytes', counting):runtime.install(self.pkg_a, self.root)
        self.assertEqual(len(reads), 1)

    def test_the_occupancy_check_comes_after_the_start_check(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        holders, real = [], runtime._doctor
        def doctor_then_a_session_appears(path, python):
            info = real(path, python)
            holders.append(subprocess.Popen(['sleep', '30'], cwd=self.root / 'current'))   # started while the start check ran
            return info
        from unittest import mock
        try:
            with mock.patch('tools.runtime._doctor', doctor_then_a_session_appears), self.assertRaisesRegex(ValueError, '仍有进程'):
                runtime.activate(b, self.root)
        finally:
            for h in holders:h.kill();h.wait()
        self.assertEqual(runtime.status(self.root)['current'], a)

    def test_reinstalling_a_package_applies_the_same_start_check(self):
        a = self.start()
        info = runtime._doctor(self.root / 'releases' / a, None)
        from unittest import mock
        with mock.patch('tools.runtime._doctor', lambda path, python: {k: v for k, v in info.items() if k != 'startup'}):
            with self.assertRaisesRegex(ValueError, '启动检查'):runtime.install(self.pkg_a, self.root)   # same id already installed
        self.assertEqual(runtime.install(self.pkg_a, self.root), a)

    def test_a_failed_pointer_swap_changes_nothing(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        runtime.activate(b, self.root)
        _, pkg = self.fresh('third', lambda d: (d / 'requirements.txt').write_text('# third\n'))
        c = runtime.install(pkg, self.root)
        before = tree_hash(self.root)
        real = os.replace
        def fail_on_pointer(src, dst, *args, **kw):
            if Path(dst).name == 'current':raise OSError('injected')
            return real(src, dst, *args, **kw)
        from unittest import mock
        with mock.patch('tools.runtime.os.replace', fail_on_pointer), self.assertRaises(OSError):runtime.activate(c, self.root)
        self.assertEqual(runtime.status(self.root)['current'], b)
        self.assertEqual(tree_hash(self.root), before)                   # not even a leftover temporary link
        runtime.rollback(a, self.root)
        self.assertEqual(runtime.status(self.root)['current'], a)

    def test_a_package_whose_start_check_does_not_report_is_not_installed(self):
        _, old = self.fresh('oldstart', lambda d: (d / 'paths.py').write_text(
            (d / 'paths.py').read_text(encoding='utf8').replace("    info['startup'] = '；'.join(startup)\n", '')))
        runtime.bind(self.root, self.dir / f'Projects{self.n}')
        with self.assertRaisesRegex(ValueError, '启动检查'):runtime.install(old, self.root)
        self.assertEqual(list((self.root / 'releases').iterdir()), [])

    def test_a_restored_project_records_the_format_so_older_versions_stop(self):
        a = self.start()
        runtime.activate(a, self.root)
        made = json.loads(self.py(self.root / 'current', 'workspace.py', 'new', '--title', 'T', '--brief', str(BASE / 'sample/brief.md'),
                                  '--deliver', 'd', '--accept', 'a', '--use', 'pitch', check=True).stdout)
        backup = self.dir / f'bk{self.n}'
        self.py(self.root / 'current', 'workspace.py', made['id'], 'backup', str(backup), check=True)
        fresh = self.dir / f'Fresh{self.n}'
        runtime.bind(self.root, fresh, rebind=True)                 # a new, empty binding starts at format 0
        self.assertEqual(json.loads((fresh / paths.MARKER).read_text())['format'], 0)
        self.assertNotEqual(self.py(self.root / 'current', 'workspace.py', 'restore', str(self.dir / 'no-such-backup')).returncode, 0)
        self.assertEqual(json.loads((fresh / paths.MARKER).read_text())['format'], 0)   # a refused restore records nothing
        self.py(self.root / 'current', 'workspace.py', 'restore', str(backup), check=True)
        self.assertEqual(json.loads((fresh / paths.MARKER).read_text())['format'], paths.DATA_FORMAT)
        _, old = self.fresh('oldformat2', lambda d: (d / 'paths.py').write_text(
            (d / 'paths.py').read_text(encoding='utf8').replace('DATA_FORMAT = 2 ', 'DATA_FORMAT = 1 ')))
        older = runtime.install(old, self.root)
        with self.assertRaisesRegex(ValueError, '数据格式'):runtime.activate(older, self.root)

    def test_a_relative_launch_still_counts_as_using_the_snapshot(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        for ref in (f'releases/{a}/archive.py', 'current/archive.py'):
            holder = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)', ref], cwd=self.root)
            try:
                with self.assertRaisesRegex(ValueError, str(holder.pid), msg=ref):runtime.activate(b, self.root)
            finally:
                holder.kill();holder.wait()
        runtime.activate(b, self.root)

    def test_activation_refuses_while_the_old_snapshot_is_in_use(self):
        a = self.start()
        runtime.activate(a, self.root)
        b = runtime.install(self.pkg_b, self.root)
        holder = subprocess.Popen(['sleep', '30'], cwd=self.root / 'current')
        try:
            with self.assertRaisesRegex(ValueError, str(holder.pid)):
                runtime.activate(b, self.root)
            self.assertEqual(os.path.realpath(self.root / 'current'), str(self.root / 'releases' / a))
        finally:
            holder.kill();holder.wait()
        runtime.activate(b, self.root)
        self.assertEqual(os.path.realpath(self.root / 'current'), str(self.root / 'releases' / b))

    def test_incompatible_data_format_blocks_the_switch(self):
        a = self.start()
        runtime.activate(a, self.root)
        self.py(self.root / 'current', 'workspace.py', 'new', '--title', 'T', '--brief', str(BASE / 'sample/brief.md'),
                '--deliver', 'd', '--accept', 'a', '--use', 'pitch', check=True)
        self.assertEqual(json.loads((self.projects / paths.MARKER).read_text())['format'], paths.DATA_FORMAT)
        _, old = self.fresh('oldformat', lambda d: (d / 'paths.py').write_text(
            (d / 'paths.py').read_text(encoding='utf8').replace('DATA_FORMAT = 2 ', 'DATA_FORMAT = 1 ')))
        older = runtime.install(old, self.root)
        data = tree_hash(self.projects)
        with self.assertRaisesRegex(ValueError, '数据格式'):
            runtime.activate(older, self.root)
        self.assertEqual(os.path.realpath(self.root / 'current'), str(self.root / 'releases' / a))
        self.assertEqual(tree_hash(self.projects), data)

    def test_activation_needs_a_binding_and_an_installed_version(self):
        runtime.install(self.pkg_a, self.root)
        with self.assertRaisesRegex(ValueError, '绑定'):
            runtime.activate(self.manifest(self.pkg_a)['id'], self.root)
        with self.assertRaises(ValueError):runtime.activate('9.9.9', self.root)
        self.assertFalse((self.root / 'current').exists())

    def test_binding_refuses_source_and_nonempty_unmarked_directories(self):
        for bad in (BASE / 'Projects', self.dir / 'srcA' / 'data', self.root / 'inside'):
            with self.assertRaises(ValueError, msg=str(bad)):runtime.bind(self.root, bad)
        full = self.dir / 'legacy'
        full.mkdir()
        (full / 'old.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, '非空'):runtime.bind(self.root, full)
        self.assertEqual([p.name for p in full.iterdir()], ['old.json'])
        runtime.bind(self.root, self.dir / 'P1')
        with self.assertRaisesRegex(ValueError, '改绑'):runtime.bind(self.root, self.dir / 'P2')
        self.assertFalse((self.dir / 'P2').exists())
        runtime.bind(self.root, self.dir / 'P2', rebind=True)

STUB_CODEX = """#!/bin/sh
# stands in for the Codex CLI: answers the two questions the launcher asks, and records how a session was started
case "$1" in
  --version) echo "codex-cli 0.0.0-test"; exit 0;;
  login) if [ "$2" = status ]; then if [ -f "$CODEX_HOME/auth.json" ]; then echo "Logged in"; exit 0; fi; echo "Not logged in"; exit 1; fi;;
esac
if [ -n "$STUB_LOG" ]; then { printf '%s\\n' "$@"; echo "--env--"; env | sort; } > "$STUB_LOG"; fi
exit 0
"""

class Launch(Case):
    """D-01 and D-02 of the RC6 audit: a session opens on the snapshot itself, and the snapshot runs under the interpreter the deployment named."""
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('STUDIO_HOME', None)     # the developer isolation sets it; a live session must not inherit it, and launch refuses when it is set
        for k in ('CODEX_HOME', 'OPENAI_API_KEY', 'CODEX_API_KEY', 'STUDIO_PYTHON'):os.environ.pop(k, None)
        self.bin = self.dir / f'bin{self.n}'
        self.bin.mkdir()
        self.codex = self.bin / 'codex'
        self.codex.write_text(STUB_CODEX)
        self.codex.chmod(0o755)
        os.environ['PATH'] = f'{self.bin}{os.pathsep}{os.environ["PATH"]}'

    def venv_python(self, tag='', prefix=''):
        """A python reached through a link, as a venv's is: the recorded path must stay the link, not the file behind it
        (a venv's python only finds its packages when started by that path). The file behind it hands over to this
        interpreter, after `prefix` (shell words, e.g. an environment assignment)."""
        real = self.dir / f'real{tag}{self.n}' / 'python'
        real.parent.mkdir(parents=True)
        real.write_text(f'#!/bin/sh\n{prefix}exec "{sys.executable}" "$@"\n')
        real.chmod(0o755)
        link = self.dir / f'venv{tag}{self.n}' / 'bin' / 'python'
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        return str(link)

    def pillow_gap(self, what):
        """A directory to put on PYTHONPATH: the real Pillow with one codec gap, which `import PIL` cannot show. Applied the way a
        site-wide customisation is, so the product's own check runs against the real library. what: 'decode' (WebP cannot be read)
        or 'encode' (WebP can be read but not written, which the product never needs)."""
        d = self.dir / f'gap-{what}{self.n}'
        d.mkdir()
        (d / 'sitecustomize.py').write_text({
            'decode': "import PIL.Image as I\n_open = I.open\n"
                      "def open(fp, *a, **k):\n    im = _open(fp, *a, **k)\n"
                      "    if im.format == 'WEBP':raise OSError('webp decoder not available')\n    return im\n"
                      "I.open = open\n",
            'encode': "import PIL.Image as I\n_save = I.Image.save\n"
                      "def save(self, fp, format=None, **kw):\n"
                      "    if format == 'WEBP':raise OSError('webp encoder not available')\n    return _save(self, fp, format, **kw)\n"
                      "I.Image.save = save\n"}[what])
        return d

    def live(self, python=None):
        self.projects = self.dir / f'Projects{self.n}'
        runtime.bind(self.root, self.projects, python=python or self.venv_python('live'), codex_home=self.dir / f'CodexHome{self.n}')
        rid = runtime.install(self.pkg_a, self.root)
        runtime.activate(rid, self.root)
        return rid

    def test_the_session_root_is_the_snapshot_never_the_link(self):
        rid = self.live()
        self.assertTrue((self.root / 'current').is_symlink())
        argv, env = runtime.launch_plan(self.root, ['exec', '--json', '-'])
        self.assertEqual(argv, [str(self.codex), '-C', str(self.root / 'releases' / rid), '-s', 'workspace-write', '--add-dir', str(self.projects), 'exec', '--json', '-'])
        self.assertNotIn('current', Path(argv[2]).parts)
        self.assertFalse(Path(argv[2]).is_symlink())

    def test_the_resolved_path_survives_a_link_above_the_install_root(self):
        rid = self.live()
        alias = self.dir / f'alias{self.n}'
        alias.symlink_to(self.root)
        argv, _ = runtime.launch_plan(alias)
        self.assertEqual(argv[2], str(self.root / 'releases' / rid))

    def test_the_bound_interpreter_reaches_the_session_by_its_absolute_path_exactly_as_given(self):
        py = self.venv_python('odd:name')                            # a directory name a PATH entry could not carry
        self.live(python=py)
        self.assertEqual(json.loads((self.root / 'binding.json').read_text(encoding='utf8'))['python'], py)
        _, env = runtime.launch_plan(self.root)
        self.assertEqual(env['STUDIO_PYTHON'], py)
        self.assertEqual(env['PATH'], os.environ['PATH'])           # no command name is being redirected
        self.assertEqual(runtime.status(self.root)['python'], py)
        shown = subprocess.run(['sh', '-c', '"$STUDIO_PYTHON" -c "import sys; print(sys.version_info[:2] >= (3, 11))"'],
                               env=env, capture_output=True, text=True)
        self.assertEqual(shown.stdout.strip(), 'True')              # and a shell runs it the way the skill writes it

    def test_binding_refuses_a_pillow_that_imports_but_cannot_decode_a_kind_the_checks_accept(self):
        py = self.venv_python('c', prefix=f'PYTHONPATH="{self.pillow_gap("decode")}" ')
        with self.assertRaisesRegex(ValueError, 'WEBP 无法解码'):
            runtime.bind(self.root, self.dir / f'Projects{self.n}', python=py)
        self.assertFalse(self.root.exists())

    def test_a_pillow_that_only_cannot_encode_is_fine_because_the_product_never_encodes(self):
        py = self.venv_python('e', prefix=f'PYTHONPATH="{self.pillow_gap("encode")}" ')
        self.assertEqual(runtime.bind(self.root, self.dir / f'Projects{self.n}', python=py)['python'], py)

    def test_the_install_start_check_refuses_the_decode_gap_too(self):
        py = self.venv_python('d', prefix=f'PYTHONPATH="{self.pillow_gap("decode")}" ')
        runtime.bind(self.root, self.dir / f'Projects{self.n}')
        with self.assertRaisesRegex(ValueError, '启动检查未通过.*图片解码不可用.*WEBP'):runtime.install(self.pkg_a, self.root, py)
        self.assertEqual(list((self.root / 'releases').iterdir()), [])

    def test_the_decode_samples_cover_exactly_the_kinds_the_checks_accept(self):
        import quality
        self.assertEqual(set(quality.SAMPLES), set(quality.FORMATS.values()))
        self.assertIsNone(quality.image_decode_error())

    def test_a_decode_gap_is_told_with_the_bound_interpreter_and_a_corrupt_image_is_not_blamed_on_it(self):
        py = self.venv_python()
        rid = self.live(python=py)
        code = ("import base64, io, quality\n"
                "for label, blob, kind in (('webp', base64.b64decode(quality.SAMPLES['WEBP']), 'WEBP'), ('png', base64.b64decode(quality.SAMPLES['PNG']), 'PNG'),"
                " ('corrupt', b'not an image', 'PNG')):\n"
                "    try: print(label, 'OK', quality.image_check(io.BytesIO(blob), kind))\n"
                "    except ValueError as e: print(label, 'ERR', e)\n")
        snap = self.root / 'releases' / rid
        lines = self.py(snap, '-c', code, env={'PYTHONPATH': str(self.pillow_gap('decode'))}, check=True).stdout.splitlines()
        self.assertTrue(lines[0].startswith('webp ERR') and py in lines[0] and 'WEBP' in lines[0], lines[0])      # valid image, interpreter at fault
        healthy = self.py(snap, '-c', code, check=True).stdout.splitlines()
        self.assertTrue(healthy[0].startswith('webp OK') and healthy[1].startswith('png OK'), healthy)
        self.assertTrue(healthy[2].startswith('corrupt ERR') and py not in healthy[2], healthy[2])                  # the image is at fault, nothing to blame on the interpreter

    def test_binding_refuses_a_program_that_only_exits_zero(self):
        with self.assertRaisesRegex(ValueError, '解释器须是'):
            runtime.bind(self.root, self.dir / f'Projects{self.n}', python='/bin/true')
        self.assertFalse(self.root.exists())

    def test_launch_refuses_a_hand_edited_binding_that_names_such_a_program(self):
        self.live()
        binding = json.loads((self.root / 'binding.json').read_text(encoding='utf8'))
        (self.root / 'binding.json').write_text(json.dumps({**binding, 'python': '/bin/true'}), encoding='utf8')
        with self.assertRaises(ValueError):runtime.launch_plan(self.root)

    def test_launch_refuses_a_projects_directory_the_snapshot_would_refuse(self):
        self.live()
        with mock.patch.dict(os.environ, {'STUDIO_HOME': str(self.dir)}):
            with self.assertRaisesRegex(ValueError, 'STUDIO_HOME'):runtime.launch_plan(self.root)
        marker = self.projects / paths.MARKER
        saved = marker.read_text(encoding='utf8')
        marker.unlink()                                             # a plain directory now sits at the bound path
        with self.assertRaisesRegex(ValueError, '标记'):runtime.launch_plan(self.root)
        marker.write_text(saved, encoding='utf8')
        runtime.launch_plan(self.root)                              # the same directory with its marker is accepted
        shutil.rmtree(self.projects)
        with self.assertRaisesRegex(ValueError, '不存在'):runtime.launch_plan(self.root)

    def test_a_link_that_only_ends_in_an_installed_name_is_not_live(self):
        rid = self.live()
        link = self.root / 'current'
        link.unlink()
        link.symlink_to(self.dir / f'gone{self.n}' / 'releases' / rid)      # an old absolute target that no longer exists
        self.assertIsNone(runtime._current(self.root))
        self.assertIsNone(runtime.status(self.root)['resolved'])
        with self.assertRaisesRegex(ValueError, '激活'):runtime.launch_plan(self.root)

    def test_a_relative_link_is_live_too(self):
        rid = self.live()
        link = self.root / 'current'
        link.unlink()
        link.symlink_to(Path('releases') / rid)
        self.assertEqual(runtime._current(self.root), rid)
        argv, _ = runtime.launch_plan(self.root)
        self.assertEqual(argv[2], str(self.root / 'releases' / rid))

    def test_an_active_snapshot_without_its_manifest_is_not_launched_and_nothing_is_resolved_for_it(self):
        rid = self.live()
        snap = self.root / 'releases' / rid
        unseal(snap)
        (snap / 'runtime.json').unlink()                            # an incomplete restore: the code and the skill are there, the manifest is not
        self.assertIsNone(runtime._current(self.root))
        self.assertIsNone(runtime.status(self.root)['resolved'])
        with mock.patch.object(runtime, '_doctor', side_effect=AssertionError('the snapshot must not be asked: it would take itself for a development tree')):
            with self.assertRaisesRegex(ValueError, '激活'):runtime.launch_plan(self.root)

    def test_a_manifest_that_names_another_version_is_not_live(self):
        rid = self.live()
        snap = self.root / 'releases' / rid
        unseal(snap)
        manifest = json.loads((snap / 'runtime.json').read_text(encoding='utf8'))
        (snap / 'runtime.json').write_text(json.dumps({**manifest, 'id': '9.9.9'}), encoding='utf8')
        self.assertIsNone(runtime._current(self.root))
        self.assertIsNone(runtime.status(self.root)['resolved'])

    def test_a_releases_entry_that_is_a_link_into_another_installation_is_not_live(self):
        rid = self.live()
        other = self.dir / f'other{self.n}'
        runtime.bind(other, self.dir / f'ProjectsO{self.n}')
        runtime.install(self.pkg_a, other)
        runtime.activate(rid, other)                                # the same version id in a second installation
        unseal(self.root)
        shutil.rmtree(self.root / 'releases' / rid)
        (self.root / 'releases' / rid).symlink_to(other / 'releases' / rid)     # after a careless restore, A's entry is B's snapshot
        self.assertIsNone(runtime._current(self.root))
        self.assertIsNone(runtime.status(self.root)['resolved'])
        with self.assertRaisesRegex(ValueError, '激活'):runtime.launch_plan(self.root)

    def test_launch_asks_the_snapshot_about_data_formats_not_the_tool(self):
        _, old = self.fresh('oldformat', lambda d: (d / 'paths.py').write_text(
            (d / 'paths.py').read_text(encoding='utf8').replace('DATA_FORMAT = 2 ', 'DATA_FORMAT = 1 ')))
        self.projects = self.dir / f'Projects{self.n}'
        runtime.bind(self.root, self.projects, python=self.venv_python('fmt'))
        runtime.activate(runtime.install(old, self.root), self.root)
        marker = self.projects / paths.MARKER
        saved = json.loads(marker.read_text(encoding='utf8'))
        runtime.launch_plan(self.root)                              # data this snapshot reads
        marker.write_text(json.dumps({**saved, 'format': 2}), encoding='utf8')       # a backup made by a newer version was restored here
        with self.assertRaisesRegex(ValueError, '数据格式'):runtime.launch_plan(self.root)      # newer than this snapshot reads, though not newer than this tool

    def test_launch_checks_the_bound_interpreter_again(self):
        py = self.venv_python()
        self.live(python=py)
        runtime.launch_plan(self.root)
        shutil.rmtree(Path(py).parent.parent)                       # the environment is gone since it was bound
        with self.assertRaisesRegex(ValueError, '解释器'):runtime.launch_plan(self.root)

    def test_an_inherited_interpreter_is_replaced_by_the_bound_one_and_none_bound_means_no_session(self):
        py = self.venv_python('own')
        self.live(python=py)
        os.environ['STUDIO_PYTHON'] = '/somewhere/else/python'      # left over from another shell
        _, env = runtime.launch_plan(self.root)
        self.assertEqual(env['STUDIO_PYTHON'], py)
        self.assertEqual(env['PATH'], os.environ['PATH'])
        none = self.dir / f'none{self.n}'
        runtime.bind(none, self.dir / f'ProjectsN{self.n}')
        self.assertIsNone(runtime.status(none)['python'])
        with self.assertRaisesRegex(ValueError, '解释器'):runtime.launch_plan(none)

    # ---- the operator's one command: ROOT/diyu-studio ----------------------------------------------------------

    def home(self):
        return Path(json.loads((self.root / 'binding.json').read_text(encoding='utf8'))['codex_home'])

    def log_in(self):
        self.home().mkdir(parents=True, exist_ok=True)
        (self.home() / 'auth.json').write_text('{}')            # the stub's idea of a login; no real credential is involved

    def run_studio(self, *args):
        self.stub_log = self.dir / f'stub{self.n}.log'
        self.stub_log.unlink(missing_ok=True)
        os.environ['STUB_LOG'] = str(self.stub_log)
        return subprocess.run([str(self.root / 'diyu-studio'), *args], capture_output=True, text=True, env=os.environ.copy())

    def started(self):
        argv, _, env = self.stub_log.read_text(encoding='utf8').partition('--env--\n')
        return argv.split('\n')[:-1], dict(line.split('=', 1) for line in env.splitlines() if '=' in line)

    def test_bind_writes_a_launcher_beside_releases_and_no_activate_or_rollback_touches_it(self):
        py = self.venv_python('l1')
        rid = self.live(python=py)
        exe = self.root / 'diyu-studio'
        self.assertEqual(exe.read_text(encoding='utf8').split('\n', 1)[0], f'#!{py}')
        self.assertTrue(os.access(exe, os.X_OK))
        self.assertNotIn(rid, exe.read_text(encoding='utf8'))       # no release path is written into it
        before = hashlib.sha256(exe.read_bytes()).hexdigest()
        other = runtime.install(self.pkg_b, self.root)
        runtime.activate(other, self.root)
        runtime.rollback(rid, self.root)
        self.assertEqual(hashlib.sha256(exe.read_bytes()).hexdigest(), before)
        self.assertEqual(runtime.status(self.root)['current'], rid)

    def test_a_python_path_a_shebang_cannot_carry_is_refused_before_anything_is_written(self):
        py = self.venv_python('odd name')
        with self.assertRaisesRegex(ValueError, '空白'):runtime.bind(self.root, self.dir / f'Projects{self.n}', python=py)
        self.assertFalse(self.root.exists())                              # no binding, no launcher, no install root
        self.assertFalse((self.dir / f'Projects{self.n}').exists())       # no data root created or marked

    def test_a_failed_rebind_leaves_binding_data_root_and_launcher_as_they_were(self):
        self.live(python=self.venv_python('keep'))
        before = {n: (self.root / n).read_bytes() for n in ('binding.json', 'diyu-studio')}
        other = self.dir / f'Elsewhere{self.n}'
        with self.assertRaisesRegex(ValueError, '空白'):runtime.bind(self.root, other, rebind=True, python=self.venv_python('odd name'))
        self.assertEqual({n: (self.root / n).read_bytes() for n in before}, before)
        self.assertFalse(other.exists())                                  # the new data root was neither created nor marked
        argv, _ = runtime.launch_plan(self.root)
        self.assertEqual(argv[argv.index('--add-dir') + 1], str(self.projects))      # the old launcher still opens the old project root

    def test_a_codex_home_path_taken_by_a_file_is_refused_before_the_new_data_root_is_marked(self):
        self.live(python=self.venv_python('keep'))
        before = {n: (self.root / n).read_bytes() for n in ('binding.json', 'diyu-studio')}
        other, taken = self.dir / f'Elsewhere{self.n}', self.dir / f'taken{self.n}'
        taken.write_text('a file where the Codex home should be')
        with self.assertRaisesRegex(ValueError, '被一个文件占用'):runtime.bind(self.root, other, rebind=True, codex_home=taken)
        self.assertEqual({n: (self.root / n).read_bytes() for n in before}, before)
        self.assertFalse(other.exists())

    def test_a_launcher_that_cannot_be_installed_changes_nothing(self):
        self.live(python=self.venv_python('keep'))
        before = {n: (self.root / n).read_bytes() for n in ('binding.json', 'diyu-studio')}
        other = self.dir / f'Elsewhere{self.n}'
        real = os.replace
        def no_launcher(src, dst, *a, **k):
            if Path(dst).name == 'diyu-studio':raise OSError('simulated: disk full')
            return real(src, dst, *a, **k)
        with mock.patch.object(runtime.os, 'replace', no_launcher), self.assertRaisesRegex(OSError, 'disk full'):
            runtime.bind(self.root, other, rebind=True, python=self.venv_python('new'))
        self.assertEqual({n: (self.root / n).read_bytes() for n in before}, before)       # binding and launcher untouched
        self.assertFalse(other.exists())                                                  # the new data root neither created nor marked
        self.assertFalse((self.root / '.diyu-studio.new').exists())                       # and no staged file is left behind

    def test_a_failure_at_the_very_last_step_puts_everything_back(self):
        self.live(python=self.venv_python('keep'))
        launcher_file = self.root / 'diyu-studio'
        before = {n: (self.root / n).read_bytes() for n in ('binding.json', 'diyu-studio')}
        mode = launcher_file.stat().st_mode
        real = os.replace
        def fail_binding(src, dst, *a, **k):
            if Path(dst).name == 'binding.json':raise OSError('simulated: binding not replaced')
            return real(src, dst, *a, **k)
        def attempt(target, python):
            with mock.patch.object(runtime.os, 'replace', fail_binding), self.assertRaisesRegex(OSError, 'binding not replaced'):
                runtime.bind(self.root, target, rebind=True, python=python)
            self.assertEqual({n: (self.root / n).read_bytes() for n in before}, before)      # binding and the installed launcher itself, shebang included
            self.assertEqual(launcher_file.stat().st_mode, mode)
            self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.startswith('.')), [])        # no staged or restore files left
        fresh = self.dir / f'Elsewhere{self.n}'
        attempt(fresh, self.venv_python('new'))                      # a fresh data root and a different interpreter
        self.assertFalse(fresh.exists())                             # neither created nor marked
        empty = self.dir / f'Empty{self.n}'
        empty.mkdir()
        attempt(empty, self.venv_python('newer'))
        self.assertEqual(list(empty.iterdir()), [])                  # an existing empty directory stays unmarked
        attempt(self.projects, self.venv_python('newest'))           # the same data root, a different interpreter
        argv, env = runtime.launch_plan(self.root)
        self.assertEqual(argv[argv.index('--add-dir') + 1], str(self.projects))      # and the old deployment still opens
        self.assertEqual(env['STUDIO_PYTHON'], json.loads(before['binding.json'])['python'])

    def test_an_interruption_right_after_the_binding_took_effect_leaves_the_complete_new_deployment(self):
        self.live(python=self.venv_python('keep'))
        fresh, new_python = self.dir / f'Elsewhere{self.n}', self.venv_python('new')
        real = os.replace
        def replace_then_interrupt(src, dst, *a, **k):
            real(src, dst, *a, **k)
            if Path(dst).name == 'binding.json':raise KeyboardInterrupt
        with mock.patch.object(runtime.os, 'replace', replace_then_interrupt), self.assertRaises(KeyboardInterrupt):
            runtime.bind(self.root, fresh, rebind=True, python=new_python)
        binding = json.loads((self.root / 'binding.json').read_text(encoding='utf8'))
        self.assertEqual((binding['projects'], binding['python']), (str(fresh), new_python))
        self.assertEqual((self.root / 'diyu-studio').read_text(encoding='utf8').split('\n', 1)[0], f'#!{new_python}')      # launcher and binding agree
        self.assertEqual(json.loads((fresh / '.studio-root.json').read_text())['kind'], 'production')                       # and the data root is marked
        argv, env = runtime.launch_plan(self.root)
        self.assertEqual((argv[argv.index('--add-dir') + 1], env['STUDIO_PYTHON']), (str(fresh), new_python))
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.startswith('.')), [])

    def test_an_undo_that_cannot_finish_says_so_and_keeps_the_old_launcher_for_recovery(self):
        self.live(python=self.venv_python('keep'))
        old_launcher, new_python = (self.root / 'diyu-studio').read_bytes(), self.venv_python('new')
        real = os.replace
        def broken(src, dst, *a, **k):
            if Path(dst).name == 'binding.json' or Path(src).name == '.diyu-studio.old':raise OSError('simulated: the volume refuses writes')
            return real(src, dst, *a, **k)
        with mock.patch.object(runtime.os, 'replace', broken), self.assertRaises(OSError) as raised:
            runtime.bind(self.root, self.projects, python=new_python)
        self.assertTrue(any('撤销未完成' in n for n in raised.exception.__notes__), raised.exception.__notes__)
        self.assertEqual((self.root / '.diyu-studio.old').read_bytes(), old_launcher)        # the old launcher is still there to be put back by hand
        with mock.patch.object(runtime.os, 'replace', broken), self.assertRaises(SystemExit) as cli:           # and the command line prints the note, not just the first error
            runtime.main(['bind', '--root', str(self.root), '--projects', str(self.projects), '--python', new_python])
        self.assertIn('撤销未完成', str(cli.exception))

    def test_a_failure_at_any_step_of_the_commit_leaves_the_deployment_as_it_was(self):
        self.live(python=self.venv_python('keep'))
        launcher_file = self.root / 'diyu-studio'
        before = {n: (self.root / n).read_bytes() for n in ('binding.json', 'diyu-studio')}
        real_write, real_replace, real_mark = Path.write_text, os.replace, runtime.paths.mark_root
        def write(self_, *a, **k):
            if self_.name == '.binding.new':raise OSError('simulated: staging the binding failed')
            return real_write(self_, *a, **k)
        def replace(src, dst, *a, **k):
            if Path(dst).name == 'diyu-studio':raise OSError('simulated: launcher not replaced')
            return real_replace(src, dst, *a, **k)
        def mark(*a, **k):
            real_mark(*a, **k)                                                   # the marker is written, then the step still fails
            raise OSError('simulated: marking failed after the marker was written')
        points = {'staging the binding': mock.patch.object(Path, 'write_text', write),
                  'replacing the launcher': mock.patch.object(runtime.os, 'replace', replace),
                  'marking the data root': mock.patch.object(runtime.paths, 'mark_root', mark)}
        other_python = self.venv_python('other')
        for name, patch in points.items():
            for target in (self.dir / f'New-{name}{self.n}', self.projects):
                if name == 'marking the data root' and target == self.projects:continue      # an already marked root is not marked again
                with patch, self.assertRaisesRegex(OSError, 'simulated', msg=name):
                    runtime.bind(self.root, target, rebind=True, python=other_python)
                self.assertEqual({n: (self.root / n).read_bytes() for n in before}, before, name)
                self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.startswith('.')), [], name)
                if target != self.projects:
                    self.assertFalse(target.exists(), name)                       # a data root made by this call is gone again, marker included
                else:
                    self.assertEqual(json.loads((target / '.studio-root.json').read_text())['kind'], 'production')      # the bound one keeps its own marker

    def test_flags_that_would_move_the_boundary_or_the_recorded_conditions_are_refused(self):
        self.live()
        for flags in (['-s', 'danger-full-access'], ['--sandbox=read-only'], ['-sdanger-full-access'], ['--add-dir', '/'], ['--add-dir=/tmp'], ['-C', '/'], ['--cd', '/'],
                      ['-m', 'x'], ['--model=x'], ['-c', 'sandbox_mode="danger-full-access"'], ['-cmodel="x"'], ['--config', 'a=1'], ['-p', 'other'], ['--profile=other'],
                      ['--dangerously-bypass-approvals-and-sandbox'], ['--ignore-user-config'], ['--ignore-rules'], ['--enable', 'apps'], ['--disable', 'apps'], ['--oss'],
                      ['--remote', 'ws://h:1'], ['--cloud'], ['--worktree'], ['--trust'], ['--search'], ['--cyber-access-program', 'x'], ['exec', '--json', '-s', 'danger-full-access', 'hi']):
            with self.assertRaisesRegex(ValueError, '固定了工作根', msg=str(flags)):runtime.launch_plan(self.root, flags)
        ordinary = ['exec', '--json', '--skip-git-repo-check', '-o', 'last.txt', '-i', 'a.png', '-a', 'never', '-']
        self.assertEqual(runtime.launch_plan(self.root, ordinary)[0][-len(ordinary):], ordinary)          # a session's own arguments still go through
        words = ['exec', '--', '-s is only a word in the prompt']
        self.assertEqual(runtime.launch_plan(self.root, words)[0][-3:], words)                            # after `--` it is prompt text

    def test_the_command_refuses_such_a_flag_before_starting_anything(self):
        self.live(python=self.venv_python('f'))
        self.log_in()
        r = self.run_studio('exec', '--sandbox', 'danger-full-access', 'hello')
        self.assertEqual(r.returncode, 1)
        self.assertIn('固定了工作根', r.stderr)
        self.assertFalse(self.stub_log.exists())                                                          # Codex was never started

    def test_the_launcher_opens_the_session_the_plan_describes_in_the_studios_own_codex_home(self):
        py = self.venv_python('l2')
        rid = self.live(python=py)
        self.log_in()
        os.environ.update(OPENAI_API_KEY='sk-not-for-the-studio', CODEX_API_KEY='x', STUDIO_PYTHON='/else')
        r = self.run_studio('exec', 'hello')
        self.assertEqual(r.returncode, 0, r.stderr)
        argv, env = self.started()
        self.assertEqual(argv, ['-C', str(self.root / 'releases' / rid), '-s', 'workspace-write', '--add-dir', str(self.projects), 'exec', 'hello'])
        self.assertEqual((env['CODEX_HOME'], env['HOME'], env['STUDIO_PYTHON']), (str(self.home()), str(self.home() / 'home'), py))
        self.assertEqual((env['STUDIO_MODEL'], env['STUDIO_HOST']), ('gpt-6.3-astra', 'codex codex-cli 0.0.0-test'))
        self.assertFalse({'OPENAI_API_KEY', 'CODEX_API_KEY'} & set(env), 'a paid API path must not reach a commercial session')
        self.assertEqual(self.home().stat().st_mode & 0o777, 0o700)
        config = self.home() / 'config.toml'
        self.assertIn('model = "gpt-6.3-astra"', config.read_text(encoding='utf8'))
        config.write_text('model = "edited"\n', encoding='utf8')    # the operator's file is theirs
        self.assertEqual(self.run_studio().returncode, 0)
        self.assertEqual(config.read_text(encoding='utf8'), 'model = "edited"\n')
        self.assertEqual(self.started()[1]['STUDIO_MODEL'], 'edited')

    def test_without_a_login_nothing_is_started_and_the_way_forward_is_told(self):
        self.live()
        r = self.run_studio()
        self.assertEqual(r.returncode, 1)
        self.assertIn('diyu-studio login', r.stderr)
        self.assertFalse(self.stub_log.exists())

    def test_login_is_codexs_own_login_in_the_studios_home_never_a_copy_of_the_personal_one(self):
        self.live()
        r = self.run_studio('login')
        self.assertEqual(r.returncode, 0, r.stderr)
        argv, env = self.started()
        self.assertEqual((argv, env['CODEX_HOME']), (['login'], str(self.home())))
        self.assertFalse((self.home() / 'auth.json').exists())
        self.assertEqual(self.run_studio('login', '--device-auth').returncode, 0)
        self.assertEqual(self.started()[0], ['login', '--device-auth'])        # a machine without a browser says so itself

    def test_doctor_says_what_would_be_opened_and_fails_on_any_gap(self):
        self.live()
        r = self.run_studio('doctor')
        self.assertEqual(r.returncode, 3)
        self.assertIn('✗ 登录：未登录', r.stdout)
        self.log_in()
        r = self.run_studio('doctor')
        self.assertEqual(r.returncode, 0, r.stdout)
        for expect in ('生效版本', '桌面应用打开的文件夹：' + os.path.realpath(self.root / 'current'), '解释器', '项目目录', 'PDF 核验 可渲染', 'Codex', '模型：gpt-6.3-astra'):self.assertIn(expect, r.stdout)
        self.assertNotIn('✗', r.stdout)
        (self.root / 'current').unlink()
        r = self.run_studio('doctor')
        self.assertEqual(r.returncode, 3)
        self.assertIn('✗ 生效版本', r.stdout)

    def test_the_studios_codex_home_is_never_the_personal_one_nor_inside_the_deployment(self):
        fake = self.dir / f'fakehome{self.n}'
        (fake / '.codex').mkdir(parents=True)
        projects = self.dir / f'Projects{self.n}'
        with mock.patch.object(Path, 'home', return_value=fake):
            with self.assertRaisesRegex(ValueError, '个人'):runtime.bind(self.root, projects, codex_home=fake / '.codex')
        with mock.patch.dict(os.environ, {'CODEX_HOME': str(self.dir / 'mine')}):
            (self.dir / 'mine').mkdir()
            with self.assertRaisesRegex(ValueError, '个人'):runtime.bind(self.root, projects, codex_home=self.dir / 'mine')
        for bad in (self.root, self.root / 'inside', projects / 'inside', Path(runtime.REPO) / 'x'):
            with self.assertRaisesRegex(ValueError, '重叠'):runtime.bind(self.root, projects, codex_home=bad)
        self.assertEqual(runtime.bind(self.root, projects)['codex_home'], str(self.root.parent / 'CodexHome'))       # the default sits beside the install root
        runtime.bind(self.root, projects, codex_home=self.dir / 'mine2')
        runtime.bind(self.root, projects)
        self.assertEqual(json.loads((self.root / 'binding.json').read_text(encoding='utf8'))['codex_home'], str(self.dir / 'mine2'))   # and is kept when binding again

    def test_the_codex_that_was_bound_is_the_one_that_runs_whatever_the_path_says_later(self):
        self.live()
        self.assertEqual(json.loads((self.root / 'binding.json').read_text(encoding='utf8'))['codex'], str(self.codex))
        other = self.dir / f'other-bin{self.n}'
        other.mkdir()
        (other / 'codex').write_text(STUB_CODEX.replace('0.0.0-test', '9.9.9-other'))
        (other / 'codex').chmod(0o755)
        os.environ['PATH'] = f'{other}{os.pathsep}{os.environ["PATH"]}'      # another entry point sees another PATH
        argv, env = runtime.launch_plan(self.root)
        self.assertEqual((argv[0], env['STUDIO_HOST']), (str(self.codex), 'codex codex-cli 0.0.0-test'))
        r = self.run_studio('doctor')
        self.assertIn('0.0.0-test', r.stdout)
        self.assertIn('与绑定的不同', r.stdout)
        self.codex.unlink()
        with self.assertRaisesRegex(ValueError, '绑定的 Codex 不存在'):runtime.launch_plan(self.root)
        runtime.bind(self.root, self.projects, codex=other / 'codex')           # naming another one is a deliberate act
        self.assertEqual(runtime.launch_plan(self.root)[0][0], str(other / 'codex'))

    def test_install_puts_the_host_sandbox_placeholders_in_before_sealing_and_they_are_not_payload(self):
        rid = self.live()
        snap = self.root / 'releases' / rid
        for name in runtime.HOST_PLACEHOLDERS:
            carried = {p.relative_to(snap).as_posix() for p in (snap / name).rglob('*')}
            self.assertEqual(carried, {n for n in runtime.PAYLOAD if n.startswith(name + '/')}, name)      # empty, except where the payload puts a file in
            self.assertEqual((snap / name).stat().st_mode & 0o777, 0o555, name)
        runtime._verify_tree(snap, self.manifest(self.pkg_a))        # the file set is still exactly the manifest's
        self.assertEqual(runtime.activate(rid, self.root)['changed'], False)

    def test_snapshot_carries_the_project_memory_boundary_and_nothing_personal(self):
        # The desktop opens the snapshot with the operator's personal CODEX_HOME, where memories may be on. A trusted project layer outranks it.
        import tomllib
        with zipfile.ZipFile(self.pkg_a) as z:cfg = tomllib.loads(z.read('.codex/config.toml').decode('utf8'))
        self.assertEqual(cfg, {'memories': {'use_memories': False, 'generate_memories': False}})      # no features key: the launcher's own memories=false must not be overridden
        snap = self.root / 'releases' / self.live()
        self.assertEqual((snap / '.codex/config.toml').read_bytes(), (BASE / 'runtime_templates/codex-project.toml').read_bytes())
        self.assertEqual((snap / '.codex/config.toml').stat().st_mode & 0o777, 0o444)      # sealed: the session cannot loosen it

    def test_status_names_the_snapshot_to_open_in_a_host_without_a_launcher(self):
        rid = self.live()
        self.assertEqual(runtime.status(self.root)['resolved'], str(self.root / 'releases' / rid))
        empty = self.dir / f'empty{self.n}'
        runtime.bind(empty, self.dir / f'ProjectsE{self.n}')
        self.assertIsNone(runtime.status(empty)['resolved'])

    def test_launch_needs_a_binding_and_an_active_version(self):
        with self.assertRaisesRegex(ValueError, '绑定'):runtime.launch_plan(self.root)
        runtime.bind(self.root, self.dir / f'Projects{self.n}', python=self.venv_python('need'))
        with self.assertRaisesRegex(ValueError, '激活'):runtime.launch_plan(self.root)

    def test_binding_refuses_an_interpreter_that_cannot_run_the_snapshot(self):
        script = self.dir / f'old{self.n}.sh'
        script.write_text('#!/bin/sh\nexit 1\n')
        script.chmod(0o755)
        for bad in (self.dir / 'no-such-python', script):
            with self.assertRaises(ValueError, msg=str(bad)):runtime.bind(self.root, self.dir / f'Projects{self.n}', python=bad)
        self.assertFalse(self.root.exists())              # refused before anything was created

    def test_binding_again_keeps_the_interpreter_until_another_is_named(self):
        py = self.venv_python()
        runtime.bind(self.root, self.dir / 'P1', python=py)
        runtime.bind(self.root, self.dir / 'P1')
        self.assertEqual(runtime.status(self.root)['python'], py)
        other = self.venv_python('other')
        runtime.bind(self.root, self.dir / 'P1', python=other)
        self.assertEqual(runtime.status(self.root)['python'], other)

    def test_the_snapshot_still_opens_under_a_binding_without_an_interpreter(self):
        self.projects = self.dir / f'Projects{self.n}'
        runtime.bind(self.root, self.projects)                      # the RC6 way: no interpreter, no launcher
        self.assertFalse((self.root / 'diyu-studio').exists())
        rid = runtime.install(self.pkg_a, self.root)
        runtime.activate(rid, self.root)
        info = json.loads(self.py(self.root / 'releases' / rid, 'workspace.py', 'doctor', check=True).stdout)
        self.assertEqual(info['problem'], '')
        self.assertIsNone(info['bound_python'])

    def test_a_too_old_interpreter_is_told_which_one_to_use(self):
        py = self.venv_python()
        rid = self.live(python=py)
        code = "import sys; sys.version_info = (3, 10, 0, 'final', 0); import paths"
        r = self.py(self.root / 'releases' / rid, '-c', code)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('3.11', r.stderr)
        self.assertIn(py, r.stderr)

    def test_a_missing_pillow_is_told_which_interpreter_to_use(self):
        py = self.venv_python()
        rid = self.live(python=py)
        code = "import sys; sys.modules['PIL'] = None; import io, quality\ntry: quality.image_check(io.BytesIO(b''), 'PNG')\nexcept ValueError as e: print(e)"
        self.assertIn(py, self.py(self.root / 'releases' / rid, '-c', code, check=True).stdout)
        info = json.loads(self.py(self.root / 'releases' / rid, '-c', "import sys; sys.modules['PIL'] = None; import paths, json; print(json.dumps(paths.diagnose()))", check=True).stdout)
        self.assertIn(py, info['startup'])
        self.assertEqual(info['bound_python'], py)

    def test_the_hint_is_silent_when_nothing_is_bound_or_the_bound_one_is_running(self):
        self.assertIsNone(paths.bound_python())                              # a source tree has no binding
        self.assertEqual(paths.python_hint(), '')
        rid = self.live(python=sys.executable)
        snap = self.root / 'releases' / rid
        self.assertEqual(paths.bound_python(snap), os.path.abspath(sys.executable))
        self.assertEqual(paths.python_hint(snap), '')                        # already running under it
        binding = self.root / 'binding.json'
        for junk in ({'projects': 'x'}, {'python': 5}, {'python': ''}):
            binding.write_text(json.dumps(junk), encoding='utf8')
            self.assertIsNone(paths.bound_python(snap))
        binding.write_text('not json')
        self.assertIsNone(paths.bound_python(snap))

    def test_the_command_line_passes_codex_arguments_through(self):
        from unittest import mock
        with mock.patch.object(runtime, 'launch', return_value={}) as launch:
            runtime.main(['launch', '--root', str(self.root), '--', '-m', 'x'])
            runtime.main(['launch', '--root', str(self.root)])
        self.assertEqual([c.args for c in launch.call_args_list], [(str(self.root), ['-m', 'x']), (str(self.root), [])])

class Isolation(Case):
    """A running snapshot through every entry point: CLI, web, redirects, out-of-bounds writes, simulations."""
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.root = cls.dir / 'isoroot'
        cls.projects = cls.dir / 'isoProjects'
        runtime.bind(cls.root, cls.projects)
        cls.rid = runtime.install(cls.pkg_a, cls.root)
        runtime.activate(cls.rid, cls.root)
        cls.cur = cls.root / 'current'
        cls.addClassCleanup(unseal, cls.root)

    def setUp(self):pass

    def new(self):
        return json.loads(self.py(self.cur, 'workspace.py', 'new', '--title', 'T', '--brief', str(BASE / 'sample/brief.md'),
                                  '--deliver', 'd', '--accept', 'a', '--use', 'pitch', check=True).stdout)

    def test_no_simulation_or_development_code_is_present(self):
        for rel in ('demo.py', 'check_demo.py', 'qa', 'sample', 'tools', 'CLAUDE.md', 'docs', 'test_x.py'):
            self.assertFalse((self.cur / rel).exists(), rel)
        self.assertTrue((self.cur / 'AGENTS.md').is_file())
        self.assertTrue((self.cur / '.agents/skills/visual-studio/SKILL.md').is_file())
        for mod in ('demo', 'qa.fixtures', 'tools'):
            r = self.py(self.cur, '-c', f'import sys; sys.path.insert(0, "."); import {mod}')
            self.assertNotEqual(r.returncode, 0, mod)

    def test_there_is_no_web_entry_and_a_commission_runs_to_delivery_without_any_sign_off(self):
        for rel in ('app.py', 'index.html', 'forms.py', 'Start-Windows.bat', 'Start-Mac.command'):
            self.assertFalse((self.cur / rel).exists(), rel)
        made = self.new()
        pid, rev = made['id'], made['revision']
        def wk(*args):
            nonlocal rev
            out = json.loads(self.py(self.cur, 'workspace.py', pid, '--expect', str(rev), *args, check=True).stdout)
            rev = out['project']['revision']
            return out['result']
        inp = Path(wk('start', 'V2', '--job', '制作'))                          # no freeze, no form: the commission is enough to start
        self.assertTrue((inp / 'START.md').is_file())
        work = self.dir / '成片.html'
        work.write_text('<html><body>完成稿</body></html>', encoding='utf8')
        wk('finish', 'r0001', '--use', 'pitch', '--client', str(work), '--note', '交回', '--review', '专家回看了成稿')
        out = wk('export', 'a0001')
        self.assertIn('交付目录', out)
        listing = json.loads(self.py(self.cur, 'workspace.py', pid, 'works', check=True).stdout)
        self.assertEqual([x['state'] for x in listing['候选作品']], ['ok'])
        self.assertEqual(listing['最终交付']['e0001']['state'], 'ok')

    def test_environment_redirect_and_out_of_bounds_writes_are_refused(self):
        pid = self.new()['id']
        before_snapshot = tree_hash(self.root / 'releases')
        other = self.dir / 'elsewhere'
        r = self.py(self.cur, 'workspace.py', 'list', env={'STUDIO_HOME': str(other)})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('STUDIO_HOME', r.stderr)
        self.assertFalse(other.exists())
        outside = self.dir / 'outside' / 'abcdef123456'
        r = self.py(self.cur, 'studio.py', str(outside), 'init', '--title', 't', '--brief', str(BASE / 'sample/brief.md'),
                    '--deliver', 'd', '--accept', 'a', '--use', 'pitch')
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(outside.exists())
        for target in (self.root / 'releases' / self.rid / 'bk', self.dir / 'srcA' / 'bk'):
            r = self.py(self.cur, 'workspace.py', pid, 'backup', str(target))
            self.assertNotEqual(r.returncode, 0, target)
            self.assertFalse(target.exists())
        ok = self.py(self.cur, 'workspace.py', pid, 'backup', str(self.dir / 'backup-ok'))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        restored = self.py(self.cur, 'workspace.py', 'restore', str(self.dir / 'backup-ok'))
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertFalse(list(self.dir.glob('.backup-ok*.lock')))         # restoring only reads its source: no lock is written beside it
        self.assertEqual(tree_hash(self.root / 'releases'), before_snapshot)

    def test_source_and_snapshot_hashes_do_not_change_while_running(self):
        snapshot, source = tree_hash(self.root / 'releases'), tree_hash(self.dir / 'srcA', skip=('.git',))
        pid = self.new()['id']
        for args in (['list'], [pid, 'status'], [pid, 'verify'], ['doctor']):
            self.py(self.cur, 'workspace.py', *args, check=True)
        self.assertEqual(tree_hash(self.root / 'releases'), snapshot)
        self.assertEqual(tree_hash(self.dir / 'srcA', skip=('.git',)), source)
        self.assertFalse(list((self.root / 'releases').rglob('__pycache__')))

    def test_a_linked_project_folder_is_not_a_project(self):
        pid = self.new()['id']
        outside = self.dir / 'outside-copy'
        shutil.copytree(self.projects / pid, outside, dirs_exist_ok=True)
        link = self.projects / 'abcdef123456'
        link.symlink_to(outside, target_is_directory=True)
        self.addCleanup(link.unlink)
        self.assertNotIn('abcdef123456', json.loads(self.py(self.cur, 'workspace.py', 'list', check=True).stdout))
        for args in (['status'], ['eval', 'options']):
            self.assertNotEqual(self.py(self.cur, 'workspace.py', 'abcdef123456', *args).returncode, 0, args)
        self.assertNotEqual(self.py(self.cur, 'studio.py', str(link), 'show').returncode, 0)

    def test_a_development_process_cannot_open_production_data(self):
        pid = self.new()['id']
        r = self.py(BASE, 'workspace.py', 'list', env={'STUDIO_HOME': str(self.projects)})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('生产', r.stderr)
        r = self.py(BASE, 'studio.py', str(self.projects / pid), 'show')
        self.assertNotEqual(r.returncode, 0)

if __name__ == '__main__':unittest.main()
