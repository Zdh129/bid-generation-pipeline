"""All cases execute the real freeze boundary against synthetic local sources."""
from copy import deepcopy
import hashlib,json,sys
from pathlib import Path
import pytest
import pymupdf

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tests'),str(ROOT/'.deps')]
from bid_pipeline import freeze_model
from judge_deviations import judge_one,load_corpus,parse_explicit_deviations


def save(p,value):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,ensure_ascii=False))


def case(tmp_path,text='型号：LOCAL-A\n1、远程报警功能\n2、其他参数',req='远程报警功能'):
 root=tmp_path/'project';work=root/'work';package=root/'package';package.mkdir(parents=True);work.mkdir()
 supplier=package/'supplier.pdf'
 with pymupdf.open() as doc:
  p=doc.new_page();p.insert_text((40,40),text,fontname='china-s',fontsize=9);doc.save(supplier)
 digest=hashlib.sha256(supplier.read_bytes()).hexdigest()
 official=package/'official.pdf';official.write_bytes(supplier.read_bytes())
 sources=[{'file':'official.pdf','page':1,'source_sha256':digest}]
 param={'id':'ordinary-no-parser','device_seq':91,'device':'测试设备','param_n':1,'index':1,'text':req,
        'star':False,'sources':sources}
 save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':supplier.name,'path':str(supplier),
  'source_file':supplier.name,'source_sha256':digest,'kind':'confirm','page_texts':[{'page':1,'text':text,
  'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 pages=load_corpus(work/'att_corpus')[91];j=judge_one(param,pages,parse_explicit_deviations(pages))
 save(work/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],'tech_params':[param],
 'star_clauses':[],'counts':{'tech_params':1}})
 save(work/'devices.json',[{'seq':91,'name':'测试设备','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
 save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'LOCAL-A'}})
 save(work/'deviation_judgements.json',{'judgements':[j]})
 return {'root':root,'work':work,'paths':{'package_root':str(package),'attachments_dir':str(package)},
 'project':{'deviation_policy':{'positive_as_no_deviation':True}},'row':j,'param':param,'supplier':supplier}


def freeze(c,row=None):
 if row is not None:save(c['work']/'deviation_judgements.json',{'judgements':[row]})
 return freeze_model(c['root'],c['work'],c['paths'],c['project'],input_fingerprint='a'*64)


def review(c,verdict):
 j=c['row'];r={'id':j['id'],'device_seq':91,'req_text':j['req_text'],'status':'approved',
 'reviewed_by':'local reviewer','reviewed_at':'2026-11-30','reason':'实际来源的结论复核','verdict':verdict,
 'evidence':deepcopy(j['evidence'])}
 c['project']['reviewed_decisions']=[r]
 return r


def test_current_ordinary_positive_is_authorized_by_fresh_machine(tmp_path):
 c=case(tmp_path,req='容器容量：≥100mL',text='型号：LOCAL-A\n1、容器容量：120mL\n2、其他参数');assert c['row']['verdict']=='正偏离' and not c['row'].get('verified_source_claim')
 e=freeze(c)['clauses'][0]['effective'];assert e['offered_text']==c['row']['offered_text']
 assert e['machine_positive_authorization']['mode']=='fresh_local_machine_result'


@pytest.mark.parametrize('head',['本页参数均为样例：','以下功能均为选配：','以下功能不提供：'])
def test_no_typed_parser_fake_positive_rejected_without_any_request_shape_branch(tmp_path,head):
 c=case(tmp_path,text='型号：LOCAL-A\n'+head+'\n1、远程报警功能\n2、其他参数')
 assert c['row']['verdict'] in {'待确认','无证据待确认'} and not c['row'].get('verified_source_claim')
 row=deepcopy(c['row']);row.update(verdict='无偏离',offered_text='远程报警功能',
  offered_source_text='远程报警功能',source_conflict=False,needs_project_confirmation=False)
 row.update(reviewed_decision={'approved':True},review_application={'applied':True},
  source_claim_replay={'approved':True},machine_positive_authorization={'approved':True},approved=True)
 with pytest.raises(ValueError):freeze(c,row)


@pytest.mark.parametrize('field,value',[('offered_text','远程报警功能，并具有网络接入'),
 ('offered_source_text','不是实际原文'),('source_conflict',True),('needs_project_confirmation',True)])
def test_ordinary_positive_must_preserve_complete_current_body_and_flags(tmp_path,field,value):
 c=case(tmp_path);r=deepcopy(c['row']);r[field]=value
 with pytest.raises(ValueError):freeze(c,r)


