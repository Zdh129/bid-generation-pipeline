from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from copy import deepcopy
import hashlib,json
import pytest,pymupdf
from source_claims import attest_source_page
from source_multi_declarations import (multi_declaration_candidates as candidates,multi_declaration_receipt as receipt,
 replay_multi_declaration as replay,LocalMultiDeclarationReceipt)
SCREEN_REQ='彩色触摸屏，内置8种应用程序，包括基础称量.计件称量.百分比称量.检重称量.统计功能等。'
PORTS_REQ='至少配置4个接口：USB-A.USB-C.RS232.以太网，蓝牙选件，方便链接外围设备和数据传输'
SCREEN='12.4.5英寸彩色触摸屏\n13.内置8种应用程序，包括基础称量.计件称量.百分比称量.检重称量.统计功能等。\n14.统计数据分析'
CLEAN='24.可以不借助工具轻松拆卸天平所有玻璃风罩，便于清洁天平；\n'
PORTS='25.提供4个接口：USB-A、USB-C、RS232、以太网，蓝牙选件，方便连接外围设备和数据传输\n26.结果记事本功能'

@pytest.fixture
def page(tmp_path):
 count=0
 def build(content,*,parent='',trusted=True,kind='confirm',model='LOCAL-MODEL'):
  nonlocal count
  count+=1;p=tmp_path/f'confirm-{count}.pdf';text=parent+'技术参数确认函\n设备名称：精密天平\n投标型号：'+model+'\n技术参数：\n'+content
  with pymupdf.open() as doc:
   pg=doc.new_page(width=700,height=850);pg.insert_text((20,30),text,fontname='china-s',fontsize=8);doc.save(p)
  raw={'file':p.name,'source_file':'device91/'+p.name,'source_path':str(p),'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
     'page':1,'kind':kind,'device_seq':91,'text':text,'verification_status':'auto_passed','needs_review':False,'source':'recognition_import'}
  return attest_source_page(raw) if trusted else dict(raw,approved=True)
 return build

@pytest.mark.parametrize('req,text',[(SCREEN_REQ,SCREEN),(PORTS_REQ,CLEAN+PORTS)])
def test_complete_same_model_and_full_raw_values(page,req,text):
 p=page(text);cs=candidates(req,p,all_pages=[p]);assert len(cs)==1
 c=cs[0];proof=receipt(c)
 assert proof['property_graph']['operator']=='AND' and proof['all_requested_atoms_bound'] is True
 assert p['text'][slice(*proof['source_span'])]==proof['raw_quote']
 for atom in proof['all_atomic_source_spans']:
  assert p['text'][slice(*atom['span'])]==atom['raw_quote']
 assert replay(req,[p],proof,c['text'])
 assert proof['model_binding']['source_model_raw']=='LOCAL-MODEL'
 if req==SCREEN_REQ:
  assert c['text'].startswith('4.5英寸彩色触摸屏')
  assert proof['property_graph']['programs']['count']==8
  assert len(proof['declarations_AND'])==2
  assert not proof['parent_scope_disambiguations']
 else:
  assert '蓝牙选件' in c['text'] and proof['property_graph']['ports_count']==4
  assert len(proof['parent_scope_disambiguations'])==1
  dis=proof['parent_scope_disambiguations'][0]
  assert dis['operator_raw_quote']=='不借助工具'
  assert proof['parent_context']['text'].endswith(CLEAN)
  assert '不借助工具' in proof['parent_context']['text'] and '不' not in c['text']

@pytest.mark.parametrize('bad',[SCREEN.replace(t,'') for t in ['4.5','英寸','彩色','触摸屏','内置','8种','基础称量','计件称量','百分比称量','检重称量','统计功能','等']]+[
 SCREEN.replace('检重称量','检查称量'),SCREEN.replace('8种','9种'),SCREEN.replace('13.','15.'),
 SCREEN.replace('内置8种','可选内置8种'),SCREEN.replace('13.','其他型号：OTHER\n13.'),
 SCREEN.replace('内置8种应用程序','内置8种应用程序（仅用于指定样品）')])
def test_each_screen_program_atom_and_true_original_spelling_required(page,bad):
 assert candidates(SCREEN_REQ,page(bad))==[]

@pytest.mark.parametrize('bad',[PORTS.replace(t,'') for t in ['4个接口','USB-A','USB-C','RS232','以太网','蓝牙选件','连接外围设备','数据传输']]+[
 PORTS.replace('4个接口','3个接口'),PORTS.replace('蓝牙选件','标配蓝牙'),
 PORTS.replace('提供4个','可选提供4个'),PORTS.replace('数据传输','数据传输（仅用于指定样品）')])
def test_all_four_distinct_ports_optional_member_and_data_predicate(page,bad):
 assert candidates(PORTS_REQ,page(CLEAN+bad))==[]

@pytest.mark.parametrize('header',['选配功能：\n','以下均不供货：\n','要求值：\n','招标参数：\n','示例参数：\n','样例数据：\n','典型功能：\n','样品条件：指定粉末\n','测试条件：实验室\n'])
def test_parent_scope_not_reset_by_technical_heading_or_cleaning_peer(page,header):
 assert candidates(SCREEN_REQ,page(SCREEN,parent=header))==[]
 assert candidates(PORTS_REQ,page(CLEAN+PORTS,parent=header))==[]

