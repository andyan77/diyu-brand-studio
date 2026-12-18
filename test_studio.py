from qa import fixtures as fx
import json, tempfile, unittest
from pathlib import Path
import studio

class Flow(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=fx.sandbox(temp.name)
        self.p=self.dir/'project'
        self.brief=self.dir/'委托.md'
        self.brief.write_text('只固定文字母题',encoding='utf8')
        self.art=self.dir/'原件.txt'
        self.art.write_text('demo',encoding='utf8')
        self.secret=self.dir/'内部.md'
        self.secret.write_text('内部讲稿',encoding='utf8')
        self.init('pitch')

    def init(self,use):
        self.go('init','--title','J03','--brief',self.brief,'--deliver','可阅读提案',
                '--accept','能独立判断','--use',use,'--assets',self.art)
    def go(self,*args):
        return studio.run(studio.parser().parse_args([str(self.p),*map(str,args)]))
    def start(self,role,*ids):
        return Path(self.go('start',role,'--job','制作代表稿','--take',*ids))
    def finish(self,rid,use='pitch',*extra):
        self.go('finish',rid,'--use',use,'--client',self.art,'--internal',self.secret,
                '--note','光色可以重做','--review','专家回看样例',*extra)
    def choose(self,kind='confirmed',by='user',*extra):
        self.go('decide',kind,'--by',by,'--scope','项目母题','--basis','测试记录','--value','原文',*extra)
    def test_solo(self):
        for n,role in enumerate(studio.ROLES,1):
            d=self.start(role,'a0001')
            self.assertEqual({p.stem for p in d.glob('V*.md')},{role})
            self.assertTrue((d/'SHARED.md').exists())
            self.finish('r%04d'%n)
            self.go('export','a%04d'%(n*2))                  # nobody signs: the files are checked and delivered
        self.assertEqual(len(studio.read(self.p/'project.json')['exports']),3)      # three rounds handed in the same bytes as three different works: each delivery points at its own work
    def test_chain_and_return(self):
        self.choose()
        self.start('V1','a0001')
        self.finish('r0001')
        self.start('V2','a0001','a0002')
        self.finish('r0002')
        d=self.start('V5','a0004','a0002')
        c=studio.read(d/'context.json')
        self.assertEqual([x['author'] for x in c['materials']],['V2','V1'])
        self.assertEqual(c['materials'][0]['handoff'],'光色可以重做')
        self.assertFalse((d/'files/a0003').exists())
        self.finish('r0003')
        self.start('V2','a0006')
        self.go('verify')
    def test_client_boundary(self):
        self.start('V5')
        self.finish('r0001')
        for i in ('a0001','a0003'):
            with self.assertRaises(ValueError):self.go('export',i)         # source material and drafts are not deliverables
        self.choose('recommendation','V1')
        self.go('export','a0002')
        self.assertEqual(sorted(x.name for x in (self.p/'exports/e0001').iterdir()),['交付清单.txt','原件.txt'])
    def test_a_decision_made_in_conversation_does_not_invalidate_finished_work(self):
        self.choose()
        self.start('V1')
        self.finish('r0001')
        with self.assertRaises(ValueError):self.choose('adopted','V2','--replace','d0001')       # an expert cannot overwrite the user's decision
        self.choose('confirmed','user','--replace','d0001')                  # the user changes their mind in words
        self.go('export','a0002')                                            # the work stays deliverable: it is judged by its files, not by a state
        self.assertEqual(list(studio.read(self.start('V2')/'context.json')['decisions']),['d0002'])      # and the next expert starts from the current decision only
    def test_publish_guard(self):
        self.p=self.dir/'public'
        self.init('publish')
        self.start('V2')
        with self.assertRaises(ValueError):self.finish('r0001')
        with self.assertRaisesRegex(ValueError,'制作来源'):self.finish('r0001','publish')      # a publish file says how it was made
        made=self.dir/'made.json'
        made.write_text(json.dumps({'原件.txt':{'method':'original'}}),encoding='utf8')
        self.finish('r0001','publish','--made',made)
        self.go('export','a0002')
        d=studio.read(self.p/'project.json')
        del d['assets']['a0002']['made']                                     # a file with no record of how it was made
        studio.write(self.p/'project.json',d)
        with self.assertRaisesRegex(ValueError,'制作来源'):self.go('export','a0002','--zip')
    def test_changed_copy(self):
        d=self.start('V1','a0001')
        (d/'files/a0001/原件.txt').write_bytes(b'changed')
        with self.assertRaises(ValueError):self.finish('r0001')
        self.go('verify')
    def test_changed_archive(self):
        (self.p/'assets/a0001/原件.txt').write_bytes(b'changed')
        with self.assertRaises(ValueError):self.start('V1','a0001')
    def test_no_fake_confirmation(self):
        with self.assertRaises(ValueError):self.choose('confirmed','V1')
    def test_missing_work(self):
        self.start('V2')
        with self.assertRaises(ValueError):self.go('add',self.dir/'missing')
    def test_a_decision_changed_during_work_does_not_block_registering_it(self):
        self.start('V1')
        self.choose()
        self.finish('r0001')
        self.assertEqual(studio.read(self.p/'project.json')['runs']['r0001']['status'],'recorded')

if __name__=='__main__':unittest.main()
