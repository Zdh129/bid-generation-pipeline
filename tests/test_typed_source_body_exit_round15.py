"""A display-adapter failure cannot leave a typed positive claim bodyless."""
import pytest
import judge_deviations
from test_named_properties_independent_round13 import pages


@pytest.mark.parametrize('dropped_body',[None,''])
def test_closed_source_keeps_pending_when_public_body_is_dropped(pages,monkeypatch,dropped_body):
    req='不低于7英寸中文彩色智能触摸屏'
    corpus=pages(['型号：LOCAL-MODEL\n1、7英寸中文彩色智能触摸屏\n2、其他参数'])
    parameter={'id':'typed-exit','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':req}
    good=judge_deviations.judge_one(parameter,corpus,[])
    assert good['verdict']=='无偏离' and good['offered_text']=='7英寸中文彩色智能触摸屏'
    monkeypatch.setattr(judge_deviations,'format_source_response',
        lambda requirement,actual:(dropped_body,{'applied':False,'reason':'display adapter failure'}))
    broken=judge_deviations.judge_one(parameter,corpus,[])
    assert broken['verdict']=='无证据待确认' and broken['needs_project_confirmation'] is True
    assert not broken.get('verified_source_claim')
    assert broken.get('offered_text')!=req
    assert any(e.get('verified_source_claim',{}).get('rule')=='touchscreen_size_language_color_and_input'
               and e.get('snippet')=='7英寸中文彩色智能触摸屏' for e in broken['evidence'])