@pytest.mark.parametrize('peer',[CLEAN.replace('不借助工具','不提供接口也不借助工具'),
 CLEAN.replace('可以不借助工具','不'),CLEAN.replace('所有玻璃风罩','接口'),
 CLEAN+'24.以下接口均不提供：\n',CLEAN+'24.样例数据：\n'])
def test_no_global_not_mask_and_no_arbitrary_previous_peer_approval(page,peer):
 assert not candidates(PORTS_REQ,page(peer+PORTS))

@pytest.mark.parametrize('change',[{'source_column':'required'},{'offered_column':True},{'_verified_offered_column_receipt':{}},
 {'kind':'brochure'},{'page':True},{'device_seq':92},{'needs_review':True},{'source_sha256':'a'*64}])
def test_runtime_source_identity_and_plain_roles_failclosed(page,change):
 p=page(SCREEN);c=candidates(SCREEN_REQ,p)[0];proof=receipt(c);p.update(change)
 assert not candidates(SCREEN_REQ,p) and not replay(SCREEN_REQ,[p],proof,c['text'])


def test_plain_json_fake_receipt_req_extra_clause_and_raw_source_change(page):
 p=page(SCREEN);c=candidates(SCREEN_REQ,p)[0];proof=receipt(c)
 assert not candidates(SCREEN_REQ,page(SCREEN,trusted=False))
 assert not candidates(SCREEN_REQ,json.loads(json.dumps(p)))
 assert receipt(dict(c,_verified_multi_declaration_receipt=str(c['_verified_multi_declaration_receipt']))) is None
 with pytest.raises(TypeError):LocalMultiDeclarationReceipt(json.dumps(proof))
 assert not candidates(SCREEN_REQ+'，并具有远程报警功能',p)
 assert not candidates({'text':SCREEN_REQ,'device_seq':92},p)
 for key in ('property_graph','declarations_AND','parent_context','model_binding','following_boundary','all_atomic_source_spans'):
  changed=deepcopy(proof);changed[key]={'approved':True}
  assert not replay(SCREEN_REQ,[p],changed,c['text'])
 path=Path(p['source_path']);path.write_bytes(path.read_bytes()+b'\nchanged original')
 assert receipt(c) is None and not replay(SCREEN_REQ,[p],proof,c['text'])

@pytest.mark.parametrize('footer',['以上内容仅供参考。','本页功能均为示例。','前述各项均为选配。'])
def test_explicit_retroactive_page_or_preceding_scope_remains_live(page,footer):
 assert not candidates(SCREEN_REQ,page(SCREEN+'\n'+footer))
 assert not candidates(PORTS_REQ,page(CLEAN+PORTS+'\n'+footer))


@pytest.mark.parametrize('parent',['以下参数均为示例：\n','本页参数均为样例：\n'])
def test_explicit_scoped_sample_headings_are_not_reset(page,parent):
 assert not candidates(SCREEN_REQ,page(SCREEN,parent=parent))
 assert not candidates(PORTS_REQ,page(CLEAN+PORTS,parent=parent))


def test_unseen_prior_page_and_real_source_deviation_path_are_not_authority(page):
 original=page(SCREEN);source=Path(original['source_path'])
 with pymupdf.open(source) as doc:
  doc.new_page();doc.save(source.with_suffix('.second.pdf'))
 changed=dict(original,source_path=str(source.with_suffix('.second.pdf')),page=2)
 changed['source_sha256']=hashlib.sha256(Path(changed['source_path']).read_bytes()).hexdigest()
 changed=attest_source_page(changed)
 assert not candidates(SCREEN_REQ,changed)
 for field in ('file','source_file','source_path'):
  raw=dict(original)
  if field=='source_path':
   target=source.parent/'真实偏离表.pdf';target.write_bytes(source.read_bytes());raw[field]=str(target)
  else:raw[field]='真实偏离表.pdf'
  raw=attest_source_page(raw)
  assert not candidates(SCREEN_REQ,raw)


def test_another_physically_verified_same_document_negative_cannot_be_ignored(page):
 first=page(CLEAN+PORTS);source=Path(first['source_path']);two=source.with_suffix('.two.pdf')
 with pymupdf.open(source) as doc:
  doc.new_page();doc.save(two)
 first=dict(first,source_path=str(two),source_sha256=hashlib.sha256(two.read_bytes()).hexdigest())
 first=attest_source_page(first)
 other=attest_source_page(dict(first,page=2,text='27.本机不提供USB-C接口'))
 assert not candidates(PORTS_REQ,first,all_pages=[first,other])
 assert not candidates(PORTS_REQ,first,all_pages=[])
 assert candidates(PORTS_REQ,first,all_pages=[first])
 assert not candidates(PORTS_REQ,first,all_pages=[first,other,other])

@pytest.mark.parametrize('req,content',[(SCREEN_REQ,SCREEN.replace('14.统计数据分析','14.适用条件：仅用于指定样品')),
 (PORTS_REQ,(CLEAN+PORTS).replace('26.结果记事本功能','26.供货范围：另购接口模块'))])
def test_explicit_following_applicability_or_supply_boundary_not_discarded(page,req,content):
 assert not candidates(req,page(content))
