from pathlib import Path
import sys
import pytest
STAGE = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(STAGE))
from affirmative_closing import classify_affirmative_closing


@pytest.mark.parametrize('text', ['配备中空钢化玻璃窗，玻璃窗和门可加热。',
    '采用不锈钢外壳，具有耐腐蚀性能。', '具有独立观察窗，采用透明门体。'])
def test_complete_nonnumeric_independent_affirmative_object_and_effect(text):
    p = classify_affirmative_closing(text)
    assert p and p['no_fact_or_supply_approval_issued'] is True
    assert p['complete_original_text'] == text
    for clause in p['clauses_AND']:
        assert text[slice(*clause['relative_span'])] == clause['raw_clause']


@pytest.mark.parametrize('tail', ['后才可满足本条要求', '后可满足', '如果温度合适', '若开启加热',
    '在环境合适时', '仅作功能演示', '测试条件适用', '样品条件相同', '环境条件相同',
    '前述功能才能成立', '上述作用才可实现', '以上声明仅供参考', '选配', '未配备', '不提供',
    '无法提供', '没有供货', '无此配置', '可记录五年数据', '加热温度为30℃',
    '玻璃窗关闭便可加热', '玻璃窗关闭后便能加热'])
def test_conditions_backreferences_negation_optional_and_numbers_are_not_a_new_closing(tail):
    assert classify_affirmative_closing('配备中空钢化玻璃窗，' + tail) is None


@pytest.mark.parametrize('text', ['配备该保护装置', '采用其配套附件', '配备这些附件', '具有相应功能',
    '配备对应附件', '采用此类材料', '具有相关保护功能',
    '配备支持该功能的附件', '配备中空钢化玻璃窗，具有支持该功能的装置',
    '配备中空钢化玻璃窗，支持该功能的玻璃窗可加热',
    '配备中空钢化玻璃窗，该玻璃窗可加热', '配备中空钢化玻璃窗，其玻璃窗可加热',
    '配备中空钢化玻璃窗，这些门可加热', '配备中空钢化玻璃窗，相应装置可加热'])
def test_parsed_unresolved_deictic_object_or_subject_is_not_independent(text):
    assert classify_affirmative_closing(text) is None
