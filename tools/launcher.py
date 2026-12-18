#!/usr/bin/env python3
"""diyu-studio: the one command that opens the commercial studio.

    diyu-studio                  open an interactive Codex session on the live runtime snapshot
    diyu-studio exec '委托…'     anything else goes to Codex after the studio's own options (a flag that would change the working root, sandbox,
                                 writable directories, model or configuration is refused: the deployment and the studio's config.toml decide those)
    diyu-studio doctor           what would be opened, with which interpreter, Codex and login; non-zero on any problem
    diyu-studio login            one-time Codex login for the studio's own Codex home (browser; add --device-auth where there is none)

`tools/runtime.py bind` copies this file to <install root>/diyu-studio with the bound interpreter as its shebang. It sits beside
releases/ and not inside a snapshot, so activating or rolling back any version never changes it. It reads everything from
<install root>/binding.json and from `current`, so no release path or interpreter is written into it. Standard library only.

The session gets its own Codex home (CODEX_HOME) and HOME. That, and not a rule in a prompt, keeps the engineering conventions, skills,
plugins, connectors and memories of the operator's personal Codex out of commercial sessions. Its login is separate and made once with
`diyu-studio login`: credentials are never copied or linked from the personal home.
"""
import json, os, shutil, subprocess, sys
from pathlib import Path

MANIFEST = 'runtime.json'
CONFIG = '''# diyu-studio 商业会话专用的 Codex 配置，首次启动时写入，之后由你维护，launcher 不再覆盖。
# 这里的模型与能力开关就是商业会话实际使用的条件；改动前后请在 CHANGELOG 或项目记录里留一笔，便于追溯。
model = "gpt-6.3-astra"
model_reasoning_effort = "medium"
approval_policy = "on-request"
sandbox_mode = "workspace-write"

[features]
apps = false
plugins = false
memories = false
'''
DROP = ('STUDIO_PYTHON', 'STUDIO_HOST', 'STUDIO_MODEL', 'CODEX_HOME', 'CODEX_API_KEY', 'OPENAI_API_KEY')   # somebody else's choices, or a paid path nobody authorised
LOCKED = {'--config', '--enable', '--disable', '--cloud', '--remote', '--remote-auth-token-env', '--model', '--oss', '--local-provider', '--profile',
          '--sandbox', '--approve-for-me', '--dangerously-bypass-approvals-and-sandbox', '--dangerously-bypass-hook-trust', '--cd', '--worktree',
          '--add-dir', '--ignore-user-config', '--ignore-rules', '--trust', '--search', '--cyber-access-program'}      # Codex 0.177.4 flags that change what plan() fixed; short forms: -c -m -p -s -C
USAGE = '\n\n'.join(__doc__.split('\n\n')[:2])

def need(ok, message):
    if not ok:raise ValueError(message)

def read_json(path):
    try:return json.loads(Path(path).read_text(encoding='utf8'))
    except (OSError, ValueError):return None

def current(root):
    """The version id `current` really points at, or None. Live means the link lands on that very directory of this installation and the
    manifest in it names the same id: a link elsewhere that merely ends in an installed name is not live, and neither is a bare directory."""
    link = Path(root) / 'current'
    if not link.is_symlink():return None
    name = Path(os.readlink(link)).name
    expected = os.path.join(os.path.realpath(root), 'releases', name)
    manifest = read_json(os.path.join(expected, MANIFEST))
    return name if os.path.realpath(link) == expected and isinstance(manifest, dict) and manifest.get('id') == name else None

def snapshot_doctor(snapshot, python):
    """The snapshot's own verdict, taken under the interpreter the session will use: the snapshot's rules, not this tool's."""
    env = {'PATH': os.environ.get('PATH', ''), 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1', 'LANG': 'C.UTF-8'}
    r = subprocess.run([python or sys.executable, 'workspace.py', 'doctor'], cwd=snapshot, env=env, capture_output=True, text=True, timeout=90)
    try:return json.loads(r.stdout)
    except ValueError:raise ValueError('启动检查失败：' + (r.stderr or r.stdout).strip()[-600:]) from None

def model_of(codex_home):
    """The model the session will run on: what the studio's config.toml says, else what this launcher would write."""
    text = CONFIG
    try:text = (Path(codex_home) / 'config.toml').read_text(encoding='utf8')
    except OSError:pass
    try:
        import tomllib
        return tomllib.loads(text).get('model') or ''
    except (ImportError, ValueError):return ''

def codex_version(exe, env=None):
    try:return subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=30, env=env).stdout.strip()
    except (OSError, subprocess.SubprocessError):return ''

