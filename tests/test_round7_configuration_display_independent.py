"""Independent proof-bound rendering tests; supplier facts remain separate from official hierarchy."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
from project_sections import quote_data

class IndependentConfigurationDisplay(unittest.TestCase):
    def fixture(self):
        official={'file':'official.pdf','source_sha256':'a'*64,'page':1}
        param={'n':1,'index':1,'text':'主机1台。','star':False,'sources':[official],'needs_review':False,
               'child_explicit_number':True,'child_number_raw':'1.','child_explicit_star':False,
               'group_path':[{'group_kind':'configuration','raw_text':'配置清单：','number_raw':None,
                              'first_child':True,'star':False,'sources':[official],'needs_review':False}]}
        page={'file':'参数确认函.pdf','source_file':'device/confirm.pdf','source_path':'/source/confirm.pdf',
              'source_sha256':'b'*64,'kind':'confirm','page':2,'source':'recognition_import',
              'verification_status':'auto_passed','needs_review':False,'text':'二、仪器配置：\n1.主机1台。'}
        j=judge.judge_one({'id':'independent-display','device_seq':91,'device':'测试设备','param_n':1,'star':False,'text':param['text']},[page],[])
        self.assertEqual(j['verdict'],'无偏离')
        return param,j

    def render(self,param,j):
        rows,_,mapping=quote_data([{'seq':91,'name':'测试设备','params':[param]}],{(91,1):j},{},{},{'quote_placeholder':'____'},return_mapping=True)
        return rows[0],mapping[0]

    def test_same_official_prefix_is_separate_from_unchanged_supplier_body(self):
        param,j=self.fixture();row,m=self.render(param,j)
        self.assertTrue(m['display_prefix'])
        self.assertEqual(m['offered_prefix'],m['display_prefix'])
        self.assertEqual(m['source_offered_text'],j['offered_text'])
        self.assertEqual(m['offered_text'],m['offered_prefix']+j['offered_text'])
        self.assertEqual(row[5],m['offered_text'])
        self.assertEqual(row[6],j['verdict'])
        self.assertEqual(row[5].count(m['offered_prefix']),1)

    def test_pending_or_missing_original_proof_never_receives_a_confirmation_prefix(self):
        for mutation in ['pending','no_receipt','bare_true','no_group','technical_group','no_official_sources','official_unverified','group_other_source','group_sha_mismatch','quantity_changed','duplicate_prefix']:
            with self.subTest(mutation=mutation):
                p,j=self.fixture()
                if mutation=='pending':j.update(verdict='无证据待确认',offered_text='【待确认】')
                elif mutation=='no_receipt':
                    for e in j['evidence']:e.pop('verified_configuration_item',None)
                elif mutation=='bare_true':
                    for e in j['evidence']:e['verified_configuration_item']=True
                elif mutation=='no_group':p['group_path']=[]
                elif mutation=='technical_group':p['group_path'][0]['group_kind']='technical'
                elif mutation=='no_official_sources':p['sources']=[]
                elif mutation=='official_unverified':p['needs_review']=True
                elif mutation=='group_other_source':p['group_path'][0]['sources']=[{'file':'different.pdf','page':1,'source_sha256':'a'*64}]
                elif mutation=='group_sha_mismatch':p['group_path'][0]['sources']=[{'file':'official.pdf','page':1,'source_sha256':'c'*64}]
                elif mutation=='quantity_changed':j['offered_text']='主机2台。'
                elif mutation=='duplicate_prefix':j['offered_text']='配置1 主机1台。'
                row,m=self.render(p,j)
                self.assertEqual(row[5],j['offered_text'])
                self.assertFalse(m.get('offered_prefix'))

    def test_judgement_cannot_inject_arbitrary_prefix_and_proof_cannot_be_detached(self):
        p,j=self.fixture();j.update(offered_prefix='伪造配置999 ',display_prefix='伪造配置999 ')
        row,m=self.render(p,j)
        self.assertEqual(m['offered_prefix'],m['display_prefix'])
        self.assertNotIn('伪造',row[5])
        for field in ['source_sha256','page','source_path']:
            with self.subTest(field=field):
                p,j=self.fixture();proof=next(e for e in j['evidence'] if e.get('verified_configuration_item'))['verified_configuration_item']
                proof[field]=('c'*64 if field=='source_sha256' else 99 if field=='page' else '/other/source.pdf')
                row,m=self.render(p,j)
                self.assertEqual(row[5],j['offered_text'])
                self.assertFalse(m.get('offered_prefix'))

if __name__=='__main__':unittest.main()
