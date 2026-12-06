"""Native grid and dimensionless inventory count boundaries."""
from copy import deepcopy
import hashlib
from pathlib import Path
import pytest
import pymupdf
from source_claims import attest_source_page
from source_table_configuration import (table_configuration_candidates,
    table_configuration_receipt,replay_table_configuration)

HEADER=['订货号','品名和描述','数量']
LEAVES=[['配置：','主机','1'],['','外部电源','1'],['','5V卤钨灯','1'],
 ['','CIE标准滤光片','1'],['','W600/OG/5mm常温比色皿','1'],
 ['','W600/OG/10mm常温比色皿','1'],['','W600/OG/50mm常温比色皿','1'],
 ['','电源线4根（英国、欧洲、美国、中国）','工']]
REQUESTS=['主机1台','5V卤素灯1个','标准滤光片1个','10mm比色皿及5mm比色皿各1个']


@pytest.fixture
def native_table(tmp_path):
    counter=0
    def build(*,leaves=None,header=None,prefix1='',prefix2='',model1='PFXi-195/1',model2='PFXi-195/1',
              trusted=True,reviewed_model=None,kind='confirm',package_model=None):
        nonlocal counter
        counter+=1;path=tmp_path/f'native-table-{counter}.pdf'
        leaf=deepcopy(LEAVES if leaves is None else leaves);head=HEADER if header is None else header
        rows=[list(head),['1371951',(package_model or model2)+'全自动色度仪','1']]+leaf
        p1=prefix1+'技术参数确认函\n1、设备名称：全自动色度仪\n2、投标型号：'+model1
        title='5、'+model2+'配置：'
        p2=prefix2+title+'\n'+'\t'.join(head)+'\n'+'\t'.join(rows[1])+'\n配置：\n'
        p2+='\n'.join(name+'\t'+count for _,name,count in leaf)
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=620,height=820);page.insert_text((40,40),p1,fontname='china-s',fontsize=10)
            page=pdf.new_page(width=620,height=820);page.insert_text((40,30),prefix2+title,fontname='china-s',fontsize=10)
            top=70+len(prefix2.splitlines())*14;xs=[40,130,540,590]
            for index in range(len(rows)+1):page.draw_line((xs[0],top+index*26),(xs[-1],top+index*26))
            for x in xs:page.draw_line((x,top),(x,top+len(rows)*26))
            for i,row in enumerate(rows):
                for col,text in enumerate(row):
                    page.insert_text((xs[col]+5,top+i*26+17),text,fontname='china-s',fontsize=9)
            pdf.save(path)
        digest=hashlib.sha256(path.read_bytes()).hexdigest();pages=[]
        if reviewed_model is not None:p1=p1.replace(model1,reviewed_model)
        for number,text in enumerate((p1,p2),1):
            p={'file':path.name,'source_file':'device91/'+path.name,'source_path':str(path),
              'source_sha256':digest,'page':number,'kind':kind,'device_seq':91,'text':text,
              'source':'recognition_import','verification_status':'auto_passed','needs_review':False}
            pages.append(attest_source_page(p) if trusted else dict(p,approved=True))
        return pages
    return build


@pytest.mark.parametrize('req',REQUESTS)
def test_real_native_count_and_classifier_provenance(native_table,req):
    pages=native_table();candidates=table_configuration_candidates(req,pages)
    assert len(candidates)==1
    c=candidates[0];p=table_configuration_receipt(c)
    assert p['count_dimension']=='dimensionless_discrete_item_count' and p['source_classifier'] is None
    assert p['model_binding']['source_model']=='PFXi-195/1'
    assert p['native_table']['quantity_column_index']==2
    assert pages[1]['text'][slice(*p['source_span'])]==p['raw_quote']
    for item in p['inventory_AND_graph']:
        assert item['source_count_raw']=='1' and item['source_count']==1
        assert item['source_classifier'] is None and item['classifier_is_grammar_not_source_quotation']
        part=item['source_row_binding']
        assert pages[1]['text'][slice(*part['span'])]==part['raw_quote']
        assert item['native_row']['cells'][2]['text']=='1'
    assert replay_table_configuration(req,pages,p,c['text'])
    if '比色皿' in req:
        assert c['text']=='W600/OG/10mm常温比色皿1个；W600/OG/5mm常温比色皿1个'
        assert len(p['inventory_AND_graph'])==2 and '50mm' not in c['text']
    elif '卤素' in req:
        atom=p['inventory_AND_graph'][0]
        assert atom['source_name_raw']=='5V卤钨灯'
        assert atom['term_authority']['direction']=='tungsten_halogen_lamp is_a halogen_lamp'
        assert c['text']==req
    else:assert c['text']==req


