"""Local Codex app-server discovery check. Does not start a model turn.

python qa/codex_probe.py                  development root: the commercial skill must NOT be discovered
python qa/codex_probe.py --runtime ROOT   a bound, installed and activated runtime ROOT (the install root): the plan `launch` would
                                          run is taken as it is, with the Codex executable and the environment (Codex home, HOME) it
                                          names: the skill must be discovered in the root it opens, the host sandbox, with that plan's
                                          working root and writable directories, must run `workspace.py list` as the FIRST command and
                                          succeed at once (a first-command failure is a failure, not something a retry repairs), and the
                                          model-visible context under that plan's Codex home must hold no instructions or skills from
                                          anywhere but the snapshot and Codex's own bundled skills (no model call). What it proves: the
                                          host sandbox accepts this root and these writable directories through the app-server's
                                          command/exec; the interactive entry itself, the desktop app and a logged-in model turn are
                                          checked by other means (see the audit evidence)

The runtime check follows the production entry: if launch handed Codex a symlinked root, the sandbox would refuse it here as it does
in a session. A ROOT that cannot be launched is a failure. A host that cannot run the sandbox at all exits non-zero with UNVERIFIED,
never as a pass. Exit 0 means every check passed.
"""
import json, os, re, subprocess, sys, tempfile, threading, shutil
from pathlib import Path
base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base))
args=sys.argv[1:]
if args and args[0]=='--runtime' and len(args)==2:
    from tools import runtime
    argv,plan_env=runtime.launch_plan(args[1])        # ValueError: this deployment cannot be launched
    root=Path(argv[argv.index('-C')+1])
    writable=[str(root),argv[argv.index('--add-dir')+1]]
    expect=True
    exe=argv[0]                                  # the Codex the deployment was bound with, not whatever PATH offers
elif not args:
    root,expect=base,False
    exe=shutil.which('codex')
else:raise SystemExit('python qa/codex_probe.py [--runtime 安装根]')
def context(env,root,exe):
    """What the model would be shown, asked of Codex itself under the session's own environment: skill roots and AGENTS.md sources must be
    the snapshot and the studio's Codex home only. This is the effect of the isolation, not the configuration that asks for it."""
    from tools import launcher
    launcher.prepare(env['CODEX_HOME'])
    r=subprocess.run([exe,'debug','prompt-input','probe'],cwd=root,env=env,capture_output=True,text=True,timeout=90)
    assert r.returncode==0,'codex debug prompt-input 失败：'+r.stderr.strip()[-200:]
    text='\n'.join(part.get('text','') for item in json.loads(r.stdout) if isinstance(item.get('content'),list) for part in item['content'])
    roots=re.findall(r'- `r\d+` = `([^`]+)`',text)
    allowed={str(Path(env['CODEX_HOME'])/'skills'/'.system'),str(root/'.agents/skills')}
    assert roots and not set(roots)-allowed,'会话上下文里有来自快照与专用目录之外的技能：'+', '.join(sorted(set(roots)-allowed))
    sources=re.findall(r'# AGENTS\.md instructions for (\S+)',text)
    assert sources==[str(root)],'会话上下文里的 AGENTS.md 来源不只是快照：'+str(sources)
    print('PASS 会话上下文只含快照的运行指令与技能和 Codex 自带技能（技能根 %d 个，AGENTS.md 来源 %d 个）'%(len(roots),len(sources)))

home=Path.home()
# Codex will not build its sandbox helper when CODEX_HOME is under the system temp directory, so keep this scratch home under $HOME.
with tempfile.TemporaryDirectory(dir=home if os.access(home,os.W_OK) else None) as t:
    if not exe:raise SystemExit('Codex CLI 未安装或不在 PATH')
    # a runtime check runs under the session's own environment (studio Codex home, HOME), prepared the way `launch` prepares it, before the host starts
    if expect:
        from tools import launcher
        launcher.prepare(plan_env['CODEX_HOME'])
    p=subprocess.Popen([exe,'app-server'],cwd=root,env=plan_env if expect else {**os.environ,'CODEX_HOME':t},
                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf8')
    timer=threading.Timer(25,p.kill)
    timer.start()
    def request(method,params,n=None):
        msg=dict(method=method,params=params)
        if n:msg['id']=n
        p.stdin.write(json.dumps(msg)+'\n');p.stdin.flush()
        if not n:return
        for line in p.stdout:
            x=json.loads(line)
            if x.get('id')==n:
                if 'error' in x:raise RuntimeError(x['error']['message'])
                return x['result']
        raise RuntimeError('Codex app-server 未返回结果')
    try:
        request('initialize',{'clientInfo':{'name':'studio_check','version':(root/'VERSION').read_text().strip()}},1)
        request('initialized',{})
        result=request('skills/list',{'cwds':[str(root)],'forceReload':True},2)
        target=root/'.agents/skills/visual-studio/SKILL.md'
        found=[s for entry in result['data'] for s in entry['skills'] if s['name']=='visual-studio' and s.get('enabled',True)]
        if expect:
            matched=[s for s in found if Path(s['path']).resolve()==target.resolve()]
            assert matched,'未发现本工作区技能，请检查安装目录及宿主工作区设置'
            print('PASS Codex app-server skills/list 运行根发现',matched[0]['name'])
            # Discovery is not execution: a host sandbox that cannot start in this root finds the skill and then runs nothing.
            # The first command of a session, as the skill gives it: the bound interpreter if the plan names one, else the one running this probe.
            command=[plan_env.get('STUDIO_PYTHON') or sys.executable,'workspace.py','list']
            def execute(n):
                return request('command/exec',{'command':command,'cwd':str(root),
                                               'sandboxPolicy':{'type':'workspaceWrite','writableRoots':writable}},n)
            context(plan_env,root,exe)
            run=execute(3)
            if run['exitCode']==101 and 'synthetic bubblewrap mount target' in run['stderr']:
                # Codex 0.177.4 on a sealed root (audit D-09): the placeholders .git/.codex/.aws must be in the snapshot before it is sealed. A first command that fails is the defect itself.
                raise AssertionError('首条命令遇到宿主沙箱的占位目录 panic（D-09）：快照安装时应已预建 .git、.codex、.aws。输出：'+run['stderr'].strip()[-200:])
            if run['exitCode']==0 and run['stdout'].lstrip().startswith(('{','[')):       # workspace.py list prints JSON
                print('PASS Codex 沙箱（workspace-write）按启动计划的工作根与可写目录执行 workspace.py list')
            elif 'symlink' in run['stderr']:
                raise AssertionError('Codex 沙箱拒绝该工作根（路径穿过符号链接）：'+run['stderr'].strip()[-300:])
            elif 'bubblewrap' in run['stderr'] or 'sandbox' in run['stderr'].lower() or 'namespace' in run['stderr'].lower():
                # no user namespaces, no bubblewrap: a limit of this machine, not a verdict on the root, and not a pass either
                raise SystemExit('UNVERIFIED 宿主沙箱在当前环境没有执行成功：'+run['stderr'].strip()[-200:])
            else:
                raise AssertionError(f'workspace.py list 在沙箱里失败（退出码 {run["exitCode"]}）：'+(run['stderr'] or run['stdout']).strip()[-300:])
        else:
            assert not found,'开发根不应发现商业技能：'+', '.join(s['path'] for s in found)
            print('PASS Codex app-server skills/list 开发根未发现商业技能（反向检查）')
    finally:
        timer.cancel();p.terminate();p.wait(timeout=6)
