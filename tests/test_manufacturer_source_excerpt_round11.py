"""Source excerpts illustrate manufacturer material, without a supply assertion."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_illustrations import (IllustrationError, load_source_illustrations,
    require_full_source_attached, cache_source_illustration, source_illustration_caption)
from test_source_illustrations import example, sha


def set_review(example, update):
    row = example['project']['source_illustrations'][0]
    path = Path(row['review']['path'])
    data = json.loads(path.read_text())
    update(data['checked_assets'][0])
    path.write_text(json.dumps(data)); row['review']['sha256'] = sha(path)


def excerpt(example):
    row = example['project']['source_illustrations'][0]
    row.update(role='manufacturer_source_excerpt', caption='厂家资料局部示意（完整原页另附）')
    set_review(example, lambda checked: checked.update(
        role='manufacturer_source_excerpt', source_region_illustration_only=True,
        not_used_as_configuration_or_parameter_evidence=True, equipment_photo_only=False))
    return row


def test_excerpt_role_accepts_series_material_without_claiming_equipment_photo(example):
    row = excerpt(example)
    item = load_source_illustrations(**example)[27][0]
    assert source_illustration_caption(item) == '厂家资料局部示意（完整原页另附）'
    with pytest.raises(IllustrationError, match='尚未实际附入'):
        require_full_source_attached(item, set())
    require_full_source_attached(item, {(row['source_file'], 1)})
    image, record = cache_source_illustration(item, example['workspace_root'] / 'cache')
    assert sha(image) == row['image_sha256']
    assert record['asset_kind'] == 'source_illustration'
    assert 'offered_text' not in item and 'configuration' not in item


@pytest.mark.parametrize('flag', ['source_region_illustration_only',
    'not_used_as_configuration_or_parameter_evidence', 'full_original_and_region_actually_viewed'])
@pytest.mark.parametrize('bad', [None, False, 1])
def test_excerpt_requires_three_strict_true_review_purposes(example, flag, bad):
    excerpt(example)
    set_review(example, lambda checked: checked.update({flag: bad}))
    with pytest.raises(IllustrationError, match='独立复核定义不一致'):
        load_source_illustrations(**example)


def test_original_photo_review_cannot_approve_a_new_excerpt_role(example):
    row = example['project']['source_illustrations'][0]
    row.update(role='manufacturer_source_excerpt', caption='厂家资料局部示意（完整原页另附）')
    with pytest.raises(IllustrationError, match='独立复核定义不一致'):
        load_source_illustrations(**example)


def test_excerpt_approval_cannot_be_relabelled_as_equipment_photo(example):
    row = excerpt(example)
    row['role'] = 'equipment_photo'
    set_review(example, lambda checked: checked.update(equipment_photo_only=True))
    with pytest.raises(IllustrationError, match='独立复核定义不一致'):
        load_source_illustrations(**example)


@pytest.mark.parametrize('caption', [None, '设备实物照片', '本机标配及全部技术参数',
    '资料局部示意（完整原页另附）'])
def test_excerpt_rejects_free_or_stronger_caption_claims(example, caption):
    row = excerpt(example); row['caption'] = caption
    with pytest.raises(IllustrationError, match='固定用途题注'):
        load_source_illustrations(**example)


def test_only_known_roles_are_accepted_and_caption_renderer_ignores_free_strings(example):
    row = excerpt(example)
    row['caption'] = 'untrusted supply assertion'
    assert source_illustration_caption(row) == '厂家资料局部示意（完整原页另附）'
    row['role'] = 'exact_model_confirmed'
    with pytest.raises(IllustrationError):
        load_source_illustrations(**example)
    with pytest.raises(IllustrationError):
        source_illustration_caption(row)


def test_excerpt_still_requires_the_original_full_physical_page(example):
    excerpt(example); example['selected_pages'] = {}
    with pytest.raises(IllustrationError, match='完整原物理页未被选入'):
        load_source_illustrations(**example)


@pytest.mark.parametrize('key', ['offered_text', 'configuration', 'technical_parameters'])
def test_illustration_rows_cannot_import_parameter_or_supply_text(example, key):
    row = excerpt(example); row[key] = 'fixture claim must never enter source judgements'
    with pytest.raises(IllustrationError, match='字段缺失或含未允许'):
        load_source_illustrations(**example)


def test_existing_equipment_photo_role_keeps_its_original_contract(example):
    item = load_source_illustrations(**example)[27][0]
    assert source_illustration_caption(item) == '资料局部示意（完整原页另附）'
    set_review(example, lambda checked: checked.update(equipment_photo_only=False,
        source_region_illustration_only=True, not_used_as_configuration_or_parameter_evidence=True))
    with pytest.raises(IllustrationError, match='独立复核定义不一致'):
        load_source_illustrations(**example)
