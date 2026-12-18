"""Runtime package: build, bind, install, activate, rollback. Independent actions, none implies another.

python tools/runtime.py build [--release] [--source DIR] [--out DIR]
python tools/runtime.py verify PACKAGE
python tools/runtime.py bind --root ROOT --projects DIR [--rebind] [--python EXE] [--codex-home DIR] [--codex EXE]
python tools/runtime.py install PACKAGE --root ROOT [--python EXE] [--sha256 DIGEST]
python tools/runtime.py activate ID --root ROOT [--python EXE]
python tools/runtime.py rollback ID --root ROOT [--python EXE]
python tools/runtime.py status --root ROOT
python tools/runtime.py launch --root ROOT [-- CODEX ARGS]    same as ROOT/diyu-studio, which is what the operator runs (see tools/launcher.py)

Layout under ROOT: releases/<id>/ immutable snapshots, current -> releases/<id> the only live pointer,
binding.json the deployment's Projects directory, the interpreter that runs the snapshot and the studio's own Codex home; diyu-studio the operator's launcher. The pointer is the only record of which version is live: nothing
else is kept that could go stale, so going back means naming the version (activate output shows the one just left).
"""
import argparse, contextlib, hashlib, io, json, os, re, shutil, stat, subprocess, sys, tarfile, tempfile, zipfile
from datetime import datetime, timezone
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import paths
from tools import integrity, launcher
from tools.release import git

PRODUCT = 'diyu-brand-studio'
MANIFEST = 'runtime.json'
# The whole runtime payload. Anything not listed here never ships: no tests, samples, demos, qa, docs or dev instructions.
SOURCE = ('VERSION', 'requirements.txt', 'studio.py', 'workspace.py', 'paths.py', 'quality.py', 'delivery.py',
          'local_store.py', 'archive.py', 'benchmark.py', 'delivery.json', 'rules.json',
          'evals/cases.json', 'experts/SHARED.md', 'experts/V1.md', 'experts/V2.md', 'experts/V5.md')
GENERATED = {'AGENTS.md': 'runtime_templates/instructions.md',
             '.agents/skills/visual-studio/SKILL.md': 'runtime_templates/visual-studio.skill.md',
             '.codex/config.toml': 'runtime_templates/codex-project.toml'}
PAYLOAD = frozenset((*SOURCE, *GENERATED))
# What 1.0.2-rc.7 and earlier also shipped (the web workbench). A snapshot of one of those versions may carry all three or none, so going back to
# it stays possible; a later version never carries them, and any other extra or missing file is refused for every version.
RETIRED = frozenset(('app.py', 'forms.py', 'index.html'))
def _upto(version, rc):
    base, _, n = version.partition('-rc.')
    return (tuple(map(int, base.split('.'))), int(n) if n else 10**6) <= ((1, 0, 2), rc)
def _shipped_web(version):return _upto(version, 7)
# The project-level Codex config (memory boundary) first shipped in 1.0.2-rc.9; a snapshot of 1.0.2-rc.8 or earlier has no such file, and going back to it stays possible.
BOUNDARY = '.codex/config.toml'
VERSION_RE = r'\d+\.\d+\.\d+(?:-rc\.\d+)?'
ID_RE = VERSION_RE + r'(?:\+cand\.[0-9a-f]{12})?'
EPOCH = (1980, 1, 1, 0, 0, 0)
# Codex 0.177.4 puts these three empty directories into the working root of a sandboxed session and removes them again afterwards. In a sealed
# (0555) snapshot the removal is refused, so the first command of a fresh snapshot exits 101 (audit D-09; observed, then verified here). A
# snapshot installed with them already in place never triggers it. They hold nothing and are not part of the manifest's file set.
HOST_PLACEHOLDERS = ('.git', '.codex', '.aws')

def need(ok, message):
    if not ok:raise ValueError(message)

def now():
    return datetime.now(timezone.utc).isoformat()

def sha(data):
    return hashlib.sha256(data).hexdigest()

# ---- build -------------------------------------------------------------------------------------

def _archive(source, wanted):
    r = subprocess.run(['git', '-C', str(source), 'archive', '--format=tar', 'HEAD', '--', *wanted], capture_output=True)
    need(r.returncode == 0, '读取提交内容失败：' + r.stderr.decode('utf8', 'replace').strip())
    found = {}
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        for member in t:
            if member.isfile():found[member.name] = t.extractfile(member).read()
    need(set(found) == set(wanted), '提交中缺少运行包文件：' + ', '.join(sorted(set(wanted) - set(found))))
    return found

