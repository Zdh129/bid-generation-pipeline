"""Post-noun universal quantifiers share the same pure scope across fallbacks."""
from pathlib import Path
import sys,pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
import judge_deviations,bid_pipeline
from explicit_document_scope import explicit_document_scope_limits
from test_explicit_document_scope_common import FAMILIES,param
from test_source_multi_declarations import page
from test_round17_multi_sensitivity_freeze import freeze_case

@pytest.mark.parametrize('footer',['本节功能全部选配','前述参数所有均为示例','本表数据各项仅供参考'])
@pytest.mark.parametrize('req,content',FAMILIES)
def test_common_scope_blocks_named_literal_and_numeric_in_default_judge_and_true_freeze(freeze_case,footer,req,content):
 row,freeze,_=freeze_case(req,content+'\n'+footer,normalize=True)
 assert row['verdict']=='无证据待确认'and not row.get('verified_source_claim')
 assert freeze(row)['clauses'][0]['effective']['verdict']=='无证据待确认'
 found=explicit_document_scope_limits(content+'\n'+footer)
 assert len(found)==1 and found[0]['raw_quote'].lstrip('\n')==footer
 assert (content+'\n'+footer)[slice(*found[0]['source_span'])]==found[0]['raw_quote']

@pytest.mark.parametrize('text',['本机功能全部正常','当前程序具有全部参数','全部工作功能可用','举例说明所有参数','样品名称：示例样品'])
def test_ordinary_positive_text_or_bare_quantifier_remains_outside_scope(text):
 assert not explicit_document_scope_limits(text)
