"""Where project data lives and whether it may be written: the one resolver for every entry point.

dev      No runtime.json beside this file, so this is a source tree. Only a marked sandbox is opened.
runtime  runtime.json present, so this is a built snapshot under <install>/releases/<id>. Only the Projects
         directory bound by the deployment is opened, and the environment cannot change it.
A root is a directory carrying MARKER. Its kind must match the mode, so a development process cannot open
production data and a runtime process cannot open a sandbox, whatever the environment says.
"""
import importlib, json, os, sys, tempfile, uuid
from pathlib import Path
from typing import NamedTuple

BASE = Path(__file__).resolve().parent

def bound_python(base=BASE):
    """The interpreter the deployment recorded at `bind --python`, for a runtime snapshot under <install>/releases/<id>; else None.
    Defined before the version guard so that a too-old interpreter can be told which one to use (plain json and pathlib only)."""
    base = Path(base)
    if base.parent.name != 'releases' or not (base / 'runtime.json').is_file():return None
    try:value = json.loads((base.parent.parent / 'binding.json').read_text(encoding='utf8')).get('python')
    except (OSError, ValueError, AttributeError):return None
    return value if isinstance(value, str) and value else None

def python_hint(base=BASE):
    """A sentence naming the bound interpreter, or '' when there is none or it is the one already running."""
    p = bound_python(base)
    return f'部署绑定的解释器是 {p}，请改用它。' if p and os.path.abspath(sys.executable) != p else ''

if sys.version_info < (3, 11):
    raise SystemExit(f'需要 Python 3.11 及以上，当前 {sys.version.split()[0]}。请改用 3.11+ 的解释器运行。{python_hint()}')

DATA_FORMAT = 2          # highest project schema this build reads and writes
MARKER = '.studio-root.json'
MODULES = ('studio', 'quality', 'delivery', 'local_store', 'archive', 'benchmark', 'workspace')

class Location(NamedTuple):
    mode: str
    root: Path | None
    problem: str = ''
    notes: tuple = ()
    install: Path | None = None

def _real(p):
    return Path(os.path.realpath(p))

def _json(path):
    try:return json.loads(Path(path).read_text(encoding='utf8'))
    except (OSError, ValueError):return None

def mode(base=BASE):
    return 'runtime' if (Path(base) / 'runtime.json').is_file() else 'dev'

def _is_code(d):
    """A directory holding the product's own files: a source checkout or a runtime snapshot. Deliberately not judged by
    .git: a host sandbox mounts a read-only .git placeholder in the writable roots it hands out (/tmp, --add-dir),
    so a .git beside or above a path says nothing about where the source is."""
    return (d / 'studio.py').is_file() and (d / 'VERSION').is_file()

def _inside_code(p, base):
    return p == base or base in p.parents or p in base.parents or any(_is_code(a) for a in (p, *p.parents))

def _marked(p):
    """Nearest enclosing root marker as (directory, content); content is None when unreadable."""
    for a in (p, *p.parents):
        if (a / MARKER).is_file():return a, _json(a / MARKER)
    return None

def mark_root(path, kind, fmt=0, rid=None):
    path = Path(path)
    record = dict(schema=1, kind=kind, id=rid or uuid.uuid4().hex, format=fmt)
    tmp = path / f'{MARKER}.{uuid.uuid4().hex[:8]}.tmp'
    try:
        tmp.write_text(json.dumps(record), encoding='utf8')
        os.replace(tmp, path / MARKER)
    finally:
        tmp.unlink(missing_ok=True)          # a failed marking leaves nothing behind that would make the directory look used
    return record

def _closed(m, problem, install=None):
    return Location(m, None, problem, (), install)

