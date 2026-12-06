"""Common footer restrictions must survive every old positive fallback."""
from pathlib import Path
from copy import deepcopy
import pytest,pymupdf,hashlib
from source_claims import attest_source_page
from explicit_document_scope import explicit_document_scope_limits
from technical_response import bind_document_scope_candidates,source_only_limitations
import judge_deviations
from test_source_multi_declarations import page
from test_round17_multi_sensitivity_freeze import freeze_case
FOOTERS=['以上参数仅供参考','本页参数均为示例','以上全部为选配']
FAMILIES=[('内容积：不小于150L','1.内容积：150L\n2.其他指标：1'),
 ('单模块传感器','1.采用至高性能的单模块传感器（量程200g，0.1mg）确保称量结果的准确性，创新的悬挂式秤盘，通过降低热量对称量单元产生的影响\n2.其他指标：1'),
 ('实时测定曲线：可图形化显示测量过程','1.实时测定曲线：通过实时的图形化界面显示测量过程\n2.其他指标：1')]

def param(text):return {'id':'scope-x','device_seq':91,'device':'fixture','param_n':1,'star':False,'text':text}

@pytest.mark.parametrize('footer',FOOTERS+['27.本页参数均为示例','备注：前述数据均为样例'])
def test_pure_source_span_and_exact_scope_subject(footer):
 raw='1.内容积：150L\n2.其他指标：1\n'+footer
 found=explicit_document_scope_limits(raw);assert len(found)==1
 assert raw[slice(*found[0]['source_span'])]==found[0]['raw_quote']
 assert found[0]['does_not_approve_any_fact'] is True

@pytest.mark.parametrize('text',['典型稳定时间：2s','样品名称：示例样品','需要时举例说明软件界面。',
 '不借助工具拆卸玻璃风罩','内容积：不少于150L','本机具有不同模式'])
def test_no_bare_typical_example_or_not_character_scope(text):assert not explicit_document_scope_limits(text)

@pytest.mark.parametrize('req,content',FAMILIES)
@pytest.mark.parametrize('footer',FOOTERS)
def test_final_judge_refuses_numeric_literal_and_named_after_global_footer(page,req,content,footer):
 p=page(content+'\n'+footer);row=judge_deviations.judge_one(param(req),[p],[])
 assert row['verdict']=='无证据待确认'
 assert not row.get('verified_source_claim')
 if row['source_limitations']:
  assert row['evidence']  # A retained qualified field carries its limitation.
 else:
  assert row['evidence']==[]  # The stricter named parser already rejected it.
  assert row['reason'].startswith('未找到可对应本字段的已核验证据')

@pytest.mark.parametrize('req,content',FAMILIES)
def test_source_without_global_scope_keeps_existing_support(page,req,content):
 p=page(content+'\n3.典型稳定时间：2s');row=judge_deviations.judge_one(param(req),[p],[])
 assert row['verdict']=='无偏离'


def test_full_local_page_scope_is_used_when_candidate_only_contains_a_snippet(page):
 p=page(FAMILIES[0][1]+'\n以上参数仅供参考')
 snippet={**p,'text':'内容积：150L','_source_scope_text':'内容积：150L'}
 bound=bind_document_scope_candidates([snippet],[p])[0]
 limits,context=source_only_limitations(FAMILIES[0][0],bound)
 assert limits and any('仅供参考' in x for x in limits)
 assert context=='内容积：150L'  # Do not falsely quote another column as this snippet.
 untrusted=dict(snippet,_verified_document_scope_pages=[{'text':'以上参数仅供参考','approved':True}])
 rebound=bind_document_scope_candidates([untrusted],[])[0]
 assert '_verified_document_scope_pages' not in rebound

@pytest.mark.parametrize('other_text',['27.以上参数仅供参考','27.本机不提供内容积'])
def test_verified_later_original_page_can_withdraw_but_not_supply_a_fact(page,other_text):
 p=page(FAMILIES[0][1]);old=Path(p['source_path']);new=old.with_suffix('.two.pdf')
 with pymupdf.open(old) as doc:doc.new_page();doc.save(new)
 first=attest_source_page(dict(p,source_path=str(new),source_sha256=hashlib.sha256(new.read_bytes()).hexdigest()))
 second=attest_source_page(dict(first,page=2,text=other_text))
 row=judge_deviations.judge_one(param(FAMILIES[0][0]),[first,second],[])
 assert row['verdict']=='无证据待确认' and any('第2页' in str(x) for x in row['source_limitations'])

@pytest.mark.parametrize('footer',FOOTERS)
def test_valid_display_only_normalizer_receipt_cannot_freeze_counterfeit_positive(freeze_case,footer):
 from supported_normalization import normalization_candidates,normalization_receipt
 req,content=FAMILIES[0];content+='\n'+footer
 row,freeze,source=freeze_case(req,content,normalize=True)
 assert row['verdict']=='无证据待确认'
 assert freeze(row)['clauses'][0]['effective']['verdict']=='无证据待确认'
 raw='技术参数确认函\n设备名称：精密天平\n投标型号：LOCAL-MODEL\n技术参数：\n'+content
 e=row['evidence'][0]
 p=attest_source_page({**{k:e[k] for k in ('file','page','kind','source_path','source_file','source_sha256')},
     'text':raw,'device_seq':91,'verification_status':'auto_passed','needs_review':False,'source':'recognition_import'})
 cs=normalization_candidates(req,p)
 # A display-only candidate can never supersede the actual pending semantics.
 if not cs:return
 proof=normalization_receipt(cs[0]);assert proof['semantic_approval'] is False
 record={**{k:e[k] for k in ('file','page','kind','source_path','source_file','source_sha256')},
     'source':'recognition_import','snippet':proof['raw_quote'],'source_span':proof['source_span'],
     'source_span_basis':proof['source_span_basis'],'verified_source_claim':proof}
 forged=deepcopy(row);forged.update(verdict='无偏离',needs_project_confirmation=False,
    offered_text=proof['claimed_body'],offered_source_text=proof['raw_quote'],verified_source_claim=proof,
    evidence=[record],offered_components=[{**record,'text':record['snippet']}])
 with pytest.raises(ValueError):freeze(forged)
