"""Independent object/qualifier and physical-page lineage guards for R8."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
import technical_response as response

class IndependentRound8ScopeGuards(unittest.TestCase):
    def page(self,text,page=1,**overrides):
        return {'file':'测试参数确认函.pdf','source_file':'设备91/确认函.pdf','source_path':'/source/设备91/确认函.pdf','source_sha256':'a'*64,'page':page,'kind':'confirm','source':'recognition_import','verification_status':'auto_passed','needs_review':False,'text':text,**overrides}
    def decide(self,requirement,pages):
        return judge.judge_one({'id':'independent-r8','device_seq':91,'device':'独立设备','param_n':1,'star':False,'text':requirement},pages,[])
    def test_ph_does_not_borrow_an_mv_metric_or_an_incomplete_resolution_set(self):
        requirement='pH测量范围-2.000至20.000，pH分辨率0.001/0.01/0.1'
        for source in ['mV测量范围：-2.000至20.000\n分辨率：mV0.001/0.01/0.1mV','pH测量范围：-2.000至20.000\n分辨率：pH0.001pH','pH测量范围：-2.000至20.000\n分辨率：pH0.001/0.01pH','pH测量范围：-2.000至20.000\n分辨率：mV0.001/0.01/0.1mV']:
            with self.subTest(source=source):self.assertNotIn(self.decide(requirement,[self.page(source)])['verdict'],('无偏离','正偏离'))
        bad=self.decide('pH精度：±0.002pH',[self.page('精度：mV±0.002mV\n精度：pH±0.01pH')])
        self.assertNotIn(bad['verdict'],('无偏离','正偏离'))
    def test_relative_ph_label_is_never_inserted_into_the_source_response(self):
        result=self.decide('相对pH精度±0.002',[self.page('精度：pH±0.002pH')])
        self.assertEqual(result['offered_source_text'],'精度：pH±0.002pH')
        self.assertNotIn('相对',result['offered_text'])
        self.assertFalse(result['response_format']['applied'])
        self.assertEqual(result['verdict'],'无证据待确认')
        for requirement,source in [('绝对pH精度±0.002pH','相对pH精度±0.002pH'),
                                   ('相对pH精度±0.002pH','相对温度精度±0.002℃\npH精度±0.002pH')]:
            with self.subTest(requirement=requirement,source=source):
                self.assertEqual(self.decide(requirement,[self.page(source)])['verdict'],'无证据待确认')
    def test_method_capacity_and_result_capacity_cannot_trade_quantities(self):
        req='方法储存≥300个，结果存储≥3000个'
        result=self.decide(req,[self.page('方法储存：3000个，结果存储：300个')])
        self.assertEqual(result['verdict'],'负偏离')
        self.assertIn('结果存储：300个',result['offered_source_text'])
        missing=self.decide(req,[self.page('方法储存：3000个')])
        self.assertNotIn(missing['verdict'],('无偏离','正偏离'))
    def test_compressor_options_and_other_models_are_not_the_offered_machine(self):
        req='全封闭式活塞压缩机。'
        for source in ['可选全封闭式活塞压缩机。','其他型号：全封闭式活塞压缩机。','本机采用全封闭式涡旋式压缩机。选配全封闭式活塞压缩机。']:
            with self.subTest(source=source):self.assertNotIn(self.decide(req,[self.page(source)])['verdict'],('无偏离','正偏离'))
        actual=self.decide(req,[self.page('本机采用全封闭式涡旋式压缩机。')])
        self.assertEqual(actual['verdict'],'负偏离')
    def test_adjacent_configuration_receipt_does_not_relabel_the_body_page(self):
        before=self.page('12.主要配置清单：\n12.1 电源线1根。');after=self.page('12.2 主机1台。',2)
        result=self.decide('主机1台',response.link_adjacent_source_pages([before,after],91))
        self.assertEqual(result['verdict'],'无偏离')
        item=next(e for e in result['evidence']if e.get('verified_configuration_item'))
        proof=item['verified_configuration_item'];self.assertEqual((proof['header_page'],proof['item_page'],item['page']),(1,2,2))
        self.assertEqual(after['text'][slice(*proof['item_source_span'])],item['snippet'])
    def test_no_chain_across_source_identity_page_or_number_breaks(self):
        base=[self.page('12.主要配置清单：\n12.1 电源线1根。'),self.page('12.2 主机1台。',2)]
        cases=[{'source_sha256':'b'*64},{'source_file':'设备92/确认函.pdf'},{'source_path':'/source/设备92/确认函.pdf'},{'kind':'brochure'},{'device_seq':92},{'page':3},{'page':True},{'needs_review':True},{'verification_status':'unverified'},{'text':'13.2 主机1台。'},{'text':'12.3 主机1台。'}]
        for change in cases:
            with self.subTest(change=change):
                pages=deepcopy(base);pages[1].update(change)
                result=self.decide('主机1台',response.link_adjacent_source_pages(pages,91));self.assertNotIn(result['verdict'],('无偏离','正偏离'))
    def test_json_inherited_receipts_are_not_runtime_proofs(self):
        pages=[self.page('12.主要配置清单：\n12.1 电源线1根。'),self.page('12.2 主机1台。',2)]
        linked=response.link_adjacent_source_pages(pages,91)
        for page in linked:
            if '_inherited_configuration_receipt'in page:page['_inherited_configuration_receipt']=str(page['_inherited_configuration_receipt'])
        self.assertNotIn(self.decide('主机1台',linked)['verdict'],('无偏离','正偏离'))
    def test_two_page_statement_keeps_both_original_quotes_and_pages(self):
        before=self.page('12、仪表IP54；具备开机自检；采用大于4英寸段码LCD');after=self.page('显示屏，方便观测；\n配置：\n1.主机1台',2)
        req='仪表IP54；具备开机自检；采用大于4英寸段码LCD显示屏，方便观测；'
        result=self.decide(req,response.link_adjacent_source_pages([before,after],91))
        proofs=[e for e in result['evidence']if e.get('verified_page_chain')]
        self.assertEqual({e['page']for e in proofs},{1,2})
        for e in proofs:
            source=before if e['page']==1 else after
            self.assertEqual(source['text'][slice(*e['source_span'])],e['snippet'])
        changed=self.page('可选显示屏，方便观测；',2)
        self.assertNotIn(self.decide(req,response.link_adjacent_source_pages([before,changed],91))['verdict'],('无偏离','正偏离'))
    def test_cross_page_statement_does_not_escape_parent_qualifiers(self):
        req='仪表IP54；具备开机自检；采用大于4英寸段码LCD显示屏，方便观测；'
        for parent in ['选配功能：','以下均为可选：','以下配置不提供：','本节功能均需另购：','以下均不供货：','以下均不配：','以下功能没有：']:
            with self.subTest(parent=parent):
                before=self.page(parent+'\n12、仪表IP54；具备开机自检；采用大于4英寸段码LCD')
                after=self.page('显示屏，方便观测；',2)
                result=self.decide(req,response.link_adjacent_source_pages([before,after],91))
                self.assertNotIn(result['verdict'],('无偏离','正偏离'))
    def test_statement_parent_scope_receipt_must_preserve_exact_original_context(self):
        before=self.page('技术参数：\n12、仪表IP54；采用大于4英寸段码LCD')
        after=self.page('显示屏，方便观测；',2)
        joined=next(p for p in response.link_adjacent_source_pages([before,after],91)if p.get('_verified_page_chain_receipt'))
        proof=joined['_verified_page_chain_receipt'].metadata();parent=proof['inherited_context']
        self.assertEqual(parent['page'],1)
        self.assertEqual(before['text'][slice(*parent['span'])],parent['text'])
        for change in ['missing','page','span','text','hash','plain_json']:
            with self.subTest(change=change):
                altered=deepcopy(proof);candidate=deepcopy(joined)
                if change=='missing':altered.pop('inherited_context')
                elif change=='page':altered['inherited_context']['page']=2
                elif change=='span':altered['inherited_context']['span'][0]=1
                elif change=='text':altered['inherited_context']['text']=''
                elif change=='hash':altered['inherited_context']['text_sha256']='0'*64
                encoded=json.dumps(altered,ensure_ascii=False,sort_keys=True)
                candidate['_verified_page_chain_receipt']=encoded if change=='plain_json'else response.VerifiedPageChainReceipt(encoded)
                self.assertIsNone(response.page_chain_receipt(candidate))

if __name__=='__main__':unittest.main()
