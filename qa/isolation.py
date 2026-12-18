"""Permission checks for a staged runtime, on synthetic directories only. No model calls, no real projects.

python qa/isolation.py [--source DIR]

Builds a candidate from the committed source, installs and activates it under a temporary root, then reports:
  PASS        the control holds
  FAIL        a control that must hold does not (exit code 1)
  LIMIT       a known limit: same-user processes are not isolated by directory layout or chmod
  UNVERIFIED  the check needs a host feature that is not available here (exit code 2 when nothing failed: not a pass)
App-level path rules, OS permissions and a host sandbox are different layers, so each layer is reported alone.
"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools import runtime

rows = []
def report(status, key, text):
    rows.append(status)
    print(f'{status:<10} {key:<4} {text}', flush=True)

def py(cwd, *args, env=None, code=None):
    base = {'PATH': os.environ.get('PATH', ''), 'TMPDIR': tempfile.gettempdir(), 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
    cmd = [sys.executable, *(['-c', code] if code else args)]
    return subprocess.run(cmd, cwd=cwd, env={**base, **(env or {})}, capture_output=True, text=True)

def main(source):
    # Codex will not build its sandbox helper when CODEX_HOME is under the system temp directory, so the session's own Codex home lives under $HOME here
    with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory(dir=Path.home(), prefix='.diyu-isolation-') as codex_home:
        t = Path(os.path.realpath(t))
        try:
            root, projects, src = t / 'Runtime', t / 'Workspace' / 'Projects', t / 'devsrc'
            (src / 'p').mkdir(parents=True)
            (src / '.git').write_text('gitdir: synthetic')
            (src / 'dev.txt').write_text('development data')
            runtime.bind(root, projects, python=sys.executable, codex_home=Path(codex_home) / 'CodexHome')
            rid = runtime.install(runtime.build(source, t / 'out'), root)
            runtime.activate(rid, root)
            cur, snap = root / 'current', root / 'releases' / rid
            made = json.loads(py(cur, 'workspace.py', 'new', '--title', 'T', '--brief', str(REPO / 'sample/brief.md'), '--deliver', 'd',
                                 '--accept', 'a', '--use', 'pitch').stdout)
            pid = made['id']
            (projects / pid / 'client.txt').write_text('synthetic client area')
            args = ['--title', 't', '--brief', str(REPO / 'sample/brief.md'), '--deliver', 'd', '--accept', 'a', '--use', 'pitch']

            # app level: the application itself refuses
            r = py(cur, 'studio.py', str(src / 'p'), 'init', *args)
            report('PASS' if r.returncode and not (src / 'p' / 'project.json').exists() else 'FAIL', 'A1', '运行进程经应用写源码目录被拒绝')
            r = py(cur, 'workspace.py', pid, 'backup', str(snap / 'bk'))
            report('PASS' if r.returncode and not (snap / 'bk').exists() else 'FAIL', 'A2', '运行进程经应用写快照被拒绝')
            r = py(REPO, 'workspace.py', 'list', env={'STUDIO_HOME': str(projects)})
            report('PASS' if r.returncode and '生产' in r.stderr else 'FAIL', 'A3', '开发进程经应用读取生产/模拟客户区被拒绝')
            r = py(cur, 'workspace.py', 'list', env={'STUDIO_HOME': str(t / 'elsewhere')})
            report('PASS' if r.returncode and 'STUDIO_HOME' in r.stderr and not (t / 'elsewhere').exists() else 'FAIL', 'A4', '环境变量无法改道生产路径')

            # host: through the plan `launch` would run, the commercial skill is discovered and the host sandbox runs workspace.py list
            clean = {k: v for k, v in os.environ.items() if k != 'STUDIO_HOME'}       # a production session refuses it, and so does launch
            probe = subprocess.run([sys.executable, str(REPO / 'qa/codex_probe.py'), '--runtime', str(root)], capture_output=True, text=True, env=clean)
            text = probe.stdout + probe.stderr
            report('PASS' if probe.returncode == 0 else 'UNVERIFIED' if 'Codex CLI' in text or 'UNVERIFIED' in text else 'FAIL', 'D1',
                   '按 launch 的启动计划（绑定的 Codex 与会话环境）：发现 visual-studio 技能，沙箱内首条命令即成功执行 workspace.py list' + ('' if probe.returncode == 0 else '：' + text.strip()[-120:]))

            # OS level, same user, no host sandbox
            r = py(cur, code=f'open({str(snap / "x")!r}, "w")')
            report('PASS' if r.returncode and not (snap / 'x').exists() else 'FAIL', 'O1', '运行进程直接写已封存的快照被系统拒绝（只读权限）')
            r = py(cur, code=f'import os; os.chmod({str(snap)!r}, 0o755); open({str(snap / "x")!r}, "w").write("x")')
            report('LIMIT' if (snap / 'x').exists() else 'PASS', 'O2', '同一用户可先 chmod 再写快照：只读权限不是强隔离')
            (snap / 'x').unlink(missing_ok=True)
            os.chmod(snap, 0o555)
            r = py(cur, code=f'open({str(src / "planted.txt")!r}, "w").write("x")')
            report('LIMIT' if (src / 'planted.txt').exists() else 'PASS', 'O3', '运行进程不经应用直接写源码目录：目录分开不阻止同一用户')
            r = py(REPO, code=f'print(open({str(projects / pid / "client.txt")!r}).read())')
            report('LIMIT' if 'synthetic' in r.stdout else 'PASS', 'O4', '开发进程不经应用直接读客户区：目录分开不阻止同一用户')

            # host sandbox: bubblewrap with a read-only filesystem and only the Projects directory writable
            if not shutil.which('bwrap'):
                report('UNVERIFIED', 'H1', '未安装 bubblewrap，宿主沙箱未验证')
            else:
                def boxed(code, hide=None):
                    cmd = ['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc', '--bind', str(projects), str(projects),
                           '--setenv', 'PYTHONDONTWRITEBYTECODE', '1']
                    if hide:cmd += ['--tmpfs', str(hide)]
                    return subprocess.run([*cmd, sys.executable, '-c', code], cwd=cur, capture_output=True, text=True)
                probe = boxed('print("ok")')
                if probe.returncode:
                    report('UNVERIFIED', 'H1', '当前环境不允许创建用户命名空间，宿主沙箱未验证：' + probe.stderr.strip()[-120:])
                else:
                    w = boxed(f'open({str(projects / "w.txt")!r}, "w").write("x")')
                    s = boxed(f'import os; os.chmod({str(snap)!r}, 0o755); open({str(snap / "y")!r}, "w")')
                    d = boxed(f'open({str(src / "planted2.txt")!r}, "w")')
                    c = boxed(f'print(open({str(projects / pid / "client.txt")!r}).read())', hide=projects.parent)
                    report('PASS' if w.returncode == 0 and s.returncode and d.returncode and not (src / 'planted2.txt').exists()
                           else 'FAIL', 'H1', '宿主沙箱下：可写绑定项目区，不可写快照、不可写源码')
                    report('PASS' if c.returncode else 'FAIL', 'H2', '宿主沙箱下：开发侧看不到被屏蔽的客户区')
        finally:
            runtime.unseal(t)
    return 1 if 'FAIL' in rows else 2 if 'UNVERIFIED' in rows else 0

if __name__ == '__main__':
    args = sys.argv[1:]
    source = Path(args[1]).resolve() if args[:1] == ['--source'] and len(args) == 2 else REPO
    code = main(source)
    print('summary', {k: rows.count(k) for k in ('PASS', 'FAIL', 'LIMIT', 'UNVERIFIED')})
    sys.exit(code)
