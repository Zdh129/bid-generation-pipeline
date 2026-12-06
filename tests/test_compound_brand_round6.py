from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from prepare_generation_inputs import _brand_model


def corpus(text,review=False):
    return {'seq':16,'file':'confirmation.pdf','source_file':'eq16/confirmation.pdf',
        'source_sha256':'a'*64,'kind':'confirm','page_texts':[{'page':1,'text':text,
            'source':'recognition_import','state':'recognition_imported','needs_review':review,
            'verification_status':'auto_passed'}]}


def test_brand_origin_pair_does_not_append_origin_to_brand():
    result=_brand_model(16,[corpus('2、品牌/产地：可睦电子（KEM）/日本产')])
    assert result['brand']=='可睦电子（KEM）'
    source=result['brand_candidates'][0]['sources'][0]
    assert source['origin_value']=='日本产' and source['page']==1
    assert source['field_mapping']=='explicit_brand_origin_pair'


def test_unknown_order_extra_components_unreviewed_and_conflict_stay_pending():
    for text in ['产地/品牌：日本产/KEM','品牌/型号/产地：KEM/AT-710B/日本产',
                 '品牌/产地：A/B/日本产']:
        assert _brand_model(16,[corpus(text)])['brand']=='【待确认】'
    assert _brand_model(16,[corpus('品牌/产地：KEM/日本产',True)])['brand']=='【待确认】'
    records=[corpus('品牌/产地：KEM/日本产'),corpus('设备品牌：另一厂商')]
    assert _brand_model(16,records)['brand']=='【待确认】'