def _put(z, name, data):
    info = zipfile.ZipInfo(name, EPOCH)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    z.writestr(info, data)

def build(source=REPO, out=None, release=False):
    """Package committed content only. The same commit always yields the same bytes."""
    source = Path(source).resolve()
    out = Path(out) if out else REPO / 'release'
    try:commit = git(source, 'rev-parse', '--verify', 'HEAD')
    except subprocess.CalledProcessError:raise ValueError(f'不是 Git 仓库或还没有提交：{source}') from None
    need(not git(source, 'status', '--porcelain', '--untracked-files=no'), '存在未提交的修改。运行包只含已提交内容，请先提交')
    found = _archive(source, [*SOURCE, *GENERATED.values()])
    content = {**{name: found[name] for name in SOURCE}, **{dest: found[src] for dest, src in GENERATED.items()}}
    version = content['VERSION'].decode('ascii').strip()
    need(re.fullmatch(VERSION_RE, version), 'VERSION 格式有误')
    tag = None
    if release:
        need(not git(source, 'status', '--porcelain'), '正式发布需要干净的工作树：存在未提交的修改或未跟踪文件')
        tag = 'v' + version
        try:same = git(source, 'rev-parse', '--verify', '--quiet', tag + '^{commit}') == commit
        except subprocess.CalledProcessError:same = False
        need(same, f'标签 {tag} 不存在或不指向 HEAD，不能作为正式版本。候选包请不加 --release')
    rid = version if release else f'{version}+cand.{commit[:12]}'
    manifest = dict(schema=1, product=PRODUCT, id=rid, version=version, channel='release' if release else 'candidate',
                    commit=commit, tag=tag, data_format=paths.DATA_FORMAT,
                    files={name: sha(data) for name, data in sorted(content.items())})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in sorted(content):_put(z, name, content[name])
        _put(z, MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode('utf8'))
    target = out / f'diyu-studio-runtime-{rid}.zip'
    out.mkdir(parents=True, exist_ok=True)
    if target.exists():
        need(target.read_bytes() == buf.getvalue(), f'同名运行包已存在且内容不同，拒绝覆盖：{target}')
        return target
    tmp = target.with_suffix('.part')
    tmp.write_bytes(buf.getvalue())
    os.replace(tmp, target)
    return target

# ---- verify ------------------------------------------------------------------------------------

def _read(package, blob=None):
    package = Path(package)
    need(package.is_file(), f'找不到运行包 {package}')
    blob = package.read_bytes() if blob is None else blob
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            infos = z.infolist()
            names = [i.filename for i in infos]
            need(len(set(names)) == len(names), '包内有重复成员')
            total = 0
            for i in infos:
                n = i.filename
                need(n and not n.startswith('/') and '\\' not in n and all(p not in ('', '.', '..') for p in n.split('/')),
                     f'成员路径不安全 {n!r}')
                need(not i.is_dir() and stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG), f'成员不是普通文件 {n}')
                total += i.file_size
                need(total <= 200 * 1024 * 1024, '运行包过大')
            need(MANIFEST in names, '缺少 runtime.json')
            raw = z.read(MANIFEST)
            data = {n: z.read(n) for n in names if n != MANIFEST}
    except (zipfile.BadZipFile, EOFError) as e:
        raise ValueError(f'运行包损坏：{e}') from None
    return _manifest(raw, data), raw, data

def _shape(m):
    """What a manifest may claim, judged by this tool and not by the package: the fixed payload set, a full commit,
    and an id, channel and tag that agree with each other. Install and activate both apply it."""
    need(isinstance(m, dict) and m.get('schema') == 1 and m.get('product') == PRODUCT, '运行清单格式不符')
    need(re.fullmatch(r'[0-9a-f]{40}', str(m.get('commit'))), '清单缺少完整提交号')
    files = m.get('files')
    need(isinstance(files, dict), '清单缺少文件表')
    channel, version = m.get('channel'), str(m.get('version'))
    need(re.fullmatch(VERSION_RE, version) and channel in ('release', 'candidate'), '清单版本或通道不符')
    payload = PAYLOAD - {BOUNDARY} if _upto(version, 8) else PAYLOAD
    allowed = payload | RETIRED if _shipped_web(version) else payload
    need(set(files) in (payload, allowed), f'文件集合不是运行包的固定集合：多出 {sorted(set(files) - allowed)}，缺少 {sorted(payload - set(files))}')
    need(m.get('id') == (version if channel == 'release' else f"{version}+cand.{m['commit'][:12]}"), '清单标识与版本、提交号或通道不符')
    need(m.get('tag') == ('v' + version if channel == 'release' else None), '清单标签与通道不符')
    need(type(m.get('data_format')) is int, '清单缺少数据格式')
    return m

