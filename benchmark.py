"""Offline, paired, counterbalanced comparison of two expert rounds. A research tool: it never decides what is delivered."""
from pathlib import Path
import collections, secrets, shutil, uuid
import paths
import quality as q
import studio as s
from delivery import need
CASES=dict((k,[task,goal]) for k,task,goal in s.read(s.BASE/'evals/cases.json'))
def folder(root):return root.parent/'.evaluations'/root.name

def available(root,d):
    """What can be compared: the client works one expert round handed in, as that round's set. Every file must still be what was registered."""
    found={}
    for rid,r in d['runs'].items():
        ids=[a for a in r.get('outputs',[]) if d['assets'][a]['audience']=='client']
        if ids and all(s.file_state(root,d['assets'][a])=='ok' for a in ids):
            found[rid]=dict(ids=ids,hashes=[d['assets'][a]['sha256'] for a in ids])
    return found

def select_key(p,tag):
    need(isinstance(tag,str) and len(tag)==32 and all(c in '0123456789abcdef' for c in tag),'试验编号无效')
    return p/(tag+'.json')
def conclusion(order,votes):
    mapped=[order[(int(x['pick'])+n)%2] if x['pick'] in ('0','1') else x['pick'] for n,x in enumerate(votes)]
    return '待复评' if len(mapped)!=2 else (mapped[0] if mapped[0]==mapped[1] else '换位分歧')
def display(t):
    n=len(t['votes'])
    if n==2:return dict(id=t['id'],result=t['result'],case=t['case'],votes=t['votes'],variants=t['variants'],order=t['order'])
    return dict(id=t['id'],case=t['case'],round=n+1,files=[t['files'][i] for i in t['order'][::1 if not n else -1]])
def file_for(root,d,t,side,n):
    need(len(t['votes'])<2 and side in (0,1) and n>=0,'盲评已结束或位置无效')
    key=t['order'][(side+len(t['votes']))%2]
    asset=t['variants'][key]['ids'][n]
    obj=d['assets'][asset]
    need(obj['audience']=='client' and obj['sha256']==t['variants'][key]['hashes'][n],'文件已变化')
    return s.check(root,obj)
def view(root,d,t):
    """What an evaluator opens: the two sides' files as anonymous copies (左1.png, 右1.png ...) in this round's left/right order. A path into the project
    would show the work's id and name, which tell the rounds apart, so the copies carry neither. Each is checked against the registered bytes."""
    shown=display(t)
    if len(t['votes'])==2:return shown
    out=folder(root)/t['id']
    out.mkdir(parents=True,exist_ok=True)
    for old in out.iterdir():old.unlink()
    sides=[]
    for side,label in enumerate(('左','右')):
        row=[]
        for n,suffix in enumerate(shown['files'][side]):
            dst=out/f'{label}{n+1}{suffix}'
            shutil.copyfile(file_for(root,d,t,side,n),dst)
            need(s.digest(dst)==t['variants'][t['order'][(side+len(t['votes']))%2]]['hashes'][n],'文件已变化')
            row.append(str(dst))
        sides.append(row)
    return dict(shown,view=sides)
def report(root,d):
    rows=collections.defaultdict(collection_name)
    for path in folder(root).glob('*.json'):
        t=s.read(path)
        need(q.sha([t.get('criteria'),t['ruleset'],t['conditions'],CASES[t['case']],{k:t['variants'][k]['candidate'] for k in t['variants']}])==t['baseline'],'试验条件校验失败，请分开报告')
        line=rows[t['baseline']]
        line['case']=t['case'];line['ruleset']=t['ruleset'];line['counts'][t['result']]+=1
        line['runs'].append(display(t))
    return dict(rows)
def collection_name():return dict(counts=collections.Counter(),runs=[])
def run(root,op,x):
    root=paths.authorize(root,write=op in ('pair','vote'))   # same gate as every other entry: project folder, sandbox or binding, data format
    where=folder(root)
    with s.local_store.writer(root):
        d=s.read(root/'project.json')
        if op=='report':return report(root,d)
        valid=available(root,d)
        if op=='options':return dict(cases=CASES,candidates={k:r['ids'] for k,r in valid.items()})
        if op=='pair':
            need(x.get('consent') is True,'仅限本人授权评测的去标识副本')
            q.required(x,'case','environment','budget','variable','limitations')
            need(x['case'] in CASES,'案例不存在')
            need(x['A']!=x['B'],'请选不同候选')
            v={}
            for key in ('A','B'):
                need(x[key] in valid,'该轮没有可比较的客户作品，或文件已变化')
                r=valid[x[key]]
                hashes=r['hashes']
                profiles={x[key]:s.read(root/'runs'/x[key]/'input/context.json')['profiles']}
                v[key]=dict(candidate=x[key],ids=r['ids'],hashes=hashes,profiles=profiles,
                    cost=x.get('cost'+key) or '未知',minutes=x.get('minutes'+key) or '未知')
            need(v['A']['hashes']!=v['B']['hashes'],'两套文件内容完全相同')
            cond={k:x[k] for k in ['case','environment','budget','variable','limitations']}
            base=q.sha([None,q.sha(q.RULES),cond,CASES[x['case']],{k:v[k]['candidate'] for k in v}])
            tid=uuid.uuid4().hex
            t=dict(id=tid,case=x['case'],at=q.now(),criteria=None,baseline=base,ruleset=q.sha(q.RULES),
                conditions=cond,variants=v,votes=[],result='待复评',order=secrets.choice([['A','B'],['B','A']]),
                files={k:[Path(d['assets'][a]['name']).suffix.lower() for a in v[k]['ids']] for k in v})
            where.mkdir(parents=True,exist_ok=True)
            path=select_key(where,tid)
        else:
            path=select_key(where,x['id']);t=s.read(path)
            if op=='show':return view(root,d,t)
            if op=='vote':
                q.required(x,'reason','reviewer')
                need(len(t['votes'])<2 and x.get('round')==1+len(t['votes']),'轮次已变化')
                need(x['pick'] in ('0','1','平局','双退','待证'),'未知选择')
                for side in range(2):
                    for n in range(len(display(t)['files'][side])):file_for(root,d,t,side,n)
                t['votes'].append(dict(at=q.now(),pick=x['pick'],reviewer=x['reviewer'],reason=x['reason']))
                t['result']=conclusion(t['order'],t['votes'])
            else:raise ValueError('试验动作不支持')
        s.write(path,t)
        return view(root,d,t) if op=='pair' else display(t)
