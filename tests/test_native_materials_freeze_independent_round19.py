"""Real final judge/freeze of four native material objects; no mocked assembly."""
from pathlib import Path
from copy import deepcopy
import sys,pytest
R=Path(__file__).resolve().parents[1];B=R.parent
sys.path[:0]=[str(R/'tests'),str(R/'tools')]
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze,save
from test_feature_binding_independent_round11 import rewrite_case
from judge_deviations import load_corpus,judge_one
from structural_materials import replay_structural_materials
REQ='材质：镜面不锈钢工作室，外壳：冷轧钢板，表面静电喷涂；保温层：优质岩棉板（带CE认证）；加热器：不锈钢电热管'
FIELDS='构成：工作室：镜面不锈钢工作室\n外壳：冷轧钢板，表面静电喷涂\n保温层：优质岩棉板（带CE认证）\n加热器：不锈钢电热管'

def setup(case,tail='',expected='无偏离'):
 param=rewrite_case(case,REQ,'型号：NATIVE-MATERIAL\n技术参数：\n'+FIELDS+'\n额定功率：3.0kw\n可增加配置：隔板、RS485接口\n'+tail,expected_verdict=expected)
 import json
 path=case['work']/'att_corpus/eq91_confirm.json';doc=json.loads(path.read_text());doc['kind']='other';save(path,doc)
 pages=load_corpus(case['work']/'att_corpus')[91];j=judge_one(param,pages,[]);assert j['verdict']==expected
 case['judgement']=j;save(case['work']/'deviation_judgements.json',{'judgements':[j]})
 return param,pages,j


def test_native_other_source_new_semantic_AND_is_replayed_at_real_freeze(freeze_case):
 param,pages,j=setup(freeze_case);p=j['verified_source_claim']
 assert j['offered_text']==REQ and p['protocol']=='typed_structure_materials_AND_v1'
 assert [i['object']for i in p['object_material_AND_graph']]==['工作室','外壳','保温层','加热器']
 assert replay_structural_materials(param,pages,p,REQ)
 actual=freeze(freeze_case)['clauses'][0]['effective']
 assert actual['verdict']=='无偏离'and actual['offered_source_text']==FIELDS
 assert actual['verified_source_claim']==p and actual['source_claim_replay']['protocol']=='local_source_claim_replay_v1'

@pytest.mark.parametrize('deny',['本机不支持加热器','本机无法提供保温层','本机未包含外壳','本机不配置工作室'])
def test_negative_material_object_remains_pending_in_final_judge_and_real_freeze(freeze_case,deny):
 param,pages,j=setup(freeze_case,deny,expected='无证据待确认')
 assert not j.get('verified_source_claim')
 assert freeze(freeze_case)['clauses'][0]['effective']['verdict']=='无证据待确认'

@pytest.mark.parametrize('change',['all_removed','missing_top','object','CE_scope','native_bbox','public','source_scope','source_bytes','evidence_page_bool'])
def test_caller_cannot_freeze_altered_object_certificate_native_binding_or_erase_all_proof(freeze_case,change):
 param,pages,j=setup(freeze_case);j=deepcopy(j);p=deepcopy(j['verified_source_claim'])
 if change=='object':p['object_material_AND_graph'][2]['object']='外壳'
 elif change=='CE_scope':p['CE_scope_only_the_explicit_insulation_source_statement']=1
 elif change=='native_bbox':p['native_source_binding']['four_object_lines_and_independent_next_field'][0]['bbox_pt'][0]+=10
 elif change=='public':p['claimed_body']=REQ.replace('优质岩棉板','玻璃纤维');j['offered_text']=p['claimed_body']
 elif change=='source_scope':p['complete_following_source_preserved']['text']=''
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change=='all_removed':
  j.pop('verified_source_claim')
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 elif change=='missing_top':j.pop('verified_source_claim')
 elif change=='source_bytes':freeze_case['supplier'].write_bytes(freeze_case['supplier'].read_bytes()+b'changed')
 elif change=='evidence_page_bool':j['evidence'][0]['page']=True
 j['source_claim_replay']={'protocol':'API','approved':True}
 with pytest.raises(ValueError):freeze(freeze_case,j)
