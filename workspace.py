"""The one backend entry the model uses: projects, works and deliveries on this machine."""
import json, re, sys, uuid
from pathlib import Path
import paths
LOC=paths.current()
import studio as s

ROOT=LOC.root
def projects():
    return sorted(p.parent.name for p in ROOT.glob('*/project.json') if re.fullmatch('[a-f0-9]{12}',p.parent.name) and not p.parent.is_symlink())

def status(pid):
    root=ROOT/pid
    d=s.read(root/'project.json')
    return dict(id=pid,title=d['title'],revision=d.get('revision',0),scope=d['contract'],
                decisions=s.active(d),assets={k:[v['name'],v['audience'],v['sha256']] for k,v in d['assets'].items()},
                works=s.works(ROOT/pid,d),
                runs={k:dict(role=r['role'],task=r['job'],take=r['take'],status=r['status'],
                input=str(root/'runs'/k/'input'),output=str(root/'runs'/k/'output')) for k,r in d['runs'].items()},
                exports=list(d['exports']),health=s.local_store.inspect(root,d),
                history_records=[k for k in ('criteria','candidate','assess','opinion','sign','return-work','revoke') if k in d])     # written by earlier versions; kept and readable, this version writes none

def main(args):
    if args[:1]==['doctor']:return paths.diagnose()
    s.ensure(ROOT is not None,'\n'.join([LOC.problem,*LOC.notes]))
    if not args or args[0]=='list':
        return {k:s.read(ROOT/k/'project.json')['title'] for k in projects()}
    if args[0]=='restore':
        import archive
        s.ensure(len(args)==2,'restore 备份目录')
        key=uuid.uuid4().hex[:12]
        archive.copy(Path(args[1]),ROOT/key,True)
        return status(key)
    if args[0]=='new':
        pid=uuid.uuid4().hex[:12]
        q=s.parser().parse_args([str(ROOT/pid),'init',*args[1:]])
        s.run(q)
        return status(pid)
    pid=args.pop(0)
    if pid=='only':
        ids=projects()
        s.ensure(len(ids)==1,'项目不唯一或尚未建项。请先 list，再指定项目编号或 new')
        pid=ids[0]
    s.ensure(pid in projects(),'未找到项目。请先 list')
    if args and args[0]=='backup':
        import archive
        s.ensure(len(args)==2,'backup 新目录')
        return archive.copy(ROOT/pid,Path(args[1]))
    if args and args[0]=='eval':
        import benchmark
        s.ensure(len(args)>1,'eval options / pair / show / vote / report')
        return benchmark.run(ROOT/pid,args[1],s.read(Path(args[2])) if len(args)>2 else {})
    if args in ([],['status']):return status(pid)
    preview=args[0]=='preview'
    if preview:args[0]='plan'
    q=s.parser().parse_args([str(ROOT/pid),*args])
    if preview:
        d=s.read(ROOT/pid/'project.json')
        old=d['contract'].get('plan',{})
        new=s.delivery.make(d,q.preset,s.read(Path(q.qty)) if q.qty else None,q.spec,q.basis)
        return dict(revision=d.get('revision',0),before=old.get('name','自由'),after=new['name'],
                    spec=[old.get('spec',''),new['spec']],delta={k:[old.get('qty',{}).get(k,0),v]
                    for k,v in new['qty'].items() if old.get('qty',{}).get(k,0)!=v})
    s.ensure(q.cmd!='init','使用 new 创建')
    if q.cmd in ('show','health','audit','verify','works'):return s.run(q)
    s.ensure(q.expect is not None,'请先 status，再在编号后添加 --expect 版本号')
    result=s.run(q)
    return dict(result=result,project=status(pid))

if __name__=='__main__':
    try:
        x=main(sys.argv[1:])
        print(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,indent=2))
        if sys.argv[1:2]==['doctor'] and x['problem']:sys.exit(3)
    except (OSError,ValueError,KeyError) as e:raise SystemExit(str(e))
