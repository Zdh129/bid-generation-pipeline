# 企业标识与账号均为虚构测试值，仅检验标签、归属及冲突关系。
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from entity_source_bridge import extract_profile


def record(text,review=False):
    return {'role':'bidder_attachment','source_file':'license.pdf','path':'/tmp/license.pdf',
        'source_sha256':'a'*64,'pages':[{'page':1,'text':text,'source':'recognition_import',
            'needs_review':review,'verification_status':'auto_passed'}]}


def test_license_explicit_labels_keep_owner_and_original_date_evidence():
    text='营业执照\n名称：甲公司\n类型：有限责任公司\n注册资本：3000万元整\n成立日期：1989年08月16日\n登记日期：2024年01月16日\n统一社会信用代码：TEST00000000000001\n经营范围：甲产品及乙服务。'
    p=extract_profile([record(text)],'甲公司',Path('/tmp'))['entity_profile']
    assert p['organization_type']['value']=='有限责任公司'
    assert p['registered_capital']['value']=='3000万元整'
    assert p['established_date']['value']=='1989年8月16日'
    assert '08月' in p['established_date']['sources'][0]['labelled_text']
    assert p['business_scope']['value']=='甲产品及乙服务。'


def test_foreign_or_multiple_owner_unverified_or_mere_reference_not_used():
    for text in ['营业执照\n名称：乙公司\n类型：有限责任公司',
                 '营业执照\n名称：甲公司\n名称：乙公司\n类型：有限责任公司',
                 '请后附营业执照\n名称：甲公司\n类型：有限责任公司']:
        assert extract_profile([record(text)],'甲公司',Path('/tmp'))['entity_profile']=={}
    assert extract_profile([record('营业执照\n名称：甲公司\n类型：有限责任公司',True)],'甲公司',Path('/tmp'))['entity_profile']=={}


def test_invalid_established_date_and_conflicting_capital_remain_missing():
    p=extract_profile([record('营业执照\n名称：甲公司\n成立日期：2025年02月30日\n注册资本：3000万元整\n注册资本：4000万元整')],'甲公司',Path('/tmp'))
    assert 'established_date' not in p['entity_profile']
    assert 'registered_capital' not in p['entity_profile']
    assert p['conflicts'][0]['field']=='registered_capital'
