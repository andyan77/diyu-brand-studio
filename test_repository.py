"""Acceptance tests for the unified repository and offline companion."""
import re, unittest, json
from pathlib import Path
import quality
from tools import build

class Repository(unittest.TestCase):
    def test_shared_tables(self):
        self.assertEqual(build.synced(),build.MANUAL.read_text(encoding='utf8'))
    def test_drift_is_detectable(self):
        key=build.rules[0][2]
        source=build.synced()
        self.assertIn(key,source)
        self.assertEqual(build.synced(source.replace(key,'人为误改',1)),source)
    def test_distribution(self):
        docs=build.outputs()
        self.assertEqual(len(docs),5)
        import csv,io
        data=list(csv.reader(io.StringIO(docs['验收条款.csv'].decode('utf-8-sig'))))
        self.assertEqual(data[1:],build.rules)
        html=docs['离线验收表.html'].decode()
        self.assertEqual(json.loads(html.split('id="data">')[1].split('</script>')[0]),build.rules)
        self.assertNotIn('@@',html)
    def test_book_sections(self):
        for name,n in zip(build.BOOKS,[43,11,7]):
            chapters=build.sections(build.outputs()[name+'.md'].decode())
            self.assertEqual(len(chapters),n)
    def test_version_and_roles(self):
        self.assertRegex(build.version,r'^\d+\.\d+\.\d+(-rc\.\d+)?$')
        self.assertEqual(set(quality.OPTIONAL),set(build.conditions))
        self.assertEqual([r[0].split()[0] for r in build.rules],list(quality.RULES))
    def test_integrity_cli_still_checks_the_unified_manifest(self):
        import hashlib,shutil,subprocess,sys,tempfile
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/'tools').mkdir()
            (root/'reports').mkdir()
            shutil.copyfile(build.ROOT/'tools/integrity.py',root/'tools/integrity.py')
            (root/'a.txt').write_text('a')
            (root/'reports/manifest.json').write_text(json.dumps(dict(tag='v0',commit='c',files={'a.txt':hashlib.sha256(b'a').hexdigest()})))
            run=lambda:subprocess.run([sys.executable,'tools/integrity.py'],cwd=root,capture_output=True,text=True)
            self.assertEqual((run().returncode,run().stdout.split()[0]),(0,'PASS'))
            (root/'a.txt').write_text('changed')
            r=run()
            self.assertNotEqual(r.returncode,0)
            self.assertIn('a.txt',r.stderr)