def _manifest(raw, data):
    try:m = json.loads(raw)
    except ValueError:raise ValueError('runtime.json 无法解析') from None
    _shape(m)
    need(set(m['files']) == set(data), '文件集合与清单不一致')
    for name, digest in m['files'].items():
        need(sha(data[name]) == digest, f'文件内容与清单不符 {name}')
    need(data['VERSION'].decode('ascii', 'replace').strip() == m['version'], '清单版本与 VERSION 文件不符')
    return m

def verify(package):
    """Check a package in memory: members, paths, manifest and every SHA-256. Returns the manifest."""
    return _read(package)[0]

# ---- install -----------------------------------------------------------------------------------

def _tree(path):
    found = set()
    for folder, dirs, files in os.walk(path):
        for name in [*files, *dirs]:
            p = Path(folder, name)
            need(not p.is_symlink(), f'快照内出现符号链接 {p}')
        found.update(Path(folder, f).relative_to(path).as_posix() for f in files)
    return found

def _verify_tree(path, m, raw=None):
    try:integrity.check_files(path, m['files'])
    except SystemExit as e:raise ValueError(str(e)) from None
    need(_tree(path) == {*m['files'], MANIFEST}, f'快照文件集合与清单不一致：{path}')
    need(raw is None or (Path(path) / MANIFEST).read_bytes() == raw, '快照清单与运行包不一致')

def seal(path):
    for folder, dirs, files in os.walk(path, topdown=False):
        for f in files:os.chmod(os.path.join(folder, f), 0o444)
        os.chmod(folder, 0o555)

def unseal(path):
    """Restore write permission so a snapshot can be deleted. Never follows links."""
    path = Path(path)
    if not path.is_dir() or path.is_symlink():return
    for folder, dirs, files in os.walk(path):
        os.chmod(folder, os.stat(folder).st_mode | 0o700)
        for f in files:
            p = os.path.join(folder, f)
            if not os.path.islink(p):os.chmod(p, os.stat(p).st_mode | 0o600)

_doctor = launcher.snapshot_doctor      # one definition, shared with the launcher the operator runs
_current = launcher.current

def _startable(path, m, python):
    """The one start check a package must pass before it counts as installed: it must report that nothing is missing."""
    info = _doctor(path, python)
    need(info.get('startup') == '' and info.get('id') == m['id'] and info.get('version') == m['version'],
         '启动检查未通过：' + json.dumps({k: info.get(k) for k in ('startup', 'id', 'version')}, ensure_ascii=False))

def install(package, root, python=None, sha256=None):
    """Unpack beside the target, verify, start-check, then move into releases/. Never touches current.
    A package cannot vouch for itself: a formal (release) package is installed only against the whole-package SHA-256
    taken from a trusted release record; for a candidate the digest is optional and, when given, must match."""
    blob = Path(package).read_bytes() if Path(package).is_file() else None   # read once: digest, parse and install use the same bytes
    digest = sha(blob) if blob is not None else None
    m, raw, data = _read(package, blob)
    need(not sha256 or str(sha256).lower() == digest, f'整包摘要与给定值不符：实际 {digest}')
    need(m['channel'] != 'release' or sha256, '正式版只能凭受信发布记录里的整包摘要安装，请加 --sha256')
    root = Path(root).resolve()
    releases = root / 'releases'
    releases.mkdir(parents=True, exist_ok=True)
    target = releases / m['id']
    if target.exists():
        need((target / MANIFEST).is_file() and (target / MANIFEST).read_bytes() == raw,
             f'版本 {m["id"]} 已安装且内容不同，拒绝覆盖。同版本不同内容须换版本号或提交')
        _verify_tree(target, m, raw)
        _startable(target, m, python)
        return m['id']
    stage = Path(tempfile.mkdtemp(prefix='.staging-', dir=releases))
    try:
        for name, blob in data.items():
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(blob)
        (stage / MANIFEST).write_bytes(raw)
        _verify_tree(stage, m, raw)
        _startable(stage, m, python)
        _verify_tree(stage, m, raw)
        for name in HOST_PLACEHOLDERS:(stage / name).mkdir(exist_ok=True)      # D-09: see HOST_PLACEHOLDERS; .codex already exists, it carries the project config
        seal(stage)
        os.rename(stage, target)
    except BaseException:
        unseal(stage)
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return m['id']

