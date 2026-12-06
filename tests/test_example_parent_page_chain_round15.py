"""An explicit example scope cannot disappear at a physical page boundary."""
import pytest
from test_named_properties_independent_round13 import pages
from technical_response import link_adjacent_source_pages
from judge_deviations import judge_one


def decide(req,source):
    return judge_one({'id':'example-chain','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':req},
        link_adjacent_source_pages(source,91),[])


@pytest.mark.parametrize('parent',['示例参数：','样例数据：','以下参数均为示例：'])
def test_lcd_or_configuration_chain_does_not_reset_explicit_example_parent(pages,parent):
    req='仪表IP54；具备开机自检；采用大于4英寸段码LCD显示屏，方便观测；'
    source=pages([parent+'\n12、仪表IP54；具备开机自检；采用大于4英寸段码LCD',
                  '显示屏，方便观测；'])
    assert decide(req,source)['verdict'] not in {'无偏离','正偏离'}
    configuration=pages([parent+'\n12.主要配置清单：\n12.1 电源线1根。','12.2 主机1台。'])
    assert decide('主机1台',configuration)['verdict'] not in {'无偏离','正偏离'}


def test_prose_about_example_data_is_not_a_parent_exclusion(pages):
    req='仪表IP54；具备开机自检；采用大于4英寸段码LCD显示屏，方便观测；'
    source=pages(['支持导出样例数据\n12、仪表IP54；具备开机自检；采用大于4英寸段码LCD',
                  '显示屏，方便观测；'])
    assert decide(req,source)['verdict']=='无偏离'
