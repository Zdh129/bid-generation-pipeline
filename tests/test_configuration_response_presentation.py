"""Official configuration captions decorate only already proved frozen quantity bodies."""
import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from judge_deviations import judge_one
from project_sections import quote_data


class ConfigurationResponsePresentationTests(unittest.TestCase):
    def fixtures(self):
        official={'file':'official.pdf','page':3,'source_sha256':'a'*64}
        param={'n':'1','index':1,'text':'主机1台。','star':False,'needs_review':False,'sources':[official],
               'child_explicit_number':True,'child_number_raw':'1、','group_path':[
                   {'group_id':'group-config','group_kind':'configuration','raw_text':'仪器配置',
                    'label_raw':'仪器配置','number':None,'first_child':True,'needs_review':False,'sources':[official]}]}
        judgement=judge_one({'id':'P81-1','device_seq':81,'device':'测试','param_n':'1','star':False,'text':param['text']},
            [{'file':'确认函.pdf','page':2,'source':'recognition_import','kind':'confirm','source_sha256':'b'*64,
              'source_path':'/original/confirm.pdf','source_file':'confirm.pdf','text':'仪器配置：\n1.主机一台。',
              'verification_status':'auto_passed','needs_review':False}],[])
        return param,judgement

    def render(self,param,judgement):
        rows,_,mapping=quote_data([{'seq':81,'name':'测试','params':[param]}],{(81,1):judgement},{},{},
            {'quote_placeholder':'____'},return_mapping=True)
        return rows[0],mapping[0]

    def test_configuration_official_prefix_is_reused_with_body_and_verdict_unchanged(self):
        param,judgement=self.fixtures();before=copy.deepcopy(judgement)
        row,mapping=self.render(param,judgement)
        self.assertEqual(mapping['offered_prefix'],mapping['display_prefix'])
        self.assertTrue(mapping['offered_prefix'])
        self.assertEqual(mapping['source_offered_text'],before['offered_text'])
        self.assertEqual(row[5],mapping['offered_prefix']+before['offered_text'])
        self.assertEqual(row[6],before['verdict'])
        self.assertEqual(judgement,before)
        self.assertTrue(mapping['offered_prefix_binding']['official_sources'])

    def test_no_extra_caption_for_pending_missing_proof_or_unbound_groups(self):
        param,judgement=self.fixtures()
        mutations=[('pending',lambda p,j:j.update(verdict='无证据待确认')),
            ('no-receipt',lambda p,j:[e.pop('verified_configuration_item',None) for e in j['evidence']]),
            ('no-group',lambda p,j:p.update(group_path=[])),
            ('unreviewed-group',lambda p,j:p['group_path'][0].update(needs_review=True)),
            ('different-official-sha',lambda p,j:p['group_path'][0]['sources'][0].update(source_sha256='c'*64)),
            ('wrong-body',lambda p,j:j.update(offered_text='主机2台。')),
            ('wrong-source-span',lambda p,j:j['evidence'][0]['verified_configuration_item'].update(item_span=[0,1]))]
        for label,mutate in mutations:
            with self.subTest(label=label):
                p,j=copy.deepcopy(param),copy.deepcopy(judgement)
                # Separate the official source dictionaries before tampering with only the group.
                p['group_path']=copy.deepcopy(p['group_path'])
                mutate(p,j);row,mapping=self.render(p,j)
                self.assertEqual(mapping['offered_prefix'],'')
                self.assertEqual(row[5],j['offered_text'])

    def test_judgement_cannot_supply_its_own_prefix(self):
        param,judgement=self.fixtures();judgement.update(offered_prefix='伪造标题',display_prefix='伪造标题')
        row,mapping=self.render(param,judgement)
        self.assertEqual(mapping['offered_prefix'],mapping['display_prefix'])
        self.assertNotIn('伪造',row[5])


if __name__=='__main__':unittest.main()
