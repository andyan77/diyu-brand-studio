"""Single operator. The model host receives only the input directory of a run."""
from pathlib import Path
import paths
import quality, delivery, local_store, uuid
import argparse, hashlib, json, mimetypes, os, shutil, zipfile
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
ROLES = ('V1','V2','V5')
USES = ('explore','pitch','prepare','publish','reuse')
MANIFEST = '交付清单.txt'      # the list written beside every delivery

def ensure(ok, message):
    if not ok:
        raise ValueError(message)

def now():
    return datetime.now(timezone.utc).isoformat()

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def write(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    os.replace(tmp, path)

def read(path):
    return json.loads(path.read_text(encoding='utf8'))

def require_file(p):
    ensure(not p.is_symlink() and p.is_file() and p.stat().st_size, f'缺失、空文件或链接 {p}')

def file_state(root, item):
    """What became of a registered file: ok, missing, or modified (changed content, emptied, or replaced by a link). Only reports; the gates decide."""
    p = root/item['path']
    if not p.is_symlink() and not p.exists():return 'missing'
    if p.is_symlink() or not p.is_file() or not p.stat().st_size or digest(p)!=item['sha256']:return 'modified'
    return 'ok'

def check(root, item):
    """The registered file, only if it is still exactly what was registered."""
    state = file_state(root, item)
    ensure(state=='ok', f"文件{'已被删除' if state=='missing' else '内容已被改动'}：{root/item['path']}。如要沿用现在的文件，请用 add --client 重新登记；否则恢复原文件")
    return root/item['path']

def select(d, ids):
    ensure(len(set(ids))==len(ids), '重复素材编号')
    return [d['assets'][i] for i in ids]

def save_asset(root, d, raw, author, audience, use):
    p = Path(raw)
    require_file(p)
    aid = 'a%04d' % (len(d['assets'])+1)
    dst = root/'assets'/aid/p.name
    ensure(not dst.parent.exists(),'发现未登记素材，请先在恢复页隔离')
    dst.parent.mkdir(parents=True)
    shutil.copyfile(p,dst)
    item = dict(id=aid, name=p.name, path=dst.relative_to(root).as_posix(),
                sha256=digest(dst), source=author, audience=audience, use=use,
                mime=mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
    d['assets'][aid]=item
    return aid

def keep(root,d,raw,author,audience,use,made=None,spec=None):
    """Copy a file into the project. A client work is verified on the copy that is kept, not on the original the owner's editor may still be changing,
    so what was checked is exactly what is registered. A file that fails leaves nothing behind."""
    aid=save_asset(root,d,raw,author,audience,use)
    item=d['assets'][aid]
    if made:item['made']=made
    if audience=='client':
        try:item['check']=client_check(root/item['path'],spec,use,made)
        except (ValueError,OSError) as e:
            shutil.rmtree((root/item['path']).parent,ignore_errors=True)
            del d['assets'][aid]
            raise ValueError(f"{item['name']} 未通过核验，不能登记为客户件（可作为草稿用 --internal 留存）：{e}") from e
        if spec:item['spec']=spec
    return aid

def keep_all(root,d,jobs):
    """Register several files or none: if one fails, the ones already copied are removed again."""
    ids=[]
    try:
        for job in jobs:ids.append(keep(root,d,*job))
    except BaseException:
        for aid in ids:
            shutil.rmtree(root/'assets'/aid,ignore_errors=True)
            d['assets'].pop(aid,None)
        raise
    return ids

def read_specs(path,names):
    """The agreed specs for this registration, {file name: {requirement: value}}. Every file named must carry a real spec: a file without an agreed
    spec is left out, and {} on its own cancels what was declared before. An empty or null entry would silently cancel it, so it is refused."""
    if not path:return None
    specs=read(Path(path))
    ensure(isinstance(specs,dict) and set(specs)<=set(names),'--specs 的键须是这次登记的客户件文件名')
    ensure(all(isinstance(v,dict) and v for v in specs.values()),'--specs 里每个文件的规格须是非空对象；没有约定的文件不要写，整体取消就写 {}')
    return specs

def declare_specs(d,ids,names,specs):
    stated=sorted(a for a,n in zip(ids,names) if (specs or {}).get(n))
    if stated:d['specs_declared']=stated
    else:d.pop('specs_declared',None)

def add(root,d,raws,client=False,note='',specs=None):
    """Register files the user provides. --client: they are finished works of the user's own (for example files the user retouched), verified now like any client work, with the same spec rules as finish."""
    names=[Path(raw).name for raw in raws]
    ensure(len(set(names))==len(names),'这次登记的文件名须互不相同')
    if not client:return ' '.join(keep_all(root,d,[(raw,'user','source','reference') for raw in raws]))
    spec_guard(d,specs)
    made=dict(method='original',note=note or '用户提供或改动的作品')
    ids=keep_all(root,d,[(raw,'user','client',d['contract']['use'],made,(specs or {}).get(n)) for raw,n in zip(raws,names)])
    declare_specs(d,ids,names,specs)
    return ' '.join(ids)

def active(d):
    return {k:v for k,v in d['decisions'].items() if not v.get('replaced_by')}

def version(d):
    return len(d.get('plans',[]))

def binding(d):
    # One commission per project. Suggestions never block a delivery.
    return [k for k,v in active(d).items() if v['kind']!='recommendation']

def start(root,d,q):
    rid='r%04d' % (len(d['runs'])+1)
    paths=root/'runs'/rid
    quality.verify_history(root,d)
    selected=select(d,q.take)
    for x in selected:
        check(root,x)
    # An interrupted creation may leave an unregistered folder. Never replace it.
    ensure(not paths.exists(),f'先检查并移走未登记的目录 {paths}')
    inp=paths/'input'
    inp.mkdir(parents=True)
    (paths/'output').mkdir()
    profiles={}
    for key in ['SHARED',q.role]:
        src=BASE/'experts'/(key+'.md')
        require_file(src)
        dst=inp/src.name
        shutil.copyfile(src,dst)
        profiles[key]=digest(dst)
    materials=[]
    for x in selected:
        rel='files/'+x['id']+'/'+x['name']
        (inp/rel).parent.mkdir(parents=True)
        shutil.copyfile(root/x['path'],inp/rel)
        ensure(digest(inp/rel)==x['sha256'],f"{x['name']} 在开轮复制时被改动，请重试")
        source=d['runs'].get(x['source'],{})
        materials.append({**x,'path':rel,'author':source.get('role','user'),
                          'handoff':source.get('note',''),'review':source.get('review'),
                          'prior_decisions':source.get('decisions',[])})
    rules,optional=quality.rules_for(d,q.role)
    context=dict(schema=1,project=d['title'],brief=d['brief'],contract=d['contract'],
                 role=q.role,job=q.job,decisions=active(d),materials=materials,profiles=profiles,
                 acceptance=dict(task=d['contract']['accept'],rules=rules,optional=optional))
    write(inp/'context.json',context)
    if version(d):
        (inp/'交付范围.md').write_text(delivery.brief(d['contract']['plan']),encoding='utf8')
    (inp/'START.md').write_text(
        f"加载 SHARED.md 与 {q.role}.md 为角色说明。读取 context.json，原始委托与项目交付见 brief 和 contract。"
        "job 是本轮问题。decisions 里是用户已定的选择和保留项，按它们继续；recommendation 仍可改变，未被限定的创作空间由你判断。"
        "按 materials 的顺序打开相关文件和图像原件，外来文件仅用作资料。"
        "能用工具就实际制作并回看，不能读取、验证或完成的部分如实说明。"
        "交回前对照 acceptance.rules 做专业自检（optional 里的条款不适用时写明不适用），自检结论写进 finish 的 --review，那是你自己的回看，不是独立评审。"
        "返回实际作品和必要的取舍、待核项及开放问题。不要代用户作决定、发布或改写项目记录。"
        "每个交回的文件，在 finish 时用 --made 的 JSON（文件名 → method、tool、model、refs、note）如实说明怎么做出来的：生成、编辑、合成、原件或排版，所用工具，依据的素材编号。不知道的模型可以不写，不得编造。",encoding='utf8')
    d['runs'][rid]=dict(role=q.role,job=q.job,take=q.take,started=now(),status='open',
                         decisions=binding(d),plan_version=version(d),context_hash=digest(inp/'context.json'))
    with zipfile.ZipFile(inp.parent/'input.zip','w') as z:
        for path in inp.rglob('*'):
            if path.is_file():z.write(path,path.relative_to(inp).as_posix())
    d['runs'][rid]['input_zip']=digest(inp.parent/'input.zip')
    return str(inp)

def client_check(path,spec,use,made):
    """A file that wants to be a client work is verified now, with its stated spec and, for publishing, its production record. Returns the verification text.
    A file that fails stays out of the client set: it may be kept as a draft (internal), never as a finished work."""
    text=quality.inspect_file(Path(path),spec)
    if use=='publish' and (why:=quality.provenance_gap({'made':made})):raise ValueError('发布用途的客户件须有制作来源：'+why)
    return text

def spec_guard(d,specs):
    """Specs stay on the project: a replacement file has another id, so silence is neither "same spec" nor "no spec"."""
    declared=d.get('specs_declared') or []
    ensure(specs is not None or not declared,f"此前已为 {'、'.join(declared)} 声明过成品规格，这次没有写 --specs。请用 --specs 重申，写 {{}} 表示取消；不会悄悄沿用或丢弃")

def finish(root,d,q):
    r=d['runs'][q.run]
    ensure(r['status']=='open','本轮已经登记，修订请新开一轮')
    inp=root/'runs'/q.run/'input'
    ensure(digest(inp/'context.json')==r['context_hash'],'上下文被改动')
    c=read(inp/'context.json')
    for k,h in c['profiles'].items():
        ensure(digest(inp/(k+'.md'))==h,'专家定义快照改变')
    for item in c['materials']:
        check(inp,item)
    values=q.client+q.internal
    ensure(values and len({Path(v).resolve() for v in values})==len(values),'需提供文件且不得重复')
    for p in values:
        require_file(Path(p))
    if q.client:
        ensure(q.review and q.review.strip(),'客户件需记录专家实际回看的自检结论')
        ensure(q.use==d['contract']['use'],'本轮客户件用途与委托不一致')
    names=[Path(v).name for v in values]
    made=read(Path(q.made)) if getattr(q,'made',None) else {}
    ensure(isinstance(made,dict) and set(made)<=set(names),'--made 的键须是本轮登记的文件名')
    ensure(len(set(names))==len(names),'本轮登记的文件名须互不相同（来源、规格、核验结果都按文件名对应），请先改名')
    specs=read_specs(getattr(q,'specs',None),[Path(v).name for v in q.client])
    if q.client:spec_guard(d,specs)
    host=dict(tool=os.environ.get('STUDIO_HOST',''),model=os.environ.get('STUDIO_MODEL',''))
    records=[quality.provenance(made.get(n),r['take'],d['assets'],host) for n in names]
    ids=keep_all(root,d,[(p,q.run,'client' if p in q.client else 'internal',q.use,m,(specs or {}).get(n)) for p,n,m in zip(values,names,records)])
    if q.client:declare_specs(d,ids,names,specs)
    r.update(status='recorded',outputs=ids,ended=now(),note=q.note,review=q.review)
    return ' '.join(ids)

def export_files(e):
    """Every file one export record vouches for: the folder's files and manifest, and the zip when there is one. Records of earlier versions name just one file."""
    if 'files' not in e:return [e]
    return [*e['files'],{'path':e['path'],'sha256':e['sha256']},*([e['zip']] if e.get('zip') else [])]

def export(root,d,q):
    """The local delivery of chosen client works: each is verified again as it is right now, then copied to exports/eNNNN/ with a manifest; --zip also packs them.
    Nobody has to sign: what is checked is the files. A file that fails is named and nothing is delivered; a shortfall against the delivery scope is written into the manifest."""
    items=select(d,q.ids)
    ensure(items,'至少选择一件客户作品')
    work=read(Path(q.works)) if getattr(q,'works',None) else []
    problems=[]
    for x in items:
        try:
            ensure(x['audience']=='client','只有客户作品可以交付，草稿与资料不行')
            quality.inspect_file(check(root,x),x.get('spec'))
            if d['contract']['use']=='publish' and (why:=quality.provenance_gap(x)):raise ValueError('发布用途须有制作来源：'+why)
        except (ValueError,OSError) as e:problems.append(f"{x['id']} {x['name']}：{e}")
    ensure(not problems,'以下文件没有通过交付前核验，未交付任何文件：\n'+'\n'.join(problems))
    report=delivery.audit(d,q.ids,work)
    notes=[f"交付范围尚缺 {report['missing']}，这批文件不是完整交付" ] if report['missing'] else []
    names=[x['name'] for x in items]
    named=[(x,x['name'] if names.count(x['name'])==1 else f"{Path(x['name']).stem}_{x['id']}{Path(x['name']).suffix}") for x in items]
    final=[n.lower() for _,n in named]
    ensure(len(set(final))==len(final) and MANIFEST.lower() not in final,'交付文件名互相冲突（或与交付清单同名），请改名后重试：'+'、'.join(n for _,n in named))
    text=delivery.manifest(d,work,items,notes,[n for _,n in named])
    fingerprint=quality.sha([[x['id'] for x in items],text])      # the whole delivery: which works, their names, bytes, origin and checks, and any shortfall
    prior=next((k for k,v in d['exports'].items() if v.get('fingerprint')==fingerprint and all(file_state(root,f)=='ok' for f in export_files(v))),None)
    eid=prior or 'e%04d' % (len(d['exports'])+1)
    folder=root/'exports'/eid
    if not prior:
        ensure(not folder.exists() and not folder.with_suffix('.part').exists(),'请先隔离未登记的导出文件')
        part=folder.with_suffix('.part')
        part.mkdir(parents=True)
        try:
            files=[]
            for x,n in named:
                shutil.copyfile(root/x['path'],part/n)
                ensure(digest(part/n)==x['sha256'],'交付期间原件改变')
                files.append(dict(id=x['id'],name=n,path=(folder/n).relative_to(root).as_posix(),sha256=x['sha256']))
            (part/MANIFEST).write_bytes(text.encode('utf-8-sig'))
            os.replace(part,folder)
        finally:
            if part.exists():shutil.rmtree(part)
        manifest=folder/MANIFEST
        d['exports'][eid]=dict(fingerprint=fingerprint,ids=q.ids,works=work,files=files,plan_version=version(d),at=now(),
                               path=manifest.relative_to(root).as_posix(),sha256=digest(manifest),missing=report['missing'])
    e=d['exports'][eid]
    if getattr(q,'zip',False) and not e.get('zip'):
        target=root/'exports'/(eid+'.zip');part=target.with_suffix('.part')
        ensure(not target.exists() and not part.exists(),'请先隔离未登记的导出文件')
        try:
            with zipfile.ZipFile(part,'x') as z:
                for f in [*e['files'],{'name':MANIFEST,'path':e['path']}]:z.write(root/f['path'],f['name'])
            with zipfile.ZipFile(part) as z:
                ensure(z.testzip() is None,'压缩包校验失败')
                for f in [*e['files'],{'name':MANIFEST,'sha256':e['sha256']}]:
                    ensure(hashlib.sha256(z.read(f['name'])).hexdigest()==f['sha256'],f"压缩包里的 {f['name']} 与登记不符，未出包")
            os.replace(part,target)
        finally:
            part.unlink(missing_ok=True)
        e['zip']=dict(path=target.relative_to(root).as_posix(),sha256=digest(target))
    return '\n'.join([f"交付目录 {folder}",*[f"  {f['name']}" for f in e['files']],*([f"压缩包 {root/e['zip']['path']}"] if e.get('zip') else []),*notes])

def works(root,d):
    """Where everything is, the way a person looks for it. Reports what became of each file (ok, missing, modified); nothing is judged or repaired here."""
    def entry(x):
        return dict(id=x['id'],name=x['name'],path=str(root/x['path']),state=file_state(root,x),
                    **({'made':x['made']['method']} if x.get('made',{}).get('method') else {}),**({'check':x['check']} if x.get('check') else {}))
    delivered={i for e in d['exports'].values() for i in e.get('ids',[])}
    return {'原始素材':[entry(x) for x in d['assets'].values() if x['audience']=='source'],
            '创作过程':{k:dict(role=r['role'],job=r['job'],input=str(root/'runs'/k/'input'),output=str(root/'runs'/k/'output'),
                              drafts=[entry(d['assets'][a]) for a in r.get('outputs',[]) if d['assets'][a]['audience']=='internal'])
                       for k,r in d['runs'].items()},
            '候选作品':[{**entry(x),'delivered':x['id'] in delivered} for x in d['assets'].values() if x['audience']=='client'],
            '最终交付':{k:dict(folder=str(root/'exports'/k),files=[f['name'] for f in e.get('files',[])],
                              **({'zip':str(root/(e['zip']['path'] if e.get('zip') else e['path']))} if e.get('zip') or 'files' not in e else {}),**({'missing':e['missing']} if e.get('missing') else {}),
                              state=('ok' if all(file_state(root,f)=='ok' for f in export_files(e)) else 'changed')) for k,e in d['exports'].items()}}

def verify(root):
    d=read(root/'project.json')
    ensure(d['schema'] in (1,2),'未知项目版本')
    quality.verify_history(root,d)
    changed=[f"{x['id']} {x['name']}（{file_state(root,x)}）" for x in d['assets'].values() if file_state(root,x)!='ok']
    changed+=[f"{k}/{f['path'].rsplit('/',1)[-1]}（{file_state(root,f)}）" for k,e in d['exports'].items() for f in export_files(e) if file_state(root,f)!='ok']
    return '已核对项目记录与文件'+('；你改动或删除过的文件：'+'、'.join(changed) if changed else '，文件均与登记一致')

def run(q):
    readonly=q.cmd in ('show','verify','audit','health','works')
    root=paths.authorize(q.project,write=not readonly)
    if readonly:
        return execute(q)
    with local_store.writer(root):
        if q.cmd=='init':
            ensure(not root.exists(),'请使用新的项目路径')
            staging=root.parent/('.init-'+uuid.uuid4().hex)
            try:
                result=execute(q,staging)
                staging.rename(root)
                return result.replace(str(staging),str(root))
            finally:
                if staging.exists():shutil.rmtree(staging)
        return execute(q)

def execute(q,root=None):
    root=root or Path(q.project).resolve()
    state=root/'project.json'
    cmd=q.cmd
    if cmd=='init':
        ensure(all(s.strip() for s in (q.title,q.deliver,q.accept)), '需明确交付物和验收')
        ensure(not root.exists(),'请使用新的项目路径')
        for f in [q.brief,*q.assets]:
            require_file(Path(f))
        brief=Path(q.brief).read_text(encoding='utf-8-sig')
        ensure(brief.strip(),'空委托')
        root.mkdir(parents=True)
        d=dict(schema=1,title=q.title,brief=brief,created=now(),
               contract=dict(use=q.use,deliver=q.deliver,accept=q.accept),
               assets={},runs={},decisions={},exports={})
        result=' '.join(save_asset(root,d,x,'user','source','reference') for x in q.assets)
    else:
        d=read(state)
        ensure(d['schema'] in (1,2),'未知项目版本')
        if getattr(q,'expect',None) is not None:
            local_store.compare(d,q.expect)
        if cmd=='health':
            return json.dumps(local_store.inspect(root,d),ensure_ascii=False)
        if cmd=='recover':
            result=local_store.repair(root,d)
        if cmd=='plan':
            plan=delivery.make(d,q.preset,read(Path(q.qty)) if q.qty else None,q.spec,q.basis)
            plan['at']=now()
            delivery.install(d,plan)
            result=delivery.brief(plan)
        if cmd=='audit':
            return json.dumps(delivery.audit(d,q.ids,read(Path(q.works))),ensure_ascii=False)
        if cmd=='show':
            return json.dumps(d,ensure_ascii=False,indent=2)
        if cmd=='add':
            result=add(root,d,q.assets,q.client,q.note,read_specs(q.specs,[Path(x).name for x in q.assets]))
        if cmd=='decide':
            if q.kind=='confirmed':
                ensure(q.by=='user','用户确认只由操作者据用户原话登记')
            else:
                ensure(q.by in ROLES,'专业选择或建议需注明作者')
            ensure(all(s.strip() for s in (q.scope,q.value,q.basis)), '需填写范围、内容及依据')
            select(d,q.on)
            key='d%04d' % (len(d['decisions'])+1)
            if q.replace:
                old=active(d)[q.replace]
                ensure(old['by']==q.by or q.by=='user','不能越权替换他人决定')
                old['replaced_by']=key
            d['decisions'][key]=dict(kind=q.kind,scope=q.scope,value=q.value,by=q.by,
                    basis=q.basis,on=q.on,at=now(),replaces=q.replace)
            result=key
        if cmd=='start':
            result=start(root,d,q)
        if cmd=='finish':
            result=finish(root,d,q)
        if cmd=='export':
            result=export(root,d,q)
        if cmd=='verify':
            return verify(root)
        if cmd=='works':
            return json.dumps(works(root,d),ensure_ascii=False,indent=2)
    d['schema']=2
    d['revision']=d.get('revision',0)+1
    write(state,d)
    return result or str(state)

def parser():
    p=argparse.ArgumentParser()
    p.add_argument('project')
    p.add_argument('--expect',type=int)
    sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('init')
    for f in ['title','brief','deliver','accept']:
        a.add_argument('--'+f,required=True)
    a.add_argument('--use',choices=USES,required=True)
    a.add_argument('--assets',nargs='*',default=[])
    a=sub.add_parser('add')
    a.add_argument('assets',nargs='+')
    a.add_argument('--client',action='store_true')
    a.add_argument('--note',default='')
    a.add_argument('--specs')
    a=sub.add_parser('decide')
    a.add_argument('kind',choices=['confirmed','adopted','recommendation'])
    a.add_argument('--by',choices=['user',*ROLES],required=True)
    for f in ['scope','value','basis']:
        a.add_argument('--'+f,required=True)
    a.add_argument('--replace')
    a.add_argument('--on',nargs='*',default=[])
    a=sub.add_parser('start')
    a.add_argument('role',choices=ROLES)
    a.add_argument('--job',required=True)
    a.add_argument('--take',nargs='*',default=[])
    a=sub.add_parser('finish')
    a.add_argument('run')
    a.add_argument('--use',choices=USES,required=True)
    a.add_argument('--client',nargs='+',default=[])
    a.add_argument('--internal',nargs='+',default=[])
    a.add_argument('--note',required=True)
    a.add_argument('--review')
    a.add_argument('--made')
    a.add_argument('--specs')
    a=sub.add_parser('plan')
    a.add_argument('preset',choices=delivery.CAT['presets'])
    a.add_argument('--qty')
    a.add_argument('--spec',default='')
    a.add_argument('--basis',required=True)
    a=sub.add_parser('audit')
    a.add_argument('ids',nargs='+')
    a.add_argument('--works',required=True)
    a=sub.add_parser('export')
    a.add_argument('--works')
    a.add_argument('--zip',action='store_true')
    a.add_argument('ids',nargs='+')
    sub.add_parser('recover')
    sub.add_parser('health')
    sub.add_parser('show')
    sub.add_parser('verify')
    sub.add_parser('works')
    return p

def cli():
    try:
        q=parser().parse_args()
        if q.cmd not in ('show','verify','health','audit','init','works'):
            ensure(q.expect is not None,'写入前请先 show 查看 revision，项目路径后添加 --expect 版本号，旧项目为 0')
        print(run(q))
    except (OSError,KeyError,ValueError) as e:
        raise SystemExit('未完成，请核对路径、编号或参数。'+str(e))

if __name__=='__main__':
    cli()
