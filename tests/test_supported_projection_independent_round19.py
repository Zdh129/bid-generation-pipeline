"""Independent object/sample/extra-attribute boundaries for display-only fields."""
from pathlib import Path
from copy import deepcopy
import importlib.util,sys,pytest
R=Path(__file__).resolve().parents[1];B=R.parent;S=R/'tools'
sys.path[:0]=[str(R/'tools'),str(R/'tests')]
from test_feature_binding_independent_round11 import local_pages
spec=importlib.util.spec_from_file_location('C_supported_property_projection',S/'supported_property_projection.py');h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
OVER='抗过载保护，可保护称重传感器，防止过载和秤盘意外掉落。';OR='抗过载保护，可保护称重传感器，防止过载。'
SHELL='全金属外壳，防止刺激性化学物质对传感器的影响，耐腐蚀';SR='耐腐蚀外壳，防止刺激性化学物质对传感器的影响。'
CLEAN='可以不借助工具轻松拆卸天平所有玻璃风罩，便于清洁天平；';XR='重现性：色度（x，y）+/-0.0004（去离子水）'

def source(parent=''):return parent+'\n型号：LOCAL-A\n22.'+OVER+'\n23.'+SHELL+'\n24.'+CLEAN

def xy(parent=''):return parent+'\n投标型号：LOCAL-B\n技术参数：\n重现性\n色度(x,y)\n+/-0.0004(去离子水),△E 0.4\n测量时间\n少于30秒\n光源\n5V,10W卤钨灯'

@pytest.mark.parametrize('req,raw',[(OR,source()),(SR,source()),(XR,xy())])
def test_raw_full_source_and_focused_public_object_are_distinct_and_replayable(local_pages,req,raw):
 page=local_pages.page(raw);c=h.property_projection_candidates(req,page,all_pages=[page])[0];p=h.property_projection_receipt(c)
 assert p['semantic_approval']is False
 assert raw[slice(*p['source_span'])]==p['raw_quote']
 assert raw[slice(*p['parent_context']['span'])]==p['parent_context']['text']
 assert h.replay_property_projection(req,[page],p,c['text'])
 if req==XR:
  assert c['text']==XR and '去离子水'in c['text']
  assert p['property_graph']['value_literal']=='0.0004'and p['source_extra']['value_literal']=='0.4'
  assert '△E 0.4'in p['raw_quote']and'△E'not in c['text']
 elif req==OR:
  assert c['text']==OR and p['source_extra']['full_original_effect_conjunction']=='防止过载和秤盘意外掉落'
  assert '秤盘意外掉落'in p['raw_quote']and'秤盘'not in c['text']
 else:
  assert c['text']=='全金属外壳，耐腐蚀，防止刺激性化学物质对传感器的影响。'
  assert p['property_graph']['material_does_not_imply_corrosion_resistance']is True

@pytest.mark.parametrize('changed',[xy().replace('0.0004(去离子水),△E 0.4','0.4(去离子水),△E 0.0004'),
 xy().replace('去离子水','蒸馏水'),xy().replace('(去离子水)',''),xy().replace('色度(x,y)','色温'),
 xy().replace('0.0004','0.00040'),xy().replace('重现性\n','重复性\n'),xy().replace('测量时间\n','适用条件\n')])
def test_xy_literal_object_precision_spelling_and_water_condition_cannot_be_substituted(local_pages,changed):
 assert not h.property_projection_candidates(XR,local_pages.page(changed))

@pytest.mark.parametrize('req,changed',[(OR,source().replace('可保护称重传感器','可保护外壳')),
 (OR,source().replace('防止过载和','防止')),(OR,source().replace(OVER,OVER+'仅在空载下有效。')),
 (SR,source().replace('，耐腐蚀','')),(SR,source().replace('全金属外壳','涂层塑料外壳')),
 (SR,source().replace('对传感器的影响','对操作者的影响')),(SR,source().replace(SHELL,SHELL+'（典型性能）'))])
def test_projection_does_not_infer_a_missing_requested_predicate_or_remove_real_restriction(local_pages,req,changed):
 assert not h.property_projection_candidates(req,local_pages.page(changed))

@pytest.mark.parametrize('parent',['以下均不提供：','本页参数均为样例：','样品条件：限定标准水样','招标参数：'])
def test_parent_scope_never_reset_by_model_or_technical_heading(local_pages,parent):
 for req,body in [(OR,source(parent+'\n技术参数：')),(XR,xy(parent+'\n技术参数：'))]:
  assert not h.property_projection_candidates(req,local_pages.page(body))

@pytest.mark.parametrize('alter',[{'source_column':False},{'offered_column':False},{'kind':'brochure'},{'page':True}])
def test_verified_physical_source_role_is_required_even_for_display_only(local_pages,alter):
 page=local_pages.page(source());assert not h.property_projection_candidates(OR,{**page,**alter})

@pytest.mark.parametrize('state',['无证据待确认','负偏离'])
def test_no_semantic_upgrade_when_only_a_display_candidate_is_available(local_pages,state):
 page=local_pages.page(source());c=h.property_projection_candidates(OR,page)[0];p=h.property_projection_receipt(c)
 ident={k:page[k]for k in h._IDENTITY if k!='device_seq'};row=dict(req_text=OR,verdict=state,offered_text=p['raw_quote'],offered_source_text=p['raw_quote'],evidence=[dict(ident,snippet=p['raw_quote'])])
 before=deepcopy(row);assert h.project_supported_result(OR,[page],row)is row and row==before


def test_only_existing_cited_same_value_source_can_be_projected(local_pages):
 page=local_pages.page(xy());c=h.property_projection_candidates(XR,page)[0];p=h.property_projection_receipt(c)
 ident={k:page[k]for k in h._IDENTITY if k!='device_seq'};old=dict(req_text=XR,verdict='无偏离',offered_text=p['raw_quote'],offered_source_text=p['raw_quote'],evidence=[dict(ident,snippet=p['raw_quote'])])
 before=deepcopy(old);projected=h.project_supported_result(XR,[page],old)
 assert old==before and projected['offered_text']==XR and projected['verdict']==old['verdict']
 for change in [dict(evidence=[]),dict(evidence=[dict(ident,page=2,snippet=p['raw_quote'])]),dict(evidence=[dict(ident,snippet='色度(x,y)其它值')]),dict(needs_project_confirmation=True),dict(source_conflict=True)]:
  altered={**old,**change};assert h.project_supported_result(XR,[page],altered)is altered


def test_opaque_claim_and_json_strict_graph_cannot_self_approve_or_survive_source_mutation(local_pages):
 page=local_pages.page(xy());c=h.property_projection_candidates(XR,page)[0];p=h.property_projection_receipt(c)
 fake={**c,h._KEY:str(c[h._KEY])};assert h.property_projection_receipt(fake)is None
 for key,value in [('source_extra',{'independent_sibling_metric':'xy','value_literal':'0.4'}),('source_span',[False,True]),('semantic_approval',0)]:
  forged=deepcopy(p);forged[key]=value;assert not h.replay_property_projection(XR,[page],forged,XR)
 forged=deepcopy(p);forged['property_graph']['sample_condition_retained_in_public']=1
 assert not h.replay_property_projection(XR,[page],forged,XR)
 path=Path(page['source_path']);path.write_bytes(path.read_bytes()+b'changed')
 assert not h.replay_property_projection(XR,[page],p,XR)