# ---- bind / activate / rollback ------------------------------------------------------------------

def _json(path):
    try:return json.loads(Path(path).read_text(encoding='utf8'))
    except (OSError, ValueError):return None

def _write(path, value):
    tmp = Path(path).with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    os.replace(tmp, path)

def _interpreter(exe):
    """Absolute path of an interpreter that can serve the snapshot: Python 3.11+ whose Pillow handles every image kind the checks
    accept (the product's own check, not an import). The path is kept as given: a venv's python is a link, and following it would lose the venv."""
    p = os.path.abspath(os.path.expanduser(str(exe)))
    need(os.path.isfile(p) and os.access(p, os.X_OK), f'解释器不存在或不可执行：{p}')
    # paths first: its guard speaks for a Python that is too old. Only the product's own sentinel counts: a program that ignores -c and exits 0 proves nothing.
    code = 'import sys; sys.path.insert(0, sys.argv[1]); import paths, quality; print(quality.image_decode_error() or quality.pdf_error() or "studio-python-ok")'
    r = subprocess.run([p, '-c', code, str(REPO)], capture_output=True, text=True, timeout=60)
    said = (r.stdout.strip() or r.stderr.strip())
    need(r.returncode == 0 and said == 'studio-python-ok', f'解释器须是 3.11 及以上，Pillow 能解码产品接受的全部图片格式，PyMuPDF 能渲染 PDF 页面：{p}。{said[-200:]}')
    return p

def _codex_home(raw, root, projects):
    """The studio's own Codex home. Never the operator's personal one, and not inside the install root, the Projects directory or the source."""
    p = Path(os.path.abspath(os.path.expanduser(str(raw))))
    need(not p.is_symlink(), f'Codex 专用目录不能是符号链接：{p}')
    need(not p.exists() or p.is_dir(), f'Codex 专用目录的路径已被一个文件占用：{p}')
    real = Path(os.path.realpath(p))
    personal = {Path(os.path.realpath(Path.home() / '.codex')), *([Path(os.path.realpath(os.environ['CODEX_HOME']))] if os.environ.get('CODEX_HOME') else [])}
    need(real not in personal, f'{p} 是你个人的 Codex 目录。商业会话必须用专用目录，否则个人的工程约定、技能与登录会进入商业会话')
    for other, what in ((root, '安装根'), (projects, '项目目录'), (REPO, '源码目录')):
        other = Path(os.path.realpath(other))
        need(real != other and other not in real.parents and real not in other.parents, f'Codex 专用目录不能与{what}重叠：{p}')
    return real

def _shebang_ok(python):
    need(not any(ch.isspace() for ch in python), f'解释器路径含空白字符，无法写入启动脚本：{python}')

def _stage_launcher(root, python):
    """tools/launcher.py with the bound interpreter as its shebang, written next to its destination ROOT/diyu-studio (beside releases/, so no
    activate or rollback touches it). Nothing is visible until the caller replaces the destination with the returned file."""
    _shebang_ok(python)
    body = Path(launcher.__file__).read_text(encoding='utf8').split('\n', 1)[1]
    tmp = root / '.diyu-studio.new'
    tmp.write_text(f'#!{python}\n{body}', encoding='utf8')
    os.chmod(tmp, 0o755)
    return tmp

