"""Create a single offline Git project ZIP from a clean, tagged local checkout."""
from pathlib import Path
import hashlib, json, os, shutil, subprocess, sys, tempfile, zipfile
root=Path(__file__).resolve().parents[1]
def git(directory,*args):
    return subprocess.check_output(['git','-C',str(directory),*args],text=True,encoding='utf8').strip()
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def check(ok,msg):
    if not ok:raise SystemExit(msg)
def main():
    v=(root/'VERSION').read_text().strip()
    tag='v'+v
    commit=git(root,'rev-parse','HEAD')
    check(not git(root,'status','--porcelain'),'存在未提交的变更')
    check(git(root,'rev-parse',tag+'^{commit}')==commit,'标签和 HEAD 不符')
    check(sys.flags.optimize==0 and not os.getenv('PYTHONOPTIMIZE'),'请开启 Python 断言')
    output=root/'release'
    output.mkdir(exist_ok=True)
    target=output/('Harness_'+v+'_统一工程仓库.zip')
    check(not target.exists(),'同版本已打包，请先归档已有文件')
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)/'Harness'
        git(root,'clone','--quiet','--no-local','--single-branch','--template=',str(root),str(stage))
        git(stage,'remote','set-head','origin','-d')
        git(stage,'remote','remove','origin')
        git(stage,'fsck','--full')
        git(stage,'config','core.filemode','false')
        check(git(stage,'rev-parse','HEAD')==commit,'克隆版本不符')
        check(not git(stage,'status','--porcelain'),'初次克隆出现差异 '+git(stage,'status','--porcelain'))
        check(not git(stage,'remote'),'不得带入远程地址')
        env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONUTF8':'1'}
        env.pop('STUDIO_HOME',None)
        def run(*args,log=None):
            subprocess.run([sys.executable,*args],cwd=stage,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        run('tools/build.py','pdf')
        reports=stage/'reports'
        reports.mkdir()
        log=reports/'tests.txt'
        with log.open('w',encoding='utf8') as f:
            print(tag,commit,file=f,flush=True)
            try:run('qa/verify_release.py',log=f)
            except subprocess.CalledProcessError:
                f.flush()
                print(log.read_text(encoding='utf8')[-3000:])
                raise
        check(not git(stage,'status','--porcelain'),'测试修改了跟踪文件')
        git(stage,'fsck','--full')
        git(stage,'reflog','expire','--expire=now','--all')
        git(stage,'gc','--prune=now','--quiet')
        shutil.rmtree(stage/'.git/logs',ignore_errors=True)
        for name in ['FETCH_HEAD','ORIG_HEAD','COMMIT_EDITMSG']:
            (stage/'.git'/name).unlink(missing_ok=True)
        tracked=set(git(stage,'ls-files','-z').rstrip('\0').split('\0'))
        payload=[p for p in stage.rglob('*') if p.is_file() and (p.relative_to(stage).as_posix() in tracked or p.relative_to(stage).parts[0]=='阅读版' or p==log)]
        manifest=reports/'manifest.json'
        manifest.write_text(json.dumps(dict(tag=tag,commit=commit,files={p.relative_to(stage).as_posix():digest(p) for p in sorted(payload)}),ensure_ascii=False,indent=2),encoding='utf8')
        tmpzip=Path(tmp)/'pack.zip'
        with zipfile.ZipFile(tmpzip,'x',zipfile.ZIP_DEFLATED) as archive:
            for p in [*payload,manifest,*sorted((stage/'.git').rglob('*'))]:
                if p.is_file():archive.write(p,p.relative_to(stage.parent).as_posix())
            archive.writestr('Harness/.git/refs/heads/',b'')
            archive.writestr('Harness/.git/refs/tags/',b'')
        with zipfile.ZipFile(tmpzip) as z:
            check(z.testzip() is None,'ZIP 损坏')
            z.extractall(Path(tmp)/'extracted')
        copy=Path(tmp)/'extracted/Harness'
        git(copy,'fsck','--full')
        check(not git(copy,'status','--porcelain') and git(copy,'rev-parse',tag+'^{commit}')==commit,'解压后的 Git 状态不符')
        subprocess.run([sys.executable,'tools/integrity.py'],cwd=copy,check=True,env=env)
        shutil.copyfile(tmpzip,target)
        print(target,digest(target))
if __name__=='__main__':main()
