"""Independent role truthfulness, source retention and new crop-profile guards."""
from copy import deepcopy
import io
import json

from PIL import Image
import pytest

from test_source_illustrations_independent_round9 import sample, row, revise_review
from test_fullpage_pre_crop_round11 import source, full_canvas, recipe, region_for, encode, codec, pixels
import source_illustrations as si
from reference_image_equivalence import replay_transform, EquivalenceError


@pytest.fixture
def excerpt(sample):
    item = row(sample)
    item.update(role='manufacturer_source_excerpt', caption='厂家资料局部示意（完整原页另附）')
    revise_review(sample, lambda value: value['checked_assets'][0].update(
        role='manufacturer_source_excerpt', equipment_photo_only=False,
        source_region_illustration_only=True, not_used_as_configuration_or_parameter_evidence=True))
    return sample


def test_truthful_mixed_source_excerpt_is_accepted_without_claiming_pure_equipment_photo(excerpt):
    item = si.load_source_illustrations(**excerpt)[91][0]
    assert item['role'] == 'manufacturer_source_excerpt'
    assert si.source_illustration_caption(item) == '厂家资料局部示意（完整原页另附）'
    for supplied in ['精确型号及标准配置', '包含全部选配附件', 'photo']:
        assert si.source_illustration_caption(dict(item, caption=supplied)) == '厂家资料局部示意（完整原页另附）'
    si.require_full_source_attached(item, {(item['source_file'], 1)})
    with pytest.raises(si.IllustrationError): si.require_full_source_attached(item, set())
    excerpt['selected_pages'] = {}
    with pytest.raises(si.IllustrationError): si.load_source_illustrations(**excerpt)


@pytest.mark.parametrize('flag', ['source_region_illustration_only',
    'not_used_as_configuration_or_parameter_evidence', 'full_original_and_region_actually_viewed'])
@pytest.mark.parametrize('replacement', [None, False, 1, 'true'])
def test_excerpt_role_requires_each_explicit_strict_boolean_review(excerpt, flag, replacement):
    revise_review(excerpt, lambda value: value['checked_assets'][0].update({flag: replacement}))
    with pytest.raises(si.IllustrationError): si.load_source_illustrations(**excerpt)


def test_excerpt_review_cannot_be_borrowed_as_equipment_photo_even_if_photo_flag_is_added(excerpt):
    revise_review(excerpt, lambda value: value['checked_assets'][0].update(equipment_photo_only=True))
    row(excerpt).update(role='equipment_photo', caption='资料局部示意（完整原页另附）')
    with pytest.raises(si.IllustrationError): si.load_source_illustrations(**excerpt)


@pytest.mark.parametrize('replacement', [None, 'equipment_photo', 'source_excerpt'])
def test_excerpt_requires_its_own_explicit_review_role(excerpt, replacement):
    revise_review(excerpt, lambda value: value['checked_assets'][0].update(role=replacement))
    with pytest.raises(si.IllustrationError): si.load_source_illustrations(**excerpt)


def test_source_excerpt_cannot_acquire_free_caption_or_changed_core(excerpt):
    item = row(excerpt)
    item['caption'] = '本项目准确型号全部标配示意'
    with pytest.raises(si.IllustrationError): si.load_source_illustrations(**excerpt)
    item['caption'] = '厂家资料局部示意（完整原页另附）'
    item['source_region'][0] += 1
    with pytest.raises(si.IllustrationError): si.load_source_illustrations(**excerpt)


def test_new_profile_is_independently_full_frame_encode_then_crop(source):
    transform = recipe(480); scale = 2.0; region = region_for(scale)
    full = full_canvas(source, scale)
    full_jpeg = encode(full, codec(92))
    with Image.open(io.BytesIO(full_jpeg)) as decoded:
        expected = decoded.convert('RGB').crop((26, 22, 301, 337))
    expected_png = encode(expected, {'format': 'PNG'})
    actual, _ = si._source_png(source, 1, region, transform)
    assert actual == replay_transform(source, 1, transform, source_region=region) == expected_png
    wrong = encode(full.crop((26, 22, 301, 337)), codec(92))
    assert pixels(wrong) != pixels(expected_png)


@pytest.mark.parametrize('mutate', [
    lambda t: t['pre_crop_encode'].update(quality=90),
    lambda t: t['pre_crop_encode'].update(progressive=True),
    lambda t: t['pre_crop_encode'].update(subsampling=0),
    lambda t: t['pre_crop_encode'].update(optimize=1),
    lambda t: t.update(render_region_mode='clip_then_encode'),
    lambda t: t.update(render_rotate=90),
    lambda t: t.update(remove_stamp=False),
])
def test_new_profile_rejects_unreviewed_encoding_stages_and_extra_operations(source, mutate):
    transform = recipe(); mutate(transform)
    with pytest.raises(si.IllustrationError): si._source_png(source, 1, region_for(2.5), transform)
    with pytest.raises(EquivalenceError): replay_transform(source, 1, transform, source_region=region_for(2.5))
