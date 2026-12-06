"""Independent descriptive display, preserved legal title and field isolation."""
from copy import deepcopy
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import pytest

from performance_descriptions import compose_contract_equipment_summary
from entity_sections import _performance_values,PENDING


def observation():
    return {'kind':'model_then_manufacturer','cells':{'产品名称':'源设备','规格型号':'Source-M1',
        '生产厂家':'源厂家','数量':'1.00','单位':'套'}}


def record():
    desc=observation();title={'value':'原件合同标题','verification_status':'auto_passed','needs_review':False}
    return {'project_name':{'value':compose_contract_equipment_summary(title['value'],desc),
        'name_kind':'source_contract_title_with_equipment_summary','original_contract_title':title,
        'source_descriptor':desc,'verification_status':'auto_passed','needs_review':False},
        'invoice_number':'original-invoice','invoice_amount':'1200.01','invoice_total':'1200.01',
        'contract_amount':'1234.50','contract_date':'2024-06-17','client_name':'原买方'}


def test_only_project_description_changes_and_legal_original_title_and_all_other_fields_remain():
    r=record();before=deepcopy(r);values,missing=_performance_values(r)
    assert r==before and r['project_name']['original_contract_title']['value']=='原件合同标题'
    assert values==['原件合同标题（源设备，Source-M1，源厂家，1套）','original-invoice','1,200.01','1,200.01','1,234.50','2024-06-17','原买方']
    assert missing==[]


@pytest.mark.parametrize('location',['project_name','original_contract_title'])
@pytest.mark.parametrize('update',[{'needs_review':True},{'verification_status':'unverified'},
    {'verification_status':'rejected'},{'confidence':.3},{'value':None}])
def test_unapproved_original_title_or_top_description_is_never_filled_by_formatter(location,update):
    r=record();node=r['project_name']if location=='project_name'else r['project_name']['original_contract_title']
    node.update(update);values,missing=_performance_values(r)
    assert values[0]==PENDING and'project_name'in missing


@pytest.mark.parametrize('where,value',[
    ('model','Source-M2'),('count','2'),('name','另一设备'),('manufacturer','另一厂商'),('title','另一个合同')])
def test_changed_semantic_source_cells_cannot_hide_behind_an_unchanged_cached_description(where,value):
    r=record();cells=r['project_name']['source_descriptor']['cells']
    if where=='title':r['project_name']['original_contract_title']['value']=value
    else:cells[{'model':'规格型号','count':'数量','name':'产品名称','manufacturer':'生产厂家'}[where]]=value
    with pytest.raises(ValueError):_performance_values(r)


def test_source_count_is_exact_and_grammatical_classifier_is_explicitly_separate():
    d=observation();del d['cells']['单位'];d.update(source_classifier=None,public_classifier='台',quantity_basis='原数量栏1.00；无印刷量词，台只作语法')
    before=deepcopy(d);assert compose_contract_equipment_summary('合同',d)=='合同（源设备，Source-M1，源厂家，1台）'
    assert d==before and d['source_classifier']is None
    for value in ['1.01','1e0',True,1,1.0,'0','-1']:
        altered=deepcopy(d);altered['cells']['数量']=value
        with pytest.raises(ValueError):compose_contract_equipment_summary('合同',altered)


def test_first_four_distinct_categories_keep_source_order_extras_and_explicit_nonexhaustive_marker():
    names=['分析天平','超微量分析天平','台式PH计','全自动电位滴定仪','卡尔费休水份仪','电导率仪']
    d={'kind':'multiple_instrument_categories','instrument_names_in_source_order':[
        {'page':2 if i<3 else 3,'group_number':i+1,'raw_name':name}for i,name in enumerate(names)]}
    before=deepcopy(d);assert compose_contract_equipment_summary('原合同',d)=='原合同（分析天平、pH计、全自动电位滴定仪、卡尔费休水分仪等）'
    assert d==before and d['instrument_names_in_source_order'][1]['raw_name']=='超微量分析天平'
    for changed in [d['instrument_names_in_source_order'][::-1],
        [dict(d['instrument_names_in_source_order'][0],page=True)],
        [dict(d['instrument_names_in_source_order'][0],group_number=True)]]:
        with pytest.raises(ValueError):compose_contract_equipment_summary('原合同',dict(d,instrument_names_in_source_order=changed))


def test_orthographic_projection_never_rewrites_substrings_or_infers_acceptance():
    d={'kind':'multiple_instrument_categories','instrument_names_in_source_order':[
        {'page':1,'group_number':1,'raw_name':'PH计附件'},
        {'page':1,'group_number':2,'raw_name':'水份试剂'}]}
    result=compose_contract_equipment_summary('原买卖合同',d)
    assert result=='原买卖合同（PH计附件、水份试剂）'and'完成'not in result and'验收'not in result


def test_name_cannot_be_invented_when_the_source_only_has_a_model_or_ambiguous_project_label():
    d=observation();del d['cells']['产品名称']
    for name in [None,{'label':'项目简介','value':'推测设备'},{'label':'项目名称','value':None}]:
        d['official_project_name']=name
        with pytest.raises(ValueError):compose_contract_equipment_summary('原合同',d)
    d['official_project_name']={'label':'项目名称','value':'原封面明示设备名称'}
    assert compose_contract_equipment_summary('原合同',d).startswith('原合同（原封面明示设备名称，')
