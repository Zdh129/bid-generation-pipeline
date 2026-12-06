"""Explicit parent example scopes also constrain old named components."""
import pytest
from test_named_properties_independent_round13 import pages,SINGLE,LEVEL
import named_properties as named


@pytest.mark.parametrize('parent',['典型数据：','示例参数：','样例数据：'])
@pytest.mark.parametrize('req,source',[('单模块传感器',SINGLE),('水平控制系统',LEVEL)])
@pytest.mark.parametrize('across_page',[False,True])
def test_explicit_limited_parent_also_applies_to_existing_named_component_grammars(pages,parent,req,source,across_page):
    if across_page:
        corpus=pages(['型号：LOCAL-MODEL\n1、正常参数\n2、'+parent,
            '3、'+source+'\n4、其他参数'])
        selected=corpus[1]
    else:
        corpus=pages(['型号：LOCAL-MODEL\n1、'+parent+'\n技术参数：\n2、'+source+'\n3、其他参数'])
        selected=corpus[0]
    assert not named.named_property_candidates(req,selected,all_pages=corpus)


@pytest.mark.parametrize('req,source',[('单模块传感器',SINGLE),('水平控制系统',LEVEL)])
def test_closed_typical_repeatability_metric_does_not_become_a_global_typical_data_heading(pages,req,source):
    corpus=pages(['型号：LOCAL-MODEL\n1、典型重复性：0.01mg\n2、'+source+'\n3、其他参数'])
    assert named.named_property_candidates(req,corpus[0],all_pages=corpus)
