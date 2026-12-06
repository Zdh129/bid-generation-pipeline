from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from entity_sections import signature_paragraphs
from project_sections import commercial_items


def test_commercial_override_keeps_project_values_and_configured_terminal_period():
    p={'delivery':'当前75日内交货','warranty':'当前验收后3年',
       'commercial_items':[['交货期','旧项目60日。','无偏离'],['质保期','旧项目2年。','无偏离']]}
    rows=commercial_items(p)
    assert rows[0][1]=='当前75日内交货。' and rows[1][1]=='当前验收后3年。'
    p['commercial_items'][0][1]='旧项目60日'
    assert commercial_items(p)[0][1]=='当前75日内交货'


def test_signature_label_changes_only_the_label_and_is_bounded():
    p={'bidder_name':'甲投标人','entity_profile':{},'signature_placeholder':'____________'}
    old=signature_paragraphs(p,'2026-11-03')
    new=signature_paragraphs(p,'2026-11-03',bidder_label='投标人')
    assert old[1:]==new[1:] and new[0]=='投标人：甲投标人（盖单位公章）'
    with pytest.raises(ValueError):signature_paragraphs(p,bidder_label='任意文字')
