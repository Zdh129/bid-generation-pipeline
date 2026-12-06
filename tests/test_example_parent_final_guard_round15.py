"""Explicit source examples cannot regain approval through legacy fallbacks."""
from copy import deepcopy
import pytest

from test_named_properties_independent_round13 import pages,SINGLE,LEVEL
from test_feature_binding_independent_round11 import rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze
from judge_deviations import judge_one,load_corpus
from source_statements import statement_claim_candidates,statement_claim_receipt

CASES=[('单模块传感器',SINGLE),('水平控制系统',LEVEL),
    ('不低于7英寸中文彩色智能触摸屏','7英寸中文彩色智能触摸屏'),
    ('实时测定曲线：可图形化显示测量过程；','实时测定曲线：通过实时的图形化界面显示测量过程；')]


def parameter(req):return {'id':'example-guard','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':req}


@pytest.mark.parametrize('parent',['示例参数：','样例数据：'])
@pytest.mark.parametrize('req,source',CASES)
@pytest.mark.parametrize('across',[False,True])
def test_final_judge_rejects_source_examples_for_new_and_old_named_graphs(pages,parent,req,source,across):
    texts=['型号：LOCAL-MODEL\n1、普通参数\n2、'+parent,'3、'+source+'\n4、其他参数']if across else[
        '型号：LOCAL-MODEL\n1、'+parent+'\n技术参数：\n2、'+source+'\n3、其他参数']
    corpus=pages(texts);row=judge_one(parameter(req),corpus,[])
    assert row['verdict']not in {'无偏离','正偏离'}


@pytest.mark.parametrize('parent',['示例参数：','样例数据：'])
@pytest.mark.parametrize('req,source',[('称量范围：0.1g-200g','称量范围：0.1mg-200g'),('双层叠加组合。','双层叠加组合。')])
def test_source_examples_cannot_bypass_via_legacy_numeric_or_exact_short_statement(pages,parent,req,source):
    corpus=pages([parent+'\n型号：LOCAL-MODEL\n1、'+source+'\n2、其他参数'])
    row=judge_one(parameter(req),corpus,[])
    assert row['verdict']not in {'无偏离','正偏离'}


@pytest.mark.parametrize('parent',['示例参数：','样例数据：'])
@pytest.mark.parametrize('req,source',[('双层叠加组合。','双层叠加组合。'),('称量范围：0.1g-200g','称量范围：0.1mg-200g')])
def test_real_freeze_keeps_exact_literal_or_numeric_source_pending_under_example_parent(freeze_case,parent,req,source):
    raw=parent+'\n型号：LOCAL-MODEL\n1、'+source+'\n2、其他参数'
    rewrite_case(freeze_case,req,raw,expected_verdict='无证据待确认')
    pages=load_corpus(freeze_case['work']/'att_corpus')[91]
    candidates=statement_claim_candidates(req,pages[0])
    assert not candidates  # The global source guard must also constrain the local factory.
    clause=freeze(freeze_case)['clauses'][0];effective=clause['effective']
    assert clause['raw']['verdict']=='无证据待确认'
    assert effective['verdict']=='无证据待确认'
    assert not effective.get('verified_source_claim')
