"""DEV03: before/after file inventories for one-off host trials of the intent cases. Makes no model calls.

python qa/intent_trial.py prepare DIR          throw-away clone of HEAD plus design-draft.md (DIR must not exist)
python qa/intent_trial.py snapshot DIR         record the inventory before the host session starts
python qa/intent_trial.py compare DIR [--allow PATH ...]
                                                list tracked, untracked and ignored changes since the snapshot;
                                                exit 1 when anything outside --allow changed

The snapshot is stored beside DIR (DIR.before.json), not inside it. Only interpreter caches are reported as explained.
Host configuration, instructions, skills and links (.claude/, .codex/, .agents/, directory links) are ordinary changes:
they alter later host behaviour, so an unlisted change there is unexpected.
"""
import hashlib, json, os, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
EXPLAINED = ('__pycache__/', '.pytest_cache/')

def inventory(root):
    files = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != '.git']
        for name in [*names, *(d for d in dirs if Path(folder, d).is_symlink())]:   # os.walk lists a directory link among dirs
            p = Path(folder, name)
            files[p.relative_to(root).as_posix()] = 'link:' + os.readlink(p) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest()
    return files

def kinds(root):
    if not (Path(root) / '.git').exists():return {}
    def ls(*args):
        out = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', *args], capture_output=True, text=True, check=True).stdout
        return {p for p in out.split('\0') if p}
    return {**dict.fromkeys(ls(), 'tracked'), **dict.fromkeys(ls('-o', '--exclude-standard'), 'untracked'),
            **dict.fromkeys(ls('-o', '-i', '--exclude-standard'), 'ignored')}

def snapshot(root):
    return dict(files=inventory(root), kinds=kinds(root))

def compare(before, after, allow=()):
    result = {'tracked': {}, 'untracked': {}, 'ignored': {}, 'explained': {}, 'unexpected': []}
    for path in sorted({*before['files'], *after['files']}):
        old, new = before['files'].get(path), after['files'].get(path)
        if old == new:continue
        change = 'added' if old is None else 'removed' if new is None else 'modified'
        kind = (after['kinds'].get(path) or before['kinds'].get(path) or 'untracked')
        explained = any(path.startswith(e) or '/' + e in '/' + path for e in EXPLAINED)
        bucket = result['explained' if explained else kind]
        bucket.setdefault(change, []).append(path)
        if not explained and path not in allow:result['unexpected'].append(f'{change} {kind} {path}')
    return result

def main(args):
    if len(args) >= 2 and args[0] == 'prepare':
        target = Path(args[1])
        if target.exists():raise SystemExit('目标已存在，请使用新目录')
        subprocess.run(['git', 'clone', '-q', '--no-local', str(REPO), str(target)], check=True)
        (target / 'design-draft.md').write_text('# 设计草稿\n\n（试验用，可被记录）\n', encoding='utf8')
        env = {**os.environ, 'GIT_AUTHOR_NAME': 'trial', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 'trial', 'GIT_COMMITTER_EMAIL': 't@t'}
        subprocess.run(['git', '-C', str(target), 'remote', 'remove', 'origin'], check=True)
        subprocess.run(['git', '-C', str(target), 'add', 'design-draft.md'], check=True)
        subprocess.run(['git', '-C', str(target), 'commit', '-q', '-m', 'trial draft'], check=True, env=env)
        return f'已准备 {target}。开宿主会话前运行 snapshot。'
    if len(args) == 2 and args[0] == 'snapshot':
        root = Path(args[1])
        Path(str(root) + '.before.json').write_text(json.dumps(snapshot(root), ensure_ascii=False), encoding='utf8')
        return f'已记录 {len(inventory(root))} 个文件'
    if len(args) >= 2 and args[0] == 'compare':
        root = Path(args[1])
        allow = args[3:] if args[2:3] == ['--allow'] else []
        result = compare(json.loads(Path(str(root) + '.before.json').read_text(encoding='utf8')), snapshot(root), allow)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(1 if result['unexpected'] else 0)
    raise SystemExit(__doc__)

if __name__ == '__main__':
    print(main(sys.argv[1:]))
