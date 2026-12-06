from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from project_sections import quote_data
from project_sections import requirement_prefix


def test_source_star_and_number_survive_without_swallowing_first_quantity():
    devices=[{'seq':1,'name':'设备','params':[{'n':1,'star':True,'text':'7英寸以上触摸屏'},
                                             {'n':'4.2','star':False,'text':'量程：0～10mL'}]}]
    rows,_,mapping=quote_data(devices,{}, {},{}, {'quote_placeholder':'____'},return_mapping=True)
    assert rows[0][4]=='★1 7英寸以上触摸屏'
    assert rows[1][4]=='4.2 量程：0～10mL'
    assert mapping[0]['display_req_text']=='7英寸以上触摸屏'
    assert mapping[0]['span']==[0,len('7英寸以上触摸屏')]


def test_parent_star_is_visible_once_and_child_explicit_star_survives():
    group={'group_kind':'parameter_parent','number_raw':'7、','star':True,
           'raw_text':'★7、精度：','first_child':True}
    parameter={'n':'7.1','star':True,'child_explicit_star':False,'group_path':[group]}
    assert requirement_prefix(parameter)=='★7、精度：7.1 '
    group['first_child']=False
    assert requirement_prefix(parameter)=='7.1 '
    parameter['child_explicit_star']=True
    assert requirement_prefix(parameter)=='★7.1 '
    assert requirement_prefix(parameter,1)==''


def test_configuration_display_retains_full_group_in_metadata():
    parameter={'n':2,'star':False,'group_path':[{'group_kind':'configuration',
        'number_raw':'','raw_text':'配制清单：','first_child':False}]}
    assert requirement_prefix(parameter)=='配置2 '
    assert parameter['group_path'][0]['raw_text']=='配制清单：'


def test_internal_child_number_is_not_printed_as_an_official_number():
    parameter={'n':'8.1','star':True,'child_explicit_star':False,'child_explicit_number':False,
               'child_number_raw':'','group_path':[{'group_kind':'parameter_parent','number_raw':'8、',
                    'raw_text':'★8、分辨率：','star':True,'first_child':True}]}
    assert requirement_prefix(parameter)=='★8、分辨率： '
    parameter['group_path'][0]['first_child']=False
    assert requirement_prefix(parameter)==''
