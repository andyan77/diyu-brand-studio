"""Run in the extracted root; the offline sheet, HTML replay and Codex checks require local test tools (Chromium, Codex)."""
import sys,subprocess,platform,hashlib,json,os
from pathlib import Path
base=Path(__file__).resolve().parents[1]
os.chdir(base)
print('Harness',(base/'VERSION').read_text().strip(),platform.system(),sys.version,flush=True)
for f in sorted(Path('experts').glob('*.md'))+[Path('rules.json')]:
    print(f,hashlib.sha256(f.read_bytes()).hexdigest(),flush=True)
assert len(json.load(open('rules.json',encoding='utf8')))==45
for cmd in [['tools/build.py','check'],['qa/offline.py'],['codex','--version'],['-m','unittest','-v'],['check_demo.py'],['qa/codex_probe.py'],['qa/isolation.py'],['qa/replay.py','--render']]:
    print('RUN',' '.join(cmd),flush=True)
    subprocess.run(cmd if cmd[0]=='codex' else [sys.executable,*cmd],check=True)
print('Software checks complete. Desktop and real-commission checks are run by the owner or the real-session scripts.')
