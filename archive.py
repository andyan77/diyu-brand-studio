"""Copy and verify a local project, keeping source and destination independent."""
from pathlib import Path
import shutil,uuid,json,contextlib
import paths
import studio as s

def index(path):
    entries={}
    for p in path.rglob('*'):
        s.ensure(not p.is_symlink(),'请勿在备份中使用链接')
        if p.is_file():entries[p.relative_to(path).as_posix()]=s.digest(p)
    return entries
def validate(root):
    s.verify(root)
    d=s.read(root/'project.json')
    for rid,r in d['runs'].items():
        inp=root/'runs'/rid/'input'
        s.ensure(s.digest(inp/'context.json')==r['context_hash'],'上下文损坏')
        if r.get('input_zip'):
            s.ensure(s.digest(inp.parent/'input.zip')==r['input_zip'],'任务包校验失败')
        c=s.read(inp/'context.json')
        for k,h in c['profiles'].items():s.ensure(s.digest(inp/(k+'.md'))==h,'角色快照损坏')
        for x in c['materials']:s.check(inp,x)
    return d
def copy(src,dst,restore=False):
    src=src.resolve();dst=paths.guard_target(dst)
    s.ensure(src.is_dir() and not dst.exists() and src not in dst.parents,'请选择不同且不存在的目标路径')
    with (contextlib.nullcontext() if restore else s.local_store.writer(src)):   # a restore only reads its source: no lock beside it
        record=src/'backup.json'
        data=src/'project' if restore else src
        if restore:
            s.ensure(s.read(record)['files']==index(data),'备份哈希不符，源目录不变')
        validate(data)
        paths.record_format(dst)   # input is valid; from here on data goes into the root
        tmp=dst.parent/('.copy-'+uuid.uuid4().hex)
        tmp.mkdir(parents=True)
        try:
            target=tmp if restore else tmp/'project'
            expected=index(data)
            shutil.copytree(data,target,dirs_exist_ok=True)
            s.ensure(index(target)==expected,'复制校验失败')
            validate(target)
            if not restore:s.write(tmp/'backup.json',dict(at=s.now(),files=expected))
            s.ensure(not dst.exists(),'目标已存在')
            tmp.rename(dst)
        finally:
            if tmp.exists():shutil.rmtree(tmp)
    return str(dst)
