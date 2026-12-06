"""Independent native three-column configuration and exact model/count binding."""
from copy import deepcopy
import hashlib
import importlib.util
from pathlib import Path
import sys
import pymupdf
import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from source_claims import attest_source_page
import source_table_configuration as table

REQS=['主机1台','5V卤素灯1个','标准滤光片1个','10mm比色皿及5mm比色皿各1个']


@pytest.fixture
def manufacturer(tmp_path):
    counter=0
    def create(model='MODEL-A',title=None,package_model=None,main_count='1',lamp='5V卤钨灯',
               prefix='',header='数量',extra=None,omit_five=False):
        nonlocal counter
        counter+=1;path=tmp_path/f'configuration-{counter}.pdf'
        title=model if title is None else title;package_model=model if package_model is None else package_model
        rows=[['订货号','品名和描述',header],['CODE-A',package_model+'全自动色度仪','1'],
            ['配置：','主机',main_count],['',lamp,'1'],['','CIE标准滤光片','1']]
        if not omit_five:rows.append(['','W600/OG/5mm常温比色皿','1'])
        rows.extend([['','W600/OG/10mm常温比色皿','1'],['','W600/OG/50mm常温比色皿','1'],['','电源线4根（多种插头）','工']])
        rows.extend(extra or [])
        with pymupdf.open()as pdf:
            first=pdf.new_page(width=750,height=1000)
            first.insert_text((50,40),prefix+'\n技术参数确认函\n3、投标型号：'+model,fontname='china-s',fontsize=10)
            second=pdf.new_page(width=750,height=1000);second.insert_text((50,65),'5、'+title+'配置：',fontname='china-s',fontsize=10)
            columns=[50,170,620,680];y=100;height=30
            for x in columns:second.draw_line((x,y),(x,y+len(rows)*height))
            for r in range(len(rows)+1):second.draw_line((columns[0],y+r*height),(columns[-1],y+r*height))
            for r,row in enumerate(rows):
                for c,cell in enumerate(row):
                    if cell:second.insert_text((columns[c]+4,y+r*height+19),cell,fontname='china-s',fontsize=10)
            pdf.save(path)
        with pymupdf.open(path)as pdf:raw1=pdf[0].get_text()
        raw2='5、'+title+'配置：\n订货号\t品名和描述\t'+header+'\n'+package_model+'全自动色度仪\t1\n'
        raw2+='\n'.join(row[1]+'\t'+row[2]for row in rows[2:])
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        return [attest_source_page({'file':path.name,'source_file':path.name,'source_path':str(path),
            'source_sha256':digest,'device_seq':91,'kind':'confirm','page':index+1,'text':raw,
            'source':'recognition_import','verification_status':'auto_passed','needs_review':False})for index,raw in enumerate([raw1,raw2])]
    return create


@pytest.mark.parametrize('req',REQS)
def test_native_quantity_header_binds_exact_dimensionless_counts_with_no_quoted_classifier(manufacturer,req):
    pages=manufacturer();candidate=table.table_configuration_candidates(req,pages)[0];proof=table.table_configuration_receipt(candidate)
    assert proof['source_classifier']is None and proof['count_dimension']=='dimensionless_discrete_item_count'
    assert proof['model_binding']['source_model']=='MODEL-A'
    for atom in proof['inventory_AND_graph']:
        assert atom['source_count_raw']=='1'and atom['source_count']==1
        assert atom['source_classifier']is None and atom['classifier_is_grammar_not_source_quotation']is True
        assert len(atom['native_row']['cells'])==3
        assert pages[1]['text'][slice(*atom['source_row_binding']['span'])]==atom['source_row_binding']['raw_quote']
    assert table.replay_table_configuration(req,pages,proof,candidate['text'])
    if req==REQS[3]:
        assert len(proof['inventory_AND_graph'])==2
        assert 'W600/OG/10mm常温比色皿1个'in candidate['text']and'W600/OG/5mm常温比色皿1个'in candidate['text']
        assert '50mm'not in candidate['text']
    if req==REQS[1]:assert proof['inventory_AND_graph'][0]['source_name_raw']=='5V卤钨灯'


@pytest.mark.parametrize('suffix',['2','B','/2','.1','-X'])
def test_package_model_prefix_is_not_the_same_model_token(manufacturer,suffix):
    pages=manufacturer(package_model='MODEL-A'+suffix)
    assert not table.table_configuration_candidates('主机1台',pages)


@pytest.mark.parametrize('count',['工','0','-1','1.0','1台','True'])
def test_invalid_or_non_integer_native_cell_does_not_borrow_one_from_package_or_description(manufacturer,count):
    assert not table.table_configuration_candidates('主机1台',manufacturer(main_count=count))


def test_missing_or_duplicate_required_row_does_not_borrow_a_similar_row(manufacturer):
    assert not table.table_configuration_candidates(REQS[3],manufacturer(omit_five=True))
    assert not table.table_configuration_candidates(REQS[2],manufacturer(extra=[['','CIE标准滤光片','1']]))
    assert not table.table_configuration_candidates('主机2台',manufacturer())
    assert not table.table_configuration_candidates('5V卤钨灯1个',manufacturer(lamp='5V卤素灯'))
    assert not table.table_configuration_candidates('6V卤素灯1个',manufacturer())


@pytest.mark.parametrize('prefix',['可选配置：','以下均不提供：','招标参数：','典型数据：','示例参数：','样例数据：','样品条件：指定样品'])
def test_original_native_parent_role_cannot_be_overridden_by_leaf_config_title(manufacturer,prefix):
    assert not table.table_configuration_candidates('主机1台',manufacturer(prefix=prefix))


def test_wrong_title_or_quantity_header_cannot_issue_configuration(manufacturer):
    assert not table.table_configuration_candidates('主机1台',manufacturer(title='MODEL-B'))
    assert not table.table_configuration_candidates('主机1台',manufacturer(header='价格'))


def test_json_identity_or_all_mounted_cell_receipts_cannot_self_approve(manufacturer):
    pages=manufacturer();candidate=table.table_configuration_candidates(REQS[3],pages)[0];proof=table.table_configuration_receipt(candidate)
    altered=[dict(pages[0]),dict(pages[1],source_column='offered',approved=True)]
    assert not table.table_configuration_candidates(REQS[3],altered)
    bare=[dict(p,_local_source_page_receipt=str(p['_local_source_page_receipt']))for p in pages]
    assert not table.table_configuration_candidates(REQS[3],bare)
    assert table.table_configuration_receipt(dict(candidate,_verified_source_table_configuration_receipt=str(candidate['_verified_source_table_configuration_receipt'])))is None
    for field in ['source_name_raw','source_count_raw','source_classifier','public_classifier','native_row']:
        fake=deepcopy(proof)
        if field=='native_row':fake['inventory_AND_graph'][0][field]['cells'][1]['bbox_pt'][0]+=1
        else:fake['inventory_AND_graph'][0][field]='伪造'
        assert not table.replay_table_configuration(REQS[3],pages,fake,candidate['text'])
    for invalid_type in [True,1.0]:
        fake=deepcopy(proof);fake['inventory_AND_graph'][0]['source_count']=invalid_type
        assert not table.replay_table_configuration(REQS[3],pages,fake,candidate['text'])
    source=Path(pages[0]['source_path']);source.write_bytes(source.read_bytes()+b'\nchanged original')
    assert not table.table_configuration_candidates(REQS[3],pages)
