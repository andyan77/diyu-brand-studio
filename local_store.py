"""Local single-writer guard. Only generated, unregistered paths can be quarantined."""
import os, re, json, shutil, uuid, time
from contextlib import contextmanager
from pathlib import Path

@contextmanager
def writer(root):
    root.parent.mkdir(parents=True,exist_ok=True)
    with (root.parent/('.'+root.name+'.lock')).open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            if not f.tell():f.write(b'0');f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        yield

def inspect(root,d):
    leftovers=[]
    for folder,pattern in [('assets',r'a\d{4,}'),('runs',r'r\d{4,}'),('exports',r'e\d{4,}(\.zip)?')]:
        for p in (root/folder).glob('*'):
            if ((re.fullmatch(pattern,p.name) and p.stem not in d[folder])
                or (folder=='exports' and re.fullmatch(r'e\d{4,}\.part',p.name))
                or (folder=='exports' and p.suffix=='.zip' and 'files' in d['exports'].get(p.stem,{}) and not d['exports'][p.stem].get('zip'))):   # a zip the record does not name: a pack that was cut short before it was recorded
                leftovers.append(p.relative_to(root).as_posix())
    registered={Path(h['path']).parent.name for h in d.get('history',[])}
    for p in (root/'reviews').glob('*'):
        if re.fullmatch('[0-9a-f]{64}',p.name) and p.name not in registered:leftovers.append('reviews/'+p.name)
    if (root/'project.tmp').exists():leftovers.append('project.tmp')
    return dict(orphans=sorted(leftovers),backups=sorted(p.name for p in (root/'recovery').glob('*') if p.is_dir()))

def repair(root,d):
    found=inspect(root,d)['orphans']
    if not found:raise ValueError('没有需要隔离的残留')
    b=root/'recovery'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    b.mkdir(parents=True)
    shutil.copyfile(root/'project.json',b/'project.json')
    for rel in found:
        dest=b/rel
        dest.parent.mkdir(exist_ok=True)
        (root/rel).rename(dest)
    return str(b)

def compare(d,expected):
    actual=d.get('revision',0)
    if expected!=actual:
        p=d['contract'].get('plan',{})
        raise ValueError(f"版本冲突：期望 {expected}，当前 {actual}。当前范围 {p.get('name','自由')}，静态 {p.get('total',0)} 张。请查看差异后重新提交。")