def bind(root, projects, rebind=False, python=None, codex_home=None, codex=None):
    """Bind the deployment: the Projects directory, the interpreter that runs the snapshot, the Codex that opens sessions, the studio's own Codex
    home, and write the launcher. Never scans or migrates existing data. Binding again without --python, --codex or --codex-home keeps what is recorded.
    Everything that can refuse is decided first. The writes then go in an order any interruption of which leaves a working deployment: the launcher
    first (it only reads binding.json, so a new launcher over the old binding is a consistent state), the data root next, the binding last."""
    root = Path(root).resolve()
    old = _json(root / 'binding.json')
    interpreter = _interpreter(python) if python else (old or {}).get('python')
    if interpreter:_shebang_ok(interpreter)
    c, problem = paths.root_problem(os.path.abspath(projects), root, REPO)
    need(not problem, problem)
    need(not old or Path(old.get('projects', '')) == c or rebind, f'已绑定到 {old and old.get("projects")}。改绑须显式加 --rebind')
    home = _codex_home(codex_home or (old or {}).get('codex_home') or root.parent / 'CodexHome', root, c)
    exe = codex or (old or {}).get('codex') or shutil.which('codex')
    if exe:
        exe = os.path.abspath(os.path.expanduser(str(exe)))        # as given: ~/.local/bin/codex is a link that follows Codex's own updates
        need(os.path.isfile(exe) and os.access(exe, os.X_OK), f'Codex 不存在或不可执行：{exe}')
    marker = None
    if c.exists():
        need(c.is_dir(), f'{c} 不是目录')
        marker = _json(c / paths.MARKER) if (c / paths.MARKER).is_file() else None
        if marker:need(marker.get('kind') == 'production', f'{c} 带有沙箱标记，不能作为生产项目目录')
        else:need(not any(c.iterdir()), f'{c} 非空且没有生产标记。本工具不扫描也不迁移既有数据，请先交负责人决定迁移方式')
    root.mkdir(parents=True, exist_ok=True)                        # staging: nothing the running deployment reads changes yet
    staged = _stage_launcher(root, interpreter) if interpreter else None
    pending, backup, target = root / '.binding.new', root / '.diyu-studio.old', root / 'diyu-studio'
    made, new_text, left = not c.exists(), None, []
    try:
        home.mkdir(parents=True, exist_ok=True)
        os.chmod(home, 0o700)
        rid = marker.get('id') if marker else None
        if not marker:
            c.mkdir(parents=True, exist_ok=True)
            rid = paths.mark_root(c, 'production')['id']
        new_text = json.dumps(dict(schema=1, projects=str(c), id=rid, at=now(), codex_home=str(home), **({'codex': exe} if exe else {}),
                                   **({'python': interpreter} if interpreter else {})), ensure_ascii=False, indent=2)
        pending.write_text(new_text, encoding='utf8')
        if staged:
            if target.exists():shutil.copy2(target, backup)        # made now, so putting the old launcher back later is one rename and needs no free space
            os.replace(staged, target)
        os.replace(pending, root / 'binding.json')                 # the single act that makes the new binding the live one
    except BaseException as e:
        live = root / 'binding.json'
        if new_text is not None and live.is_file() and live.read_text(encoding='utf8') == new_text:
            raise                                                  # the new binding took effect, however the call ended: the deployment is the complete new one
        def undo(step):                                            # decided from what is on disk, not from how far the code got
            try:step()
            except OSError as err:left.append(str(err))
        if staged and not staged.exists():                         # the launcher was swapped in: the old one goes back, or none if there was none
            undo(lambda: os.replace(backup, target) if backup.exists() else target.unlink(missing_ok=True))
        if not marker:                                             # this call marked the data root, or was about to
            undo(lambda: (c / paths.MARKER).unlink(missing_ok=True))
            if made and c.exists():undo(c.rmdir)
        if left:e.add_note('撤销未完成，请检查安装根与项目目录后重新执行 bind：' + '；'.join(left))
        raise
    finally:
        for f in (staged, pending, *(() if left else (backup,))):
            if f:f.unlink(missing_ok=True)
    return dict(root=str(root), projects=str(c), id=rid, python=interpreter, codex=exe, codex_home=str(home),
                launcher=str(root / 'diyu-studio') if interpreter else None)

launch_plan = launcher.plan
launch = launcher.launch

def _busy(root):
    need(Path('/proc').is_dir(), '无法检查运行中的进程（需要 Linux /proc），拒绝切换')
    real = os.path.realpath(root)
    prefixes = tuple(f'{b}/{d}/' for b in {str(root), real} for d in ('releases', 'current'))
    found = []
    for d in Path('/proc').iterdir():
        if not d.name.isdigit() or int(d.name) == os.getpid():continue
        try:
            cwd = os.readlink(d / 'cwd')
            argv = [a.decode('utf8', 'replace') for a in (d / 'cmdline').read_bytes().split(b'\0') if a]
            refs = [cwd, os.readlink(d / 'exe'), *(a if os.path.isabs(a) else os.path.join(cwd, a) for a in argv)]   # relative launches too
        except OSError:continue
        refs = {os.path.normpath(r) for r in refs} | {os.path.realpath(r) for r in refs}
        if any((r + '/').startswith(prefixes) for r in refs):
            found.append(f'{d.name}（{" ".join(argv[:3])}）')
    return found

