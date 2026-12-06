"""Regression: proofless API rows cannot promise an example-only source."""
from pathlib import Path
from copy import deepcopy
import sys,pytest
R=Path(__file__).resolve().parents[1];sys.path[:0]=[str(R/'tests'),str(R/'tools')]
from test_sourceclaim_freeze_independent_round10 import freeze_case as original_fixture,freeze
from test_feature_binding_independent_round11 import rewrite_case
import bid_pipeline,judge_deviations

def test_R20_generic_fallback_must_not_freeze_fabricated_positive_over_explicit_sample_parent(tmp_path):
 assert Path(bid_pipeline.__file__).resolve()==(R/'tools/bid_pipeline.py').resolve()
 assert Path(judge_deviations.__file__).resolve()==(R/'tools/judge_deviations.py').resolve()
 c=original_fixture.__wrapped__(tmp_path);body='配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。';req=body.replace('30段','≥30段')
 raw='本页参数均为样例：\n投标型号：MODEL-LOCAL\n5、'+body+'\n6、其他参数：明确'
 rewrite_case(c,req,raw,expected_verdict='无证据待确认');assert not c['judgement'].get('verified_source_claim')
 fake=deepcopy(c['judgement']);fake.update(verdict='无偏离',offered_text=req,offered_source_text=body,source_conflict=False,needs_project_confirmation=False)
 with pytest.raises(ValueError):freeze(c,fake)