def _dev(base, env, tmp):
    default = None
    if not env.get('STUDIO_HOME'):
        default = Path(tmp or tempfile.gettempdir()) / f'diyu-studio-sandbox-{os.getuid() if hasattr(os, "getuid") else 0}'
    raw = env.get('STUDIO_HOME') or str(default / 'Projects')
    p = Path(raw).expanduser()
    if p.is_symlink():
        return _closed('dev', f'沙箱路径本身是符号链接：{p}。请改用真实目录。')
    c = _real(p)
    if _inside_code(c, base):
        return _closed('dev', f'开发态沙箱不能位于源码目录内或包含源码：{c}。请改用源码之外的空目录。')
    hit = _marked(c)
    if hit and (hit[1] or {}).get('kind') != 'sandbox':
        return _closed('dev', f'{hit[0]} 是生产项目目录或标记已损坏，开发态拒绝读写。开发只使用沙箱。')
    if c.exists():
        if not c.is_dir():
            return _closed('dev', f'{c} 不是目录。')
        if not (c / MARKER).is_file():
            if any(c.iterdir()):
                return _closed('dev', f'{c} 是非空目录且没有沙箱标记，不能当作沙箱。请改用空目录。')
            mark_root(c, 'sandbox')
    else:
        if default:default.mkdir(parents=True, exist_ok=True, mode=0o700)
        c.mkdir(parents=True, exist_ok=True)
        mark_root(c, 'sandbox')
    return Location('dev', c)

def root_problem(raw, install, base):
    """Static checks for a production Projects path. Returns (canonical path, problem)."""
    p = Path(raw)
    if not p.is_absolute():
        return None, f'绑定路径必须是绝对路径：{raw}'
    if p.is_symlink():
        return None, f'绑定路径本身是符号链接：{p}。请绑定真实目录。'
    c = _real(p)
    if _inside_code(c, base):
        return None, f'绑定路径位于源码或运行快照内：{c}'
    if install and (c == install or install in c.parents or c in install.parents):
        return None, f'绑定路径与安装根重叠：{c}。项目数据必须在运行目录之外。'
    return c, ''

def _runtime(base, env):
    manifest = _json(base / 'runtime.json')
    if not isinstance(manifest, dict):
        return _closed('runtime', f'运行清单损坏：{base / "runtime.json"}')
    if base.parent.name != 'releases':
        return _closed('runtime', f'运行快照必须位于 <安装根>/releases/<版本>/ 下，当前位置 {base}')
    install = base.parent.parent
    if 'STUDIO_HOME' in env:
        return _closed('runtime', '生产态拒绝环境变量 STUDIO_HOME（防止被继承的环境把生产流量改道）。请取消该变量后重试。', install)
    binding = _json(install / 'binding.json')
    if not isinstance(binding, dict) or not binding.get('projects'):
        return _closed('runtime', f'尚未绑定项目目录。请由部署侧执行：python tools/runtime.py bind --root {install} --projects <项目目录>', install)
    c, problem = root_problem(binding['projects'], install, base)
    if problem:return _closed('runtime', problem, install)
    if not c.is_dir():
        return _closed('runtime', f'绑定的项目目录不存在：{c}。本版本不会自行创建。', install)
    hit = _json(c / MARKER) if (c / MARKER).is_file() else None
    if hit is None:
        return _closed('runtime', f'项目目录没有可读的根标记：{c}。它不是由部署绑定创建的目录。', install)
    if hit.get('kind') != 'production':
        return _closed('runtime', f'{c} 是沙箱目录，运行态拒绝使用。', install)
    if hit.get('id') != binding.get('id'):
        return _closed('runtime', f'项目目录标识与绑定不一致：{c}', install)
    if hit.get('format', 0) > DATA_FORMAT:
        return _closed('runtime', f'项目数据格式 {hit["format"]} 比本版本支持的 {DATA_FORMAT} 新，拒绝读写。请激活更新的版本。', install)
    return Location('runtime', c, install=install)

def locate(base=BASE, env=None, tmp=None):
    base = Path(base)
    env = os.environ if env is None else env
    loc = _runtime(base, env) if mode(base) == 'runtime' else _dev(base, env, tmp)
    legacy = base / 'Projects'
    notes = (f'发现旧 Projects 目录 {legacy}：本版本不读取也不迁移其中内容，需要迁移请由负责人另行授权。',) if legacy.is_dir() else ()
    return loc._replace(notes=notes)

_LOC = None
def current():
    global _LOC
    if _LOC is None:
        _LOC = locate()
        if _LOC.mode == 'runtime':sys.dont_write_bytecode = True
    return _LOC

def _need_open(loc):
    if loc.root is None:raise ValueError(loc.problem)

