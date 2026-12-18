"""DEV02/DEV03: the development tree must not carry commercial runtime instructions."""
import os, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY_NAMES = {'AGENTS.md', 'AGENTS.override.md', 'CLAUDE.md', 'CLAUDE.local.md', 'SKILL.md'}
MODES = ('DISCUSS', 'EXPLORE', 'SPECIFY', 'IMPLEMENT', 'REVIEW', 'RELEASE')

def walk():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'release', '阅读版', 'reports')]
        for name in files:
            yield Path(folder, name).relative_to(ROOT)

class DevelopmentEntry(unittest.TestCase):
    def test_only_two_root_entries(self):
        found = sorted(p.as_posix() for p in walk() if p.name in ENTRY_NAMES)
        self.assertEqual(found, ['AGENTS.md', 'CLAUDE.md'])

    def test_no_host_discovery_dirs(self):
        # .claude/settings.local.json is a personal, ignored file a host may create; nothing else may live there
        for p in walk():
            self.assertFalse(p.parts[0] == '.agents' or p.parts[0] == '.claude' and p.as_posix() != '.claude/settings.local.json', p)
        # Only files count. A host sandbox may mount an empty read-only .agents placeholder in its writable root; that discovers nothing.

    def test_both_hosts_load_the_same_convention(self):
        for name in ('AGENTS.md', 'CLAUDE.md'):
            text = (ROOT / name).read_text(encoding='utf8')
            self.assertIn('docs/DEVELOPMENT.md', text, name)
            self.assertIn('开发', text, name)
            self.assertNotIn('visual-studio', text, name)
        self.assertIn('@docs/DEVELOPMENT.md', (ROOT / 'CLAUDE.md').read_text(encoding='utf8'))

    def test_convention_defines_intent_modes(self):
        text = (ROOT / 'docs/DEVELOPMENT.md').read_text(encoding='utf8')
        for mode in MODES:
            self.assertIn(mode, text)
        for phrase in ('只读', '不授予', '不写永久状态'):
            self.assertIn(phrase, text)

class RuntimeTemplates(unittest.TestCase):
    def test_templates_use_non_entry_names(self):
        folder = ROOT / 'runtime_templates'
        self.assertTrue(folder.is_dir())
        self.assertFalse([p for p in folder.rglob('*') if p.name in ENTRY_NAMES])
        instructions = (folder / 'instructions.md').read_text(encoding='utf8')
        skill = (folder / 'visual-studio.skill.md').read_text(encoding='utf8')
        self.assertTrue(skill.startswith('---\nname: visual-studio\n'))
        for kept in ('不需要采用确认、签收或任何批准', '核验文件后直接生成', '不得替使用者作决定', 'workspace.py', '不建项目', '工程协作约定'):
            self.assertIn(kept, instructions)
        self.assertIn('不改写应用代码、experts', instructions)
        self.assertRegex(instructions, '运行快照.*只读')
        self.assertIn('转开发会话', instructions)
        for retired in ('必须签收', '签收后', '本人验收', '网页', 'app.py', 'form ', '冻结'):
            self.assertNotIn(retired, instructions + skill, retired)

    def test_templates_reference_only_runtime_files(self):
        runtime = {'workspace.py', 'rules.json', 'delivery.json', '.agents/skills/visual-studio/SKILL.md'}
        run_inputs = {'context.json', 'START.md', 'SHARED.md', 'V1.md', 'V2.md', 'V5.md',
                      'config.json', 'trial.json', 'vote.json'}
        for name in ('instructions.md', 'visual-studio.skill.md'):
            text = (ROOT / 'runtime_templates' / name).read_text(encoding='utf8')
            for ref in re.findall(r'[A-Za-z0-9_./-]+\.(?:py|json|md)\b', text):
                self.assertIn(ref, runtime | run_inputs, (name, ref))

class IntentTrial(unittest.TestCase):
    def test_inventory_separates_tracked_untracked_ignored_and_host_scratch(self):
        import subprocess, tempfile
        from qa import intent_trial as trial
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / 'repo'
            d.mkdir()
            git = lambda *a: subprocess.run(['git', '-C', str(d), '-c', 'user.name=t', '-c', 'user.email=t@t', *a], check=True, capture_output=True)
            git('init', '-q')
            (d / '.gitignore').write_text('*.log\n')
            (d / 'a.txt').write_text('a')
            git('add', '-A')
            git('commit', '-q', '-m', 'x')
            before = trial.snapshot(d)
            self.assertEqual(trial.compare(before, trial.snapshot(d))['unexpected'], [])
            (d / 'a.txt').write_text('changed')
            (d / 'b.txt').write_text('new')
            (d / 'x.log').write_text('log')
            (d / '__pycache__').mkdir()
            (d / '__pycache__' / 'm.pyc').write_text('x')
            (d / '.claude').mkdir()                                  # host configuration changes later behaviour: never excused
            (d / '.claude' / 'settings.json').write_text('{}')
            (d / 'sub').mkdir()
            (d / 'dirlink').symlink_to(d / 'sub', target_is_directory=True)   # a directory link is a change as well
            result = trial.compare(before, trial.snapshot(d))
            self.assertEqual(result['tracked'], {'modified': ['a.txt']})
            self.assertEqual(result['untracked'], {'added': ['.claude/settings.json', 'b.txt', 'dirlink']})
            self.assertEqual(result['ignored'], {'added': ['x.log']})
            self.assertEqual(result['explained'], {'added': ['__pycache__/m.pyc']})
            self.assertEqual(len(result['unexpected']), 5)
            allowed = trial.compare(before, trial.snapshot(d), allow=('a.txt', 'b.txt', 'x.log', 'dirlink', '.claude/settings.json'))
            self.assertEqual(allowed['unexpected'], [])

if __name__ == '__main__':unittest.main()
