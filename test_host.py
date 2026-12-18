from qa import fixtures as fx
import tempfile, unittest, zipfile, json, os, subprocess, sys
from pathlib import Path
from unittest.mock import patch
import studio as s

class Host(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p=fx.sandbox(Path(t.name)/'Projects')/'abcdef123456'
        self.src=s.BASE/'sample/brief.md'
        self.runop('init','--title','H01','--brief',self.src,'--deliver','单页','--accept','可读','--use','pitch')
    def runop(self,*args):
        return s.run(s.parser().parse_args([str(self.p),*map(str,args)]))
    def state(self):
        return s.read(self.p/'project.json')
    def test_evaluation_goes_through_the_same_gate_as_every_other_entry(self):
        import benchmark
        self.assertIn('cases',benchmark.run(self.p,'options',{}))
        with self.assertRaisesRegex(ValueError,'沙箱标记'):
            benchmark.run(self.p.parents[1]/'unmarked'/'abcdef123456','options',{})
    def test_t02_race(self):
        cmds=[[sys.executable,str(s.BASE/'studio.py'),str(self.p),'--expect','1','plan',k,'--basis','测试'] for k in ['standard','pitch']]
        jobs=[subprocess.Popen(c,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) for c in cmds]
        messages=[p.communicate()[0].decode() for p in jobs]
        self.assertEqual(sum(not p.returncode for p in jobs),1,messages)
        self.assertEqual(len(self.state()['plans']),1)
        with self.assertRaisesRegex(ValueError,'冲突'):
            self.runop('--expect','1','plan','essential','--basis','过期')
    def test_interrupted_copy(self):
        def broken(a,b):
            Path(b).write_bytes(b'x')
            raise OSError('full')
        with patch('shutil.copyfile',broken), self.assertRaises(OSError):
            self.runop('add',self.src)
        self.assertEqual(len(json.loads(self.runop('health'))['orphans']),1)
        self.runop('recover')
        self.runop('add',self.src)
        self.assertEqual(self.state()['assets']['a0001']['sha256'],s.digest(self.src))
        self.assertTrue(list((self.p/'recovery').rglob('brief.md')))
    def ready(self):
        self.runop('plan','custom','--basis','自由')
        self.runop('start','V2','--job','提案')
        self.runop('finish','r0001','--use','pitch','--client',self.src,'--internal',s.BASE/'demo.py','--review','测试','--note','内部记录')
    def test_t03_manifest(self):
        self.ready()
        out=self.runop('export','a0001')
        folder=self.p/'exports/e0001'
        m=(folder/'交付清单.txt').read_text(encoding='utf-8-sig')
        self.assertIn('brief.md',m)
        self.assertIn('专家自检（V2）测试',m)             # the expert's own look, named as such
        self.assertNotIn('内部记录',m)
        self.assertNotIn('demo.py',m)
        self.assertEqual(sorted(p.name for p in folder.iterdir()),['brief.md','交付清单.txt'])
        self.assertIn(str(folder),out)
    def test_t04_failure(self):
        self.ready()
        with patch('shutil.copyfile',side_effect=OSError('stop')), self.assertRaises(OSError):
            self.runop('export','a0001')
        self.assertEqual(list((self.p/'exports').glob('*')),[])             # no half package, no leftover
        self.assertFalse(self.state()['exports'])
        self.runop('export','a0001')
        with patch.object(zipfile.ZipFile,'write',side_effect=OSError('stop')), self.assertRaises(OSError):
            self.runop('export','a0001','--zip')
        self.assertFalse(list((self.p/'exports').glob('*.zip')) or list((self.p/'exports').glob('*.part')))
        self.assertNotIn('zip',self.state()['exports']['e0001'])
        self.assertIn('压缩包',self.runop('export','a0001','--zip'))
    def test_legacy_revision(self):
        d=self.state()
        d.pop('revision')
        s.write(self.p/'project.json',d)
        self.runop('--expect','0','add',self.src)
        self.assertEqual(self.state()['revision'],1)
    def test_a_shortfall_against_the_scope_is_written_into_the_delivery_not_hidden(self):
        self.runop('plan','pitch','--basis','配额')
        self.runop('start','V1','--job','客户件')
        self.runop('finish','r0001','--use','pitch','--client',self.src,s.BASE/'sample/shadow.png','--review','核对','--note','内部说明')
        out=self.runop('export','a0001')
        self.assertIn('不是完整交付',out)
        self.assertIn('不是完整交付',(self.p/'exports/e0001/交付清单.txt').read_text(encoding='utf-8-sig'))
        works=self.p/'works.json'
        rows=[dict(module=k,asset='a0001',label=k+str(i)) for k,v in self.state()['contract']['plan']['qty'].items() for i in range(v)]
        s.write(works,rows)
        self.runop('export','a0001','a0002','--works',works)
        text=(self.p/'exports/e0002/交付清单.txt').read_text(encoding='utf-8-sig')
        self.assertIn('shadow.png　附件',text)
        self.assertNotIn('内部说明',text)
        self.assertNotIn('不是完整交付',text)
    def test_no_ambiguous_project(self):
        import workspace as w
        with patch.object(w,'ROOT',self.p.parent):
            self.assertEqual(w.main(['only','status'])['id'],self.p.name)
            s.write(self.p/'project.json',self.state())
            other=self.p.parent/'100000000000'
            other.mkdir()
            s.write(other/'project.json',self.state())
            with self.assertRaisesRegex(ValueError,'不唯一'):w.main(['only','status'])
