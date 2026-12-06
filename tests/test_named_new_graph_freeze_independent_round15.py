"""Final judge and real freeze of screen, furnace and native USB graphs."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import pytest

from test_named_properties_independent_round13 import pages,native
from test_named_usb_peer_independent_round15 import pdf_page,REQ as USB_REQ
from test_named_catalytic_independent_round15 import REQ as FURNACE_REQ,SOURCE as FURNACE
from judge_deviations import judge_one,load_corpus
from bid_pipeline import freeze_model


def save(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False))


@pytest.fixture
def real_named_case(tmp_path,pages,pdf_page):
    def make(kind):
        if kind=='usb':source_page=pdf_page();req=USB_REQ
        elif kind.startswith('screen'):
            size='8'if kind=='screen8'else'7'
            source_page=pages(['型号：LOCAL-MODEL\n9、普通参数\n10、'+size+'英寸中文彩色智能触摸屏\n11、其他参数'])[0]
            req='不低于7英寸中文彩色智能触摸屏'
        else:source_page=pages([native(FURNACE)])[0];req=FURNACE_REQ
        source=Path(source_page['source_path']);digest=hashlib.sha256(source.read_bytes()).hexdigest()
        root=tmp_path/('freeze-'+kind);work=root/'work';package=root/'package';package.mkdir(parents=True)
        (package/'official.pdf').write_bytes(source.read_bytes());sources=[{'file':'official.pdf','page':1,'source_sha256':digest}]
        param={'id':'named-new','device_seq':91,'device':'测试设备','param_n':1,'index':1,'text':req,'star':False,'sources':sources,'needs_review':False}
        save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'source_file':source_page['source_file'],
            'path':str(source),'source_sha256':digest,'kind':'confirm','page_texts':[{k:source_page[k]for k in ['page','text','source','verification_status','needs_review']}]})
        save(work/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}})
        save(work/'devices.json',[{'seq':91,'name':'测试设备','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
        save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'LOCAL-MODEL'}})
        row=judge_one(param,load_corpus(work/'att_corpus')[91],[])
        def freeze(value):
            save(work/'deviation_judgements.json',{'judgements':[value]})
            return freeze_model(root,work,{'package_root':str(package),'attachments_dir':str(package)},
                {'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='d'*64)
        return row,freeze,source
    return make


@pytest.mark.parametrize('kind',['screen','screen8','furnace','usb'])
def test_new_complete_graphs_pass_final_judge_and_real_freeze(real_named_case,kind):
    row,freeze,source=real_named_case(kind)
    assert row['verdict']in {'无偏离','正偏离'}and row['verified_source_claim']['protocol']=='named_source_property_v1'
    effective=freeze(row)['clauses'][0]['effective'];proof=effective['verified_source_claim']
    assert effective['verdict']=='无偏离'
    assert proof['protocol']=='named_source_property_v1'
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert effective['offered_source_text']==proof['raw_quote']
    if kind=='furnace':assert '较低温度下'in effective['offered_text']and'较低温度下'in proof['raw_quote']
    elif kind.startswith('screen'):
        size='8'if kind=='screen8'else'7'
        assert effective['offered_text'].startswith(size+'英寸')
        assert proof['typed_numeric_entailment']['source_value']==size
    else:assert proof['parent_scope_disambiguations'][0]['does_not_make_accessories_standard_or_supplied']is True


@pytest.mark.parametrize('kind',['screen','furnace','usb'])
@pytest.mark.parametrize('part',['scope_or_count','source_parent','body'])
def test_all_mounted_numerical_condition_or_peer_scope_forgeries_are_rejected(real_named_case,kind,part):
    original,freeze,source=real_named_case(kind);row=deepcopy(original);proof=deepcopy(row['verified_source_claim'])
    if part=='source_parent':proof['parent_context']['text']='示例参数：'
    elif part=='body':row['offered_text']='外部API宣称全部满足'
    elif kind=='screen':proof['typed_numeric_entailment']['source_value']='8'
    elif kind=='furnace':proof['condition_semantics']=[];proof['all_source_conditions_retained']=[]
    else:proof['parent_scope_disambiguations'][0]['all_original_optional_items'].pop()
    row['verified_source_claim']=deepcopy(proof)
    for e in row['evidence']+row['offered_components']:
        if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof)
    row['source_claim_replay']={'approved':True,'provider':'API'}
    with pytest.raises(ValueError):freeze(row)


def test_already_supported_simple_furnace_is_not_rewritten_by_pending_only_named_fallback(pages):
    corpus=pages([native(FURNACE_REQ+'。')]);param={'id':'old-positive','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':FURNACE_REQ}
    before=judge_one(param,corpus,[],allow_named_properties=False);after=judge_one(param,corpus,[])
    assert before['verdict']in {'无偏离','正偏离'}
    for key in ['verdict','offered_text','offered_source_text','verified_source_claim']:assert before.get(key)==after.get(key)


@pytest.mark.parametrize('source',['6.9英寸中文彩色智能触摸屏','7cm中文彩色智能触摸屏','7英寸中文彩色智能显示屏'])
def test_screen_floor_and_all_attributes_remain_required_through_final_legacy_fallback(pages,source):
    corpus=pages([native(source)]);param={'id':'screen-final-negative','device_seq':91,'device':'仪器',
        'param_n':1,'star':False,'text':'不低于7英寸中文彩色智能触摸屏'}
    assert judge_one(param,corpus,[])['verdict']not in {'无偏离','正偏离'}