def codex_exe(binding):
    """The Codex the deployment was bound with, else the first on PATH. A machine can hold several Codex installs and a launch from another
    place (a Windows shortcut through wsl.exe) sees another PATH, so the one that was checked at bind time is the one that runs."""
    bound = binding.get('codex')
    if bound:
        need(os.path.isfile(bound) and os.access(bound, os.X_OK), f'绑定的 Codex 不存在或不可执行：{bound}。请在部署侧重新执行 bind')
        return bound
    exe = shutil.which('codex')
    need(exe, '找不到 Codex 命令行（codex）。请确认它在 PATH 里，或在部署侧 bind --codex 指定')
    return exe

def logged_in(exe, env):
    return subprocess.run([exe, 'login', 'status'], capture_output=True, text=True, timeout=60, env=env).returncode == 0

def locked(extra):
    """The first argument that would move the sandbox boundary or the recorded session conditions, else None. After `--` everything is prompt text."""
    for a in extra:
        if a == '--':break
        if a.startswith('--'):
            if a.split('=', 1)[0] in LOCKED:return a
        elif a[1:2] and a[0] == '-' and a[1] in 'cmpsC':return a
    return None

def plan(root, extra=()):
    """How to open a commercial session: (argv, env). Pure: nothing is written.
    Codex's sandbox refuses a working root that is a symlink, so the root is the snapshot `current` points to, resolved. Only the Projects
    directory the snapshot itself accepts is made writable. The interpreter reaches the session as an absolute path in STUDIO_PYTHON, which
    the skill tells the model to run: nothing depends on PATH or on command names."""
    bad = locked(extra)
    need(not bad, f'diyu-studio 固定了工作根、沙箱、可写目录、模型与配置，不接受 {bad}。这些由部署绑定和专用目录的 config.toml 决定，需要改请在部署侧处理')
    root = Path(root).resolve()
    binding = read_json(root / 'binding.json') or {}
    need(binding.get('projects'), '尚未绑定项目目录，请先在部署侧执行 bind')
    python = binding.get('python') and os.path.abspath(binding['python'])
    need(python, '尚未绑定解释器，请先在部署侧执行 bind --python')
    need(os.path.isfile(python) and os.access(python, os.X_OK), f'绑定的解释器不存在或不可执行：{python}')
    need(binding.get('codex_home'), '尚未记录 Codex 专用目录，请先在部署侧重新执行 bind')
    need(current(root), '尚未激活任何版本，请先 install 与 activate')
    need('STUDIO_HOME' not in os.environ, '环境变量 STUDIO_HOME 已设置：运行会话会继承它并被快照拒绝。请取消该变量后重试。')
    exe = codex_exe(binding)
    snapshot = os.path.realpath(root / 'current')
    info = snapshot_doctor(snapshot, python)        # raises when the interpreter cannot run the snapshot at all
    need(info.get('mode') == 'runtime' and not info.get('problem') and info.get('root'), '快照不能按当前部署打开：' + str(info.get('problem') or info.get('mode')))
    home = Path(binding['codex_home'])
    env = {k: v for k, v in os.environ.items() if k not in DROP}
    env.update(CODEX_HOME=str(home), HOME=str(home / 'home'), STUDIO_PYTHON=python,
               STUDIO_HOST=('codex ' + codex_version(exe)).strip(), STUDIO_MODEL=model_of(home))
    return [exe, '-C', snapshot, '-s', 'workspace-write', '--add-dir', info['root'], *extra], env

def prepare(codex_home):
    """The studio's Codex home: created private, with the config written once and never overwritten."""
    home = Path(codex_home)
    (home / 'home').mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    if not (home / 'config.toml').exists():
        (home / 'config.toml').write_text(CONFIG, encoding='utf8')