def authorize(project, write=True, base=BASE, loc=None):
    """Canonical path of a project folder this process may use, or ValueError with the diagnosis."""
    base = Path(base)
    m = loc.mode if loc else mode(base)
    c = _real(project)
    if m == 'runtime':
        loc = loc or current()
        _need_open(loc)
        if Path(project).is_symlink() or c.parent != loc.root:
            raise ValueError(f'运行态只允许绑定项目目录下的项目文件夹：{c}（绑定目录 {loc.root}）')
        if write:_raise_format(loc.root)
        return c
    if _inside_code(c, base):
        raise ValueError(f'开发态不得在源码目录内读写项目：{c}。请使用沙箱目录。')
    hit = _marked(c)
    if not hit or (hit[1] or {}).get('kind') != 'sandbox':
        raise ValueError(f'开发态只打开带沙箱标记的目录：{c}。请用默认沙箱或 STUDIO_HOME 指向的沙箱；既有的真实项目目录一律拒绝。')
    return c

def _raise_format(root):
    m = _json(root / MARKER) or {}
    if m.get('format', 0) < DATA_FORMAT:
        mark_root(root, m.get('kind', 'production'), DATA_FORMAT, m.get('id'))

def record_format(path, base=BASE, loc=None):
    """Call right before data is put into the production root by a path that has no project to authorize (a restore):
    it records the format so older builds stop. Called after the input is validated, so a refused restore changes nothing."""
    if (loc.mode if loc else mode(Path(base))) != 'runtime':return
    loc = loc or current()
    _need_open(loc)
    c = _real(path)
    if c == loc.root or loc.root in c.parents:_raise_format(loc.root)

def guard_target(path, base=BASE, loc=None):
    """Canonical path for a file or folder this process creates outside a project (backups)."""
    base = Path(base)
    c = _real(path)
    if _inside_code(c, base):
        raise ValueError(f'写入目标不能在源码或运行快照内：{c}。表单与临时文件请写到临时目录（$TMPDIR）下，不要用相对路径。')
    m = loc.mode if loc else mode(base)
    hit = _marked(c)
    if m == 'runtime':
        loc = loc or current()
        _need_open(loc)
        if loc.install and (c == loc.install or loc.install in c.parents):
            raise ValueError(f'写入目标不能在安装根内：{c}')
        if hit and (hit[1] or {}).get('kind') == 'production' and loc.root != hit[0]:
            raise ValueError(f'写入目标位于另一个生产项目目录：{c}')
    elif hit and (hit[1] or {}).get('kind') != 'sandbox':
        raise ValueError(f'写入目标位于生产项目目录内，开发态拒绝：{c}')
    return c

def diagnose():
    loc = current()
    startup = []        # what stops the code from starting at all; a missing binding is deployment state, not this
    manifest = _json(BASE / 'runtime.json') or {}
    info = dict(mode=loc.mode, version=(BASE / 'VERSION').read_text(encoding='ascii').strip(), id=manifest.get('id'),
                channel=manifest.get('channel'), commit=manifest.get('commit'), python=sys.version.split()[0],
                data_format=DATA_FORMAT, root=str(loc.root) if loc.root else None,
                install=str(loc.install) if loc.install else None, notes=list(loc.notes),
                executable=sys.executable, bound_python=bound_python())
    try:
        import PIL
        info['pillow'] = PIL.__version__
    except ImportError:
        info['pillow'] = None
    info['imports'] = 'ok'
    for name in MODULES:
        try:importlib.import_module(name)
        except Exception as e:
            info['imports'] = f'失败 {name}: {e}'
            startup.append(info['imports'])
            break
    if info['imports'] == 'ok' and loc.mode == 'runtime':
        broken = sys.modules['quality'].image_decode_error()      # the product's own check of what it will need: an import of PIL would not show a missing codec
        if broken:startup.append(f'图片解码不可用（{broken}），请按 requirements.txt 安装 Pillow。' + python_hint())
        pdf=sys.modules['quality'].pdf_error()          # PDFs are a deliverable kind: a deployment that cannot render one cannot check one
        info['pdf']=pdf and '不可用' or '可渲染'
        if pdf:startup.append(f'PDF 核验不可用（{pdf}），请按 requirements.txt 安装 PyMuPDF。' + python_hint())
    info['startup'] = '；'.join(startup)
    info['problem'] = '；'.join([*([loc.problem] if loc.problem else []), *startup])
    return info

if __name__ == '__main__':
    print(json.dumps(diagnose(), ensure_ascii=False, indent=2))
