"""Four deterministic file-flow fixtures, run on throw-away projects."""
import os,shutil,tempfile,subprocess,sys,base64,json
from contextlib import ExitStack
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio as s
def run(*args):
    return subprocess.check_output([sys.executable,*args],encoding='utf8')
with ExitStack() as stack, tempfile.TemporaryDirectory() as home:
    browser=None
    if '--render' in sys.argv:
        from playwright.sync_api import sync_playwright
        pw=stack.enter_context(sync_playwright())
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'),args=['--disable-gpu'])
        page=browser.new_page(viewport={'width':1024,'height':900})
        page.context.set_offline(True)
    os.environ['STUDIO_HOME']=home
    h=str(s.BASE/'qa/handoff.py')
    run(h,'prepare')
    for case,pid in s.read(Path(home)/'.uat.json').items():
        rev=1
        def commit(*args):
            global rev
            data=json.loads(run(str(s.BASE/'workspace.py'),pid,'--expect',str(rev),*args))
            rev=data['project']['revision']
            return data['result']
        roles=['V1','V2','V5'] if case=='chain' else [case]
        root=Path(home)/pid
        ids=['a0002','a0001']
        for n,role in enumerate(roles,1):
            inp=Path(commit('start',role,'--job','样本文件回放','--take',*ids))
            ctx=s.read(inp/'context.json')
            paths=[s.check(inp,a) for a in ctx['materials']]
            if n>1:assert paths[-1].read_bytes()==output.read_bytes()
            images=['<img width="340" alt="'+alt+'" src="data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode()+'">' for alt,path in zip(['衣摆投影','全景'],paths)]
            copy={'V1':'纸上画出的腿没有投影，衣摆却有。先验证观众能否从这一处发现衬衫离开了纸面。',
                  'V2':'试拍时只移动侧光。保住衣摆与红纸间的一线暗部，同时让纸上的黑色笔触保持平坦。',
                  'V5':'先看下摆的暗线，再退回全景。请试拍这两个景别，检查读者能否分清墨迹与投影。'}[role]
            output=inp.parent/'output'/('J03-'+role+'.html')
            output.write_text('<!doctype html><meta charset="utf-8"><title>J03</title><h1>把一张平面穿成立体</h1>'+''.join(images)+'<p>'+copy+'</p><small>固定演练样张 · 只作提案</small>',encoding='utf8')
            if browser:
                page.goto(output.as_uri())
                assert page.evaluate('document.images.length===2 && Array.from(document.images).every(x=>x.complete&&x.naturalWidth>0)')
                assert copy in page.locator('body').inner_text()
                assert page.evaluate('document.documentElement.scrollWidth<=1024')
                print(case,role,'offline HTML 2/2 images loaded')
            final=n==len(roles)
            out=commit('finish',inp.parent.name,'--use','pitch','--client' if final else '--internal',str(output),'--note','模拟交接','--review','固定文件字节检查，没有人看过版面')
            ids=['a0002','a0001',out]
        commit('export',out)
    print(run(h,'check'))