@pytest.mark.parametrize('count',['工','','0','0.5','1-2','一','1套','2'])
def test_only_current_native_quantity_cell_supplies_count(native_table,count):
    leaves=deepcopy(LEAVES);leaves[0][2]=count
    assert not table_configuration_candidates('主机1台',native_table(leaves=leaves))


@pytest.mark.parametrize('prefix',['可选配置：\n','以下配置均不供货：\n','本页仅供参考：\n',
 '配置要求：\n','招标参数：\n','典型配置：\n','样品条件：指定粉末\n','示例参数：\n','样例数据：\n'])
def test_parent_scope_remains_for_both_physical_pages(native_table,prefix):
    for kw in ({'prefix1':prefix},{'prefix2':prefix}):
        assert not table_configuration_candidates('主机1台',native_table(**kw))


@pytest.mark.parametrize('req',['主机1套','主机1台，且具有远程报警功能','5V氙灯1个','12V卤素灯1个',
 '标准滤光器1个','5mm比色皿及50mm比色皿各2个','10mm比色皿及10mm比色皿各1个',
 '10mm耐高温比色皿及5mm比色皿各1个'])
def test_full_request_and_all_atoms_are_required(native_table,req):
    assert not table_configuration_candidates(req,native_table())


def test_native_model_and_header_roles_are_not_json_overrides(native_table):
    for kw in [{'model2':'OTHER-1'},{'model1':'OTHER-1','reviewed_model':'PFXi-195/1'},
      {'header':['品名和描述','订货号','数量']},{'header':['订货号','品名和描述','要求数量']},
      {'kind':'brochure'},{'trusted':False}]:
        assert not table_configuration_candidates('主机1台',native_table(**kw))


@pytest.mark.parametrize('suffix',['2','B','/2','.1','-X'])
def test_full_package_model_token_cannot_be_a_shared_prefix(native_table,suffix):
    assert not table_configuration_candidates('主机1台',native_table(package_model='PFXi-195/1'+suffix))


def test_missing_or_duplicate_leaf_cannot_borrow_adjacent_or_package_counts(native_table):
    no_main=deepcopy(LEAVES[1:]);no_main[0][0]='配置：'
    assert not table_configuration_candidates('主机1台',native_table(leaves=no_main))
    duplicate=deepcopy(LEAVES);duplicate.insert(1,['','主机','2'])
    assert not table_configuration_candidates('主机1台',native_table(leaves=duplicate))
    no_ten=[r for r in deepcopy(LEAVES) if '10mm' not in r[1]]
    assert not table_configuration_candidates(REQUESTS[3],native_table(leaves=no_ten))


def test_no_serialized_or_edited_receipt_approves_grid_count_or_source(native_table):
    pages=native_table();req=REQUESTS[3];c=table_configuration_candidates(req,pages)[0];p=table_configuration_receipt(c)
    assert table_configuration_receipt(dict(c,_verified_source_table_configuration_receipt=str(c['_verified_source_table_configuration_receipt']))) is None
    assert table_configuration_receipt(dict(c,text='10mm比色皿及5mm比色皿各1个')) is None
    for change in [{'page':True},{'kind':'other'},{'device_seq':92},{'source_column':'required'},
      {'offered_column':True},{'_verified_offered_column_receipt':{}},
      {'_local_source_page_receipt':str(pages[1]['_local_source_page_receipt'])}]:
        altered=[pages[0],dict(pages[1],**change)]
        assert not table_configuration_candidates(req,altered)
        assert not replay_table_configuration(req,altered,p,c['text'])
    for key in ['inventory_AND_graph','source_span','parent_context','following_boundary',
      'model_binding','native_table','source_classifier','claimed_body','count_dimension']:
        changed=deepcopy(p);changed[key]={'approved':True,'forged':True}
        assert not replay_table_configuration(req,pages,changed,c['text']),key
    for invalid_count_type in (True,1.0):
        changed=deepcopy(p);changed['inventory_AND_graph'][0]['source_count']=invalid_count_type
        assert not replay_table_configuration(req,pages,changed,c['text'])
    path=Path(pages[0]['source_path']);path.write_bytes(path.read_bytes()+b'\nchanged original')
    assert table_configuration_receipt(c) is None
    assert not replay_table_configuration(req,pages,p,c['text'])


def test_local_page_model_and_device_identity_cannot_be_overridden(native_table):
    pages=native_table()
    assert not table_configuration_candidates({'device_seq':92,'text':'主机1台'},pages)
    assert not table_configuration_candidates('主机1台',[pages[0],pages[1],pages[1]])
    changed=deepcopy(pages);changed[1]['text']=changed[1]['text'].replace('主机\t1','主机\t2')
    assert not table_configuration_candidates('主机1台',changed)
