"""A source request typo cannot alter values or leak into a derived response."""
from copy import deepcopy
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools")]
from test_feature_binding_independent_round11 import local_pages
from test_sourceclaim_freeze_independent_round10 import freeze_case, freeze
from test_feature_binding_independent_round11 import rewrite_case
from supported_normalization import normalization_candidates, normalization_receipt, replay_normalization


def test_only_terminal_duplicate_chinese_full_stop_is_formatted_and_replayed(local_pages):
    req = '典型稳定时间：≤2s。。'
    page = local_pages.page('型号：M-TEST\n1、典型稳定时间：2s\n2、其它参数：明确')
    candidate = normalization_candidates(req, page)[0]
    proof = normalization_receipt(candidate)
    assert req == '典型稳定时间：≤2s。。'
    assert candidate['text'] == '典型稳定时间：≤2s。'
    assert proof['raw_quote'] == '典型稳定时间：2s'
    assert proof['response_punctuation_projection']['before'] == req
    assert proof['semantic_graph']['source_value_literal'] == proof['semantic_graph']['target_value_literal'] == '2'
    assert replay_normalization(req, [page], proof, candidate['text'])
    altered = deepcopy(proof)
    altered['response_punctuation_projection']['before'] = '典型稳定时间：≤3s。。'
    assert not replay_normalization(req, [page], altered, candidate['text'])


def test_real_freeze_keeps_the_official_typo_and_exact_source_value_separately(freeze_case):
    req = '典型稳定时间：≤2s。。'
    rewrite_case(freeze_case, req, '设备型号：M-TEST\n1、典型稳定时间：2s\n2、其它参数：明确')
    clause = freeze(freeze_case)['clauses'][0]
    assert clause['text'] == req
    assert clause['effective']['offered_text'] == '典型稳定时间：≤2s。'
    assert clause['effective']['offered_source_text'] == '典型稳定时间：2s'
    assert clause['effective']['source_claim_replay']['protocol'] == 'local_source_claim_replay_v1'
