"""Verify the release without requiring Git or any third-party modules."""
from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parents[1]
def check_files(base,files):
    """Every listed file must exist under base with the recorded SHA-256. Shared with tools/runtime.py."""
    for rel,expected in files.items():
        path=Path(base)/rel
        if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise SystemExit('文件缺失或已变更 '+rel)
if __name__=='__main__':
    manifest=json.loads((root/'reports/manifest.json').read_text(encoding='utf8'))
    check_files(root,manifest['files'])
    print('PASS',manifest['tag'],manifest['commit'],len(manifest['files']),'files')
