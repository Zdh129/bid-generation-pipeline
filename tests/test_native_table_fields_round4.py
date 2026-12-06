from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from native_table_fields import explicit_product_fields
from prepare_generation_inputs import _brand_model


class Page:
    def __init__(self,values):
        self.text={};rows=[]
        for r,values_row in enumerate(values):
            cells=[]
            for c,text in enumerate(values_row):
                box=(c*100,r*30,(c+1)*100,(r+1)*30) if text is not None else None
                cells.append(box)
                if box:self.text[box]=text
            rows.append(SimpleNamespace(cells=cells))
        self.table=SimpleNamespace(rows=rows)
    def find_tables(self):return SimpleNamespace(tables=[self.table])
    def get_textbox(self,box):return self.text[tuple(box)]


def test_explicit_headers_preserve_native_model_punctuation():
    p=Page([['序号','货物名称','品牌','型号','技术参数'],['1','空气发生器','甲牌','PLL-151BF','真实参数'],['2',None,None,None,'后续参数']])
    rows=explicit_product_fields(p,kind='confirm')
    assert rows[0]['fields']['model']['value']=='PLL-151BF'
    assert rows[0]['fields']['brand']['header_bbox']==[200,0,300,30]
    assert rows[0]['product_row']==1


def test_family_accessory_and_partial_tables_do_not_choose_product():
    for values in [
        [['货物名称','品牌','型号'],['甲设备','甲牌','X1'],['乙设备','乙牌','X2']],
        [['附件名称','品牌','型号'],['夹具','甲牌','X1']],
        [['货物名称','品牌','型号'],['甲设备','甲牌',None]],
        [['货物名称','品牌','型号'],['甲设备','待确认','X1']],
    ]:assert explicit_product_fields(Page(values),kind='confirm')==[]
    assert explicit_product_fields(Page([['货物名称','品牌','型号'],['甲设备','甲牌','X1']]),kind='brochure')==[]


def corpus(table,*,review=False):
    return [{'seq':4,'file':'confirmation.pdf','source_file':'eq4/confirmation.pdf','source_sha256':'a'*64,
        'kind':'confirm','page_texts':[{'page':1,'text':'','source':'text_layer',
            'verification_status':'auto_passed','needs_review':review,'state':'text_layer',
            'explicit_product_fields':table}]}]


def test_table_cells_are_evidence_and_review_state_is_not_promoted():
    table=explicit_product_fields(Page([['货物名称','品牌','型号'],['甲设备','甲牌','X1.2-AB']]),kind='confirm')
    result=_brand_model(4,corpus(table))
    assert result['brand']=='甲牌' and result['model']=='X1.2-AB'
    evidence=result['model_candidates'][0]['sources'][0]
    assert evidence['field_cell']['value_bbox']==[200,30,300,60]
    assert evidence['source_sha256']=='a'*64 and evidence['page']==1
    result=_brand_model(4,corpus(table,review=True))
    assert result['brand']==result['model']=='【待确认】'


def test_conflicting_explicit_label_does_not_lose_to_table():
    table=explicit_product_fields(Page([['货物名称','品牌','型号'],['甲设备','甲牌','X1.2']]),kind='confirm')
    records=corpus(table);records[0]['page_texts'][0]['text']='设备型号：X12'
    result=_brand_model(4,records)
    assert result['model']=='【待确认】'
    assert len(result['model_candidates'])==2