def launch(root, extra=()):
    argv, env = plan(root, extra)
    prepare(env['CODEX_HOME'])
    need(logged_in(argv[0], env), '商业会话的 Codex 还没有登录。请先运行：diyu-studio login（只需一次，用浏览器确认；不复制个人 Codex 的登录）')
    print(f'[diyu-studio] {env["STUDIO_HOST"]} · 模型 {env["STUDIO_MODEL"]} · 快照 {argv[2]}', file=sys.stderr)
    os.execvpe(argv[0], argv, env)

def doctor(root):
    """Everything `launch` depends on, said once. Returns (text, ok)."""
    root = Path(root).resolve()
    binding = read_json(root / 'binding.json') or {}
    rows, bad = [], []
    def row(label, value, problem=''):
        rows.append(f'{"✗" if problem else "✓"} {label}：{value}' + (f'　← {problem}' if problem else ''))
        if problem:bad.append(f'{label}：{problem}')
    live = current(root)
    row('生效版本', live or '无', '' if live else '尚未激活任何版本')
    python = binding.get('python')
    row('解释器', python or '未绑定', '' if python and os.access(python, os.X_OK) else '请在部署侧 bind --python')
    row('项目目录', binding.get('projects') or '未绑定', '' if binding.get('projects') else '请在部署侧 bind')
    if live and python and os.access(python, os.X_OK):
        try:
            info = snapshot_doctor(os.path.realpath(root / 'current'), python)
            row('快照检查', f'Python {info.get("python")}，Pillow {info.get("pillow")}，PDF 核验 {info.get("pdf") or "—"}', info.get('problem') or '')
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            row('快照检查', '未完成', str(e)[-200:])
    if live:
        real = os.path.realpath(root / 'current')       # Codex's sandbox refuses a linked working root: the desktop app has to open this, not `current`
        distro = os.environ.get('WSL_DISTRO_NAME')
        row('桌面应用打开的文件夹', real + (f'（Windows 里：\\\\wsl.localhost\\{distro}{real.replace("/", chr(92))}）' if distro else ''))
    try:exe, why = codex_exe(binding), ''
    except ValueError as e:exe, why = None, str(e)
    path_exe = shutil.which('codex')
    row('Codex', f'{exe} {codex_version(exe)}' if exe else '未找到', why)
    if exe and path_exe and os.path.realpath(path_exe) != os.path.realpath(exe):rows.append(f'  注：当前 PATH 里的 codex 是 {path_exe}，与绑定的不同；启动器用绑定的那一个')
    home = binding.get('codex_home')
    row('Codex 专用目录', home or '未记录', '' if home else '请在部署侧重新执行 bind')
    if exe and home:
        env = {**{k: v for k, v in os.environ.items() if k not in DROP}, 'CODEX_HOME': home}
        ok = Path(home).is_dir() and logged_in(exe, env)
        row('登录', '已登录' if ok else '未登录', '' if ok else '请运行：diyu-studio login')
        row('模型', model_of(home) or '未设置（首次启动时写入默认值）')
    return '\n'.join(rows), not bad

def login(root, extra=()):
    binding = read_json(Path(root) / 'binding.json') or {}
    need(binding.get('codex_home'), '尚未记录 Codex 专用目录，请先在部署侧重新执行 bind')
    exe = codex_exe(binding)
    prepare(binding['codex_home'])
    env = {**{k: v for k, v in os.environ.items() if k not in DROP}, 'CODEX_HOME': binding['codex_home'], 'HOME': str(Path(binding['codex_home']) / 'home')}
    os.execvpe(exe, [exe, 'login', *extra], env)

def main(argv, root):
    try:
        if argv[:1] in (['-h'], ['--help'], ['help']):
            print(USAGE)
            return 0
        if argv[:1] == ['doctor']:
            text, ok = doctor(root)
            print(text)
            return 0 if ok else 3
        if argv[:1] == ['login']:return login(root, argv[1:])
        launch(root, argv)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        print('未完成：' + str(e), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:], Path(os.path.realpath(__file__)).parent))