def activate(version_id, root, python=None):
    """Atomically point current at an installed, verified, startable version. Data is never touched."""
    root = Path(root).resolve()
    need(re.fullmatch(ID_RE, version_id or ''), f'版本号格式不符：{version_id}')
    target = root / 'releases' / version_id
    need(target.is_dir(), f'版本 {version_id} 尚未安装')
    manifest = _json(target / MANIFEST)
    need(isinstance(manifest, dict) and manifest.get('id') == version_id, f'版本 {version_id} 的清单无法读取')
    _shape(manifest)
    _verify_tree(target, manifest)
    link = root / 'current'
    need(link.is_symlink() or not link.exists(), 'current 不是符号链接，拒绝改动')
    before = _current(root)
    if before == version_id:return dict(current=version_id, changed=False)
    info = _doctor(target, python)
    need(not info.get('problem'), '启动检查未通过，保持原版本：' + str(info.get('problem')))
    busy = _busy(root)       # after the slow start check, so the window left between check and move is as short as it can be
    need(not busy, '仍有进程在使用运行快照，请先关闭 Codex 运行会话后再切换：' + '、'.join(busy))
    tmp = root / '.current.new'
    if tmp.is_symlink() or tmp.exists():tmp.unlink()
    try:
        os.symlink(Path('releases') / version_id, tmp)
        os.replace(tmp, link)                      # the commit, and the only thing activate changes: every failure before it leaves the old version in place
    except BaseException:
        with contextlib.suppress(OSError):tmp.unlink(missing_ok=True)   # failure path only, best effort: a leftover link is removed by the next switch, and the original error is the one to show
        raise
    return dict(current=version_id, was=before, changed=True,
                next=f'关闭仍指向旧版本的会话，用 {root}/diyu-studio 重新打开 Codex 运行会话。要回到切换前的版本，用 rollback 指定 was 里的版本号')

def rollback(version_id, root, python=None):
    """Going back is switching to a named installed version: same checks, same single commit. No record of a 'previous' version is kept."""
    return activate(version_id, root, python)

def status(root):
    root = Path(root).resolve()
    releases = root / 'releases'
    binding = _json(root / 'binding.json') or {}
    return dict(current=_current(root),
                resolved=os.path.realpath(root / 'current') if _current(root) else None,    # what to open in a host that has no launcher: never the link itself
                installed=sorted(p.name for p in releases.iterdir() if not p.name.startswith('.')) if releases.is_dir() else [],
                projects=binding.get('projects'), python=binding.get('python'))

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('build');a.add_argument('--release', action='store_true');a.add_argument('--source', default=str(REPO));a.add_argument('--out')
    sub.add_parser('verify').add_argument('package')
    a = sub.add_parser('bind');a.add_argument('--root', required=True);a.add_argument('--projects', required=True);a.add_argument('--rebind', action='store_true');a.add_argument('--python');a.add_argument('--codex-home');a.add_argument('--codex')
    a = sub.add_parser('install');a.add_argument('package');a.add_argument('--root', required=True);a.add_argument('--python');a.add_argument('--sha256')
    a = sub.add_parser('activate');a.add_argument('id');a.add_argument('--root', required=True);a.add_argument('--python')
    a = sub.add_parser('rollback');a.add_argument('id');a.add_argument('--root', required=True);a.add_argument('--python')
    sub.add_parser('status').add_argument('--root', required=True)
    a = sub.add_parser('launch');a.add_argument('--root', required=True);a.add_argument('extra', nargs=argparse.REMAINDER)
    q = p.parse_args(argv)
    try:
        result = {'build': lambda: (lambda t: f'{t}\nSHA-256 {sha(t.read_bytes())}')(build(q.source, q.out, q.release)),
                  'verify': lambda: verify(q.package),
                  'bind': lambda: bind(q.root, q.projects, q.rebind, q.python, q.codex_home, q.codex),
                  'launch': lambda: launch(q.root, q.extra[1:] if q.extra[:1] == ['--'] else q.extra),
                  'install': lambda: install(q.package, q.root, q.python, q.sha256),
                  'activate': lambda: activate(q.id, q.root, q.python),
                  'rollback': lambda: rollback(q.id, q.root, q.python),
                  'status': lambda: status(q.root)}[q.cmd]()
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        raise SystemExit('；'.join(['未完成：' + str(e), *getattr(e, '__notes__', [])]))
    print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == '__main__':main()