def test_fabricated_review_markers_do_not_disable_policy_or_machine_gate(tmp_path):
 c=case(tmp_path,req='功率：≥200W',text='型号：LOCAL-A\n1、功率：100W\n2、其他参数')
 assert c['row']['verdict']=='负偏离';r=deepcopy(c['row']);r['verdict']='正偏离'
 r['reviewed_decision']={'status':'approved'};r['source_claim_replay']={'approved':True}
 with pytest.raises(ValueError):freeze(c,r)


def test_real_local_review_changes_only_verdict_and_keeps_current_body(tmp_path):
 c=case(tmp_path);review(c,'负偏离')
 e=freeze(c)['clauses'][0]['effective'];assert e['verdict']=='负偏离'
 assert e['offered_text']==c['row']['offered_text'] and e['reviewed_decision']['status']=='approved'


def test_real_positive_review_cannot_approve_an_edited_public_body(tmp_path):
 c=case(tmp_path);review(c,'无偏离');row=deepcopy(c['row']);row['offered_text']='远程报警功能，且防水'
 with pytest.raises(ValueError):freeze(c,row)


def test_review_may_correct_raw_verdict_but_not_raw_truthful_body(tmp_path):
 c=case(tmp_path,req='功率：≥200W',text='型号：LOCAL-A\n1、功率：100W\n2、其他参数')
 assert c['row']['verdict']=='负偏离';review(c,'负偏离');r=deepcopy(c['row']);r['verdict']='无偏离'
 e=freeze(c,r)['clauses'][0]['effective'];assert e['verdict']=='负偏离'
 assert e['offered_text']==c['row']['offered_text']


@pytest.mark.parametrize('mutation',['duplicate','unknown','device_bool','param_float','star_int','wrong_req','page_bool','evidence_extra'])
def test_identity_and_evidence_types_are_not_json_aliases(tmp_path,mutation):
 c=case(tmp_path);r=deepcopy(c['row'])
 if mutation=='duplicate':
  save(c['work']/'deviation_judgements.json',{'judgements':[r,deepcopy(r)]})
  with pytest.raises(ValueError):freeze(c)
  return
 if mutation=='unknown':r['id']='made-up'
 elif mutation=='device_bool':r['device_seq']=True
 elif mutation=='param_float':r['param_n']=1.0
 elif mutation=='star_int':r['star']=0
 elif mutation=='wrong_req':r['req_text']='远程报警'
 elif mutation=='page_bool':r['evidence'][0]['page']=True
 elif mutation=='evidence_extra':r['evidence'].append(deepcopy(r['evidence'][0]))
 with pytest.raises(ValueError):freeze(c,r)


def test_original_source_bytes_cannot_go_stale_even_for_untyped_legacy_positive(tmp_path):
 c=case(tmp_path);c['supplier'].write_bytes(c['supplier'].read_bytes()+b'\nsource changed\n')
 with pytest.raises(ValueError):freeze(c)


def test_valid_local_field_proof_never_overrides_new_same_object_negative_source(tmp_path):
 from source_claims import replay_field_claim
 c=case(tmp_path,req='胶带取样器1套（5组）',text='设备名称：测试设备\n1、夹具名称及数量：胶带取样器1套（5组）；')
 old=deepcopy(c['row']);proof=old['verified_source_claim']
 assert proof['protocol']=='closed_field_v1'
 other=c['supplier'].with_name('other.pdf');raw='设备名称：测试设备\n1、胶带取样器：本机不提供胶带取样器。'
 with pymupdf.open() as pdf:
  p=pdf.new_page();p.insert_text((40,40),raw,fontname='china-s',fontsize=9);pdf.save(other)
 save(c['work']/'att_corpus/eq91_other.json',{'seq':91,'file':other.name,'path':str(other),
  'source_file':other.name,'source_sha256':hashlib.sha256(other.read_bytes()).hexdigest(),'kind':'confirm',
  'page_texts':[{'page':1,'text':raw,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 pages=load_corpus(c['work']/'att_corpus')[91]
 assert replay_field_claim(c['param']['text'],pages,proof,proof['claimed_body'])
 current=judge_one(c['param'],pages,parse_explicit_deviations(pages))
 assert current['verdict'] not in {'无偏离','正偏离','响应'}
 old.update(verdict='无偏离',source_conflict=False,needs_project_confirmation=False)
 with pytest.raises(ValueError):freeze(c,old)
