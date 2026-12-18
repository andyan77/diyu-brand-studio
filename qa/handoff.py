"""Prepare or inspect four local Codex UAT projects. No model calls."""
from pathlib import Path
import sys, json, os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import workspace as w,studio as s
cases={'V1':['V1'],'V2':['V2'],'V5':['V5'],'chain':['V1','V2','V5']}
base=s.BASE/'sample'
registry=w.ROOT/'.uat.json'
if sys.argv[1:]==['prepare']:
    w.ROOT.mkdir(parents=True,exist_ok=True)
    caseids=s.read(registry) if registry.exists() else {}
    for case in cases:
        if case not in caseids:
            title='H01 验收 / '+case
            matches=[k for k,v in w.main(['list']).items() if v==title]
            s.ensure(len(matches)<=1,'样本名称冲突，请先核实')
            pid=matches[0] if matches else w.main(['new','--title',title,'--brief',str(base/'brief.md'),
                '--use','pitch','--deliver','自包含 HTML 单页','--accept','能看懂衣摆投影，明确仅供提案',
                '--assets',str(base/'figure.png'),str(base/'shadow.png')])['id']
            caseids[case]=pid
            s.write(registry,caseids)
        print(case,caseids[case])
elif sys.argv[1:]==['check']:
    if not registry.exists():raise SystemExit('请先 prepare')
    ok=True
    for case,roles in cases.items():
        try:
            pid=s.read(registry)[case]
            root=w.ROOT/pid
            d=s.read(root/'project.json')
            w.main([pid,'verify'])
            previous=[]
            for i,role in enumerate(roles,1):
                rid='r%04d'%i
                r=d['runs'][rid]
                s.ensure(r['role']==role and r['status']=='recorded','轮次、专家或状态不符')
                inp=root/'runs'/rid/'input'
                s.ensure(s.digest(inp/'context.json')==r['context_hash'],'上下文已改变')
                ctx=s.read(inp/'context.json')
                s.ensure(set(ctx['profiles'])=={'SHARED',role},'角色错误')
                for key,h in ctx['profiles'].items():
                    s.ensure(s.digest(inp/(key+'.md'))==h,'角色快照不符')
                materials=ctx['materials']
                for asset in materials:s.check(inp,asset)
                s.ensure([m['id'] for m in materials]==r['take'],'选件顺序不一致')
                if i==1:s.ensure(r['take']==['a0002','a0001'],'首轮要求先细节后全图')
                else:s.ensure(set(r['take'])&set(previous),'缺少上轮实物')
                previous=r['outputs']
            s.ensure(len(d['runs'])==len(roles),'存在额外轮次，请另作人工复核')
            s.ensure(d['exports'],'尚未导出')
            e=list(d['exports'].values())[-1]
            s.ensure(set(e['ids'])&set(previous),'缺少末轮作品')
            expected={'交付清单.txt'}
            for a in e['ids']:
                item=d['assets'][a]
                s.ensure(item['audience']=='client','混入非客户件')
                expected.add(item['name'])
            folder=root/Path(e['path']).parent
            s.ensure({p.name for p in folder.iterdir()}==expected,'交付目录成员不符')
            for f in e['files']:s.check(root,f)
            s.ensure(any(n.lower().endswith('.html') for n in expected),'未交 HTML')
            print(case,pid,'文件链通过。需另核宿主与实际观看证据')
        except (ValueError,KeyError,OSError) as exc:
            print(case,'待完成',exc)
            ok=False
    sys.exit(0 if ok else 1)
else:raise SystemExit('python qa/handoff.py prepare 或 check')
