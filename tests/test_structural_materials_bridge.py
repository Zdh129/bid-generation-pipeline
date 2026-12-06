from copy import deepcopy
import pytest
from test_bound_supported_display_bridge import case
REQ='材质：镜面不锈钢工作室，外壳：冷轧钢板，表面静电喷涂；保温层：优质岩棉板（带CE认证）；加热器：不锈钢电热管'
FIELDS='构成：工作室：镜面不锈钢工作室\n外壳：冷轧钢板，表面静电喷涂\n保温层：优质岩棉板（带CE认证）\n加热器：不锈钢电热管'
RAW=FIELDS+'\n额定功率：3.0kw\n附加功能：4档3速调速风机（230型无风机调速）\n附属品：隔板：2件'


def test_original_native_material_four_AND_is_supported_and_real_freeze_replays_every_object(case):
 param,pages,row,freeze,_=case(3,RAW,req_override=REQ,kind='other')
 assert row['verdict']=='无偏离' and row['offered_text']==REQ
 p=row['verified_source_claim'];assert p['protocol']=='typed_structure_materials_AND_v1'
 assert len(p['object_material_AND_graph'])==4
 assert '230型无风机调速'in p['complete_following_source_preserved']['text']
 assert p['CE_scope_only_the_explicit_insulation_source_statement'] is True
 assert freeze()['clauses'][0]['effective']['offered_text']==REQ

@pytest.mark.parametrize('denial',['本机不支持加热器','本机无法提供保温层','本机未包含外壳','本机不配置工作室'])
def test_explicit_same_object_denial_stays_pending_through_judge_and_real_freeze(case,denial):
 param,pages,row,freeze,_=case(3,RAW+'\n'+denial,req_override=REQ,kind='other')
 assert row['verdict']in {'待确认','无证据待确认'} and not row.get('verified_source_claim')
 assert freeze()['clauses'][0]['effective']['verdict'] in {'待确认','无证据待确认'}

@pytest.mark.parametrize('change',['missing_top','all_removed','material','CE','object_order','bbox','source_scope','native_sha','span_bool','body','source_bytes'])
def test_native_semantic_proof_required_and_allmount_material_scope_or_native_changes_rejected(case,change):
 param,pages,row,freeze,source=case(3,RAW,req_override=REQ,kind='other');row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if change=='material':p['object_material_AND_graph'][0]['value_source_part']['raw_text']='普通塑料'
 elif change=='CE':p['CE_scope_only_the_explicit_insulation_source_statement']=False
 elif change=='object_order':p['object_material_AND_graph'].reverse()
 elif change=='bbox':p['native_source_binding']['four_object_lines_and_independent_next_field'][0]['bbox_pt'][0]+=2
 elif change=='source_scope':p['complete_following_source_preserved']['text']=''
 elif change=='native_sha':p['native_source_binding']['native_page_text_sha256']='f'*64
 elif change=='span_bool':p['source_span'][0]=False
 elif change=='body':p['claimed_body']=REQ.replace('镜面不锈钢','普通钢');row['offered_text']=p['claimed_body']
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change=='missing_top':row.pop('verified_source_claim')
 elif change=='all_removed':
  row.pop('verified_source_claim')
  for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 elif change=='source_bytes':source.write_bytes(source.read_bytes()+b' changed')
 with pytest.raises(ValueError):freeze(row)
