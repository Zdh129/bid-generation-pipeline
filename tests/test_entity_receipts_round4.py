# 企业标识与账号均为虚构测试值，仅检验标签、归属及冲突关系。
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from entity_source_bridge import extract_profile


def record(text,review=False):
    return {'role':'bidder_attachment','source_file':'proof.pdf','path':'/tmp/proof.pdf',
        'source_sha256':'a'*64,'pages':[{'page':2,'text':text,'source':'text_layer',
            'needs_review':review,'verification_status':'auto_passed'}]}


def test_certificate_identifier_and_payer_account_have_explicit_owner():
    text='兹证明\n甲公司\n统一社会信用代码:TEST00000000000001\n付款人全称：甲公司\n付款人账号：000000000000000001\n付款人开户银行：000000000000\n收款国库：乙国库'
    p=extract_profile([record(text)],'甲公司',Path('/tmp'))['entity_profile']
    assert p['business_license_number']['value']=='TEST00000000000001'
    assert p['bank_account']['value']=='000000000000000001'
    assert p['bank_account']['sources'][0]['page']==2
    assert 'bank_name' not in p


def test_other_party_same_page_and_unverified_source_are_not_borrowed():
    for text in [
        '甲公司\n兹证明\n乙公司\n统一社会信用代码:TEST00000000000001\n付款人全称：乙公司\n付款人账号：1234567890',
        '付款人全称：甲公司\n收款人账号：1234567890\n付款人开户银行：000000000000',
        '付款人全称：甲公司\n付款人全称：乙公司\n付款人账号：1234567890',
    ]:assert extract_profile([record(text)],'甲公司',Path('/tmp'))['entity_profile']=={}
    text='付款人全称：甲公司\n付款人账号：1234567890'
    assert extract_profile([record(text,review=True)],'甲公司',Path('/tmp'))['entity_profile']=={}


def test_conflicting_accounts_stay_pending_and_keep_both_sources():
    text='付款人全称：甲公司\n付款人账号：1234567890\n付款人全称：甲公司\n付款人账号：1234567891'
    p=extract_profile([record(text)],'甲公司',Path('/tmp'))
    assert 'bank_account' not in p['entity_profile']
    assert p['conflicts'][0]['field']=='bank_account'
    assert len(p['conflicts'][0]['candidates'])==2


def test_repeated_labels_in_same_owner_block_keep_all_conflicts():
    text='付款人全称：甲公司\n付款人账号：1234567890\n付款人账号：9876543210'
    p=extract_profile([record(text)],'甲公司',Path('/tmp'))
    assert 'bank_account' not in p['entity_profile']
    assert len(p['conflicts'][0]['candidates'])==2
    text='兹证明\n甲公司\n统一社会信用代码:TEST00000000000001\n兹证明\n甲公司\n统一社会信用代码:TEST00000000000002'
    p=extract_profile([record(text)],'甲公司',Path('/tmp'))
    assert 'business_license_number' not in p['entity_profile']
    assert len(p['conflicts'][0]['candidates'])==2
