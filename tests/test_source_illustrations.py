from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_illustrations import (CORE, IllustrationError, load_source_illustrations,
    require_full_source_attached, cache_source_illustration, reproduce_illustration_cache)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def example(tmp_path):
    package = tmp_path / 'package'; package.mkdir()
    source = package / 'device27.png'
    image = Image.new('RGB', (180, 140))
    image.putdata([((x * 7) % 255, (y * 11) % 255, ((x + y) * 17) % 255)
                   for y in range(140) for x in range(180)])
    image.save(source)
    asset = tmp_path / 'photo.png'; image.crop((30, 20, 110, 100)).save(asset)
    row = {'kind': 'source_illustration', 'role': 'equipment_photo', 'device_seq': 27,
        'source_file': source.name, 'source_page': 1, 'source_sha256': sha(source),
        'source_region': [30, 20, 110, 100],
        'transform': {'backend': 'native_image', 'encode': {'format': 'PNG'}},
        'image_path': str(asset), 'image_sha256': sha(asset),
        'verification_status': 'auto_passed', 'needs_review': False}
    checked = {key: row[key] for key in CORE}
    checked.update(equipment_photo_only=True, full_original_and_region_actually_viewed=True)
    review = tmp_path / 'review.json'; review.write_text(json.dumps({'checked_assets': [checked]}))
    row['review'] = {'path': str(review), 'sha256': sha(review)}
    inventory = [{'seq': 27, 'source_file': source.name, 'path': str(source),
                   'role': 'device_attachment', 'source_sha256': sha(source), 'page_count': 1}]
    return {'project': {'source_illustrations': [row]}, 'workspace_root': tmp_path,
            'package_root': package, 'inventory': inventory, 'selected_pages': {source: [1]}}


def load(example):
    return load_source_illustrations(**example)


def test_only_verified_exact_crop_with_complete_source_retained_can_be_appended(example):
    item = load(example)[27][0]
    with pytest.raises(IllustrationError, match='尚未实际附入'):
        require_full_source_attached(item, set())
    require_full_source_attached(item, {(item['source_file'], 1)})
    raw, record = cache_source_illustration(item, example['workspace_root'] / 'cache')
    assert record['asset_kind'] == 'source_illustration' and 'page_asset_applied' not in record
    generated, count = reproduce_illustration_cache(item['source_path'], 1, record)
    assert raw.read_bytes() == generated and count == 1
    from evidence_chain import _reproduce_cache
    assert _reproduce_cache(Path(item['source_path']), 1, raw, record, None) == (generated, 1)


@pytest.mark.parametrize('change', [
    {'verification_status': 'unverified'}, {'needs_review': True}, {'needs_review': None},
    {'kind': 'complete_source_page'}, {'role': 'technical_parameter_crop'},
    {'review': None}, {'device_seq': True}, {'device_seq': 28}, {'source_page': 2},
    {'source_file': '../device27.png'}, {'source_file': 'https://example.test/x.png'},
    {'source_sha256': '0' * 64}, {'image_sha256': '0' * 64},
    {'image_path': 'https://example.test/photo.png'}, {'mask': 'hide text'},
])
def test_unverified_wrong_owner_paths_hashes_and_unknown_ops_fail_closed(example, change):
    example['project']['source_illustrations'][0].update(change)
    with pytest.raises((IllustrationError, ValueError)):
        load(example)


def test_default_without_explicit_review_is_unusable(example):
    row = example['project']['source_illustrations'][0]
    row.pop('verification_status')
    with pytest.raises(IllustrationError):
        load(example)


def test_approved_region_cannot_be_changed_after_review_even_if_new_pixels_match(example):
    row = example['project']['source_illustrations'][0]
    row['source_region'] = [40, 20, 120, 100]
    with Image.open(example['package_root'] / row['source_file']) as image:
        image.crop(row['source_region']).save(row['image_path'])
    row['image_sha256'] = sha(row['image_path'])
    with pytest.raises(IllustrationError, match='独立复核定义不一致'):
        load(example)


def test_claimed_review_cannot_replace_actual_source_crop_replay(example):
    row = example['project']['source_illustrations'][0]
    with Image.open(row['image_path']) as original:
        changed = original.copy()
    changed.putpixel((2, 2), (0, 0, 0)); changed.save(row['image_path'])
    row['image_sha256'] = sha(row['image_path'])
    review_path = Path(row['review']['path']); review = json.loads(review_path.read_text())
    review['checked_assets'][0]['image_sha256'] = row['image_sha256']
    review_path.write_text(json.dumps(review)); row['review']['sha256'] = sha(review_path)
    with pytest.raises(IllustrationError, match='逐像素'):
        load(example)


def test_full_source_page_must_be_selected_and_inventory_physical_count_must_match(example):
    example['selected_pages'] = {}
    with pytest.raises(IllustrationError, match='完整原物理页未被选入'):
        load(example)
    example['selected_pages'] = {example['package_root'] / 'device27.png': [1]}
    example['inventory'][0]['page_count'] = 2
    with pytest.raises(IllustrationError, match='逐像素'):
        load(example)


def test_typed_cache_flag_cannot_skip_source_pixel_replay(example):
    item = load(example)[27][0]
    raw, record = cache_source_illustration(item, example['workspace_root'] / 'cache')
    record['transform']['mask'] = 'white'
    from evidence_chain import _reproduce_cache
    with pytest.raises(IllustrationError):
        _reproduce_cache(Path(item['source_path']), 1, raw, record, None)


def test_actual_explicit_image_bytes_change_input_signature_even_same_length(example, monkeypatch):
    import run_generation
    root = example['workspace_root'] / 'candidate'; root.mkdir()
    monkeypatch.setattr(run_generation, 'ROOT', root)
    monkeypatch.setattr(run_generation, 'load_paths', lambda _: {})
    monkeypatch.setattr(run_generation, 'load_project', lambda _: example['project'])
    before = run_generation.input_signature()
    path = Path(example['project']['source_illustrations'][0]['image_path'])
    old = path.read_bytes(); changed = bytearray(old); changed[-10] ^= 1; path.write_bytes(changed)
    assert len(path.read_bytes()) == len(old)
    assert run_generation.input_signature() != before


def test_review_receipt_actual_bytes_stale_model_even_with_unchanged_config_sha(example, monkeypatch):
    import run_generation
    root = example['workspace_root'] / 'candidate'; root.mkdir()
    monkeypatch.setattr(run_generation, 'ROOT', root)
    monkeypatch.setattr(run_generation, 'load_paths', lambda _: {})
    monkeypatch.setattr(run_generation, 'load_project', lambda _: example['project'])
    before = run_generation.input_signature()
    row = example['project']['source_illustrations'][0]
    declared = row['review']['sha256']
    path = Path(row['review']['path']); original = path.read_bytes()
    replacement = original.replace(b'"equipment_photo_only": true', b'"equipment_photo_only": null')
    assert len(replacement) == len(original) and replacement != original
    path.write_bytes(replacement)
    assert row['review']['sha256'] == declared
    assert run_generation.input_signature() != before
    with pytest.raises(IllustrationError, match='复核记录SHA已变化'):
        load(example)


def test_png_transparency_or_source_symlink_cannot_hide_pixels_or_cross_root(example):
    row = example['project']['source_illustrations'][0]
    outside = example['workspace_root'] / 'outside.png'
    outside.write_bytes((example['package_root'] / row['source_file']).read_bytes())
    linked = example['package_root'] / 'linked.png'; linked.symlink_to(outside)
    row['source_file'] = 'linked.png'
    with pytest.raises(IllustrationError, match='跨根'):
        load(example)


def test_unknown_crop_transform_is_rejected_even_with_consistent_review(example):
    row = example['project']['source_illustrations'][0]
    row['transform']['colorize'] = 'remove red'
    review_path = Path(row['review']['path']); reviewed = json.loads(review_path.read_text())
    reviewed['checked_assets'][0]['transform'] = deepcopy(row['transform'])
    review_path.write_text(json.dumps(reviewed)); row['review']['sha256'] = sha(review_path)
    with pytest.raises(IllustrationError):
        load(example)


def test_transparent_pixels_are_rejected_even_when_declared_hash_and_review_match(example):
    row = example['project']['source_illustrations'][0]
    with Image.open(row['image_path']) as original:
        image = original.convert('RGBA')
    image.putpixel((3, 3), (*image.getpixel((3, 3))[:3], 0)); image.save(row['image_path'])
    row['image_sha256'] = sha(row['image_path'])
    review_path = Path(row['review']['path']); reviewed = json.loads(review_path.read_text())
    reviewed['checked_assets'][0]['image_sha256'] = row['image_sha256']
    review_path.write_text(json.dumps(reviewed)); row['review']['sha256'] = sha(review_path)
    with pytest.raises(IllustrationError, match='透明遮盖'):
        load(example)


@pytest.mark.parametrize('alpha', [0, 128])
def test_original_source_alpha_cannot_expose_hidden_rgb_even_when_receipt_matches(example, alpha):
    row = example['project']['source_illustrations'][0]
    source = example['package_root'] / row['source_file']
    with Image.open(source) as original:
        image = original.convert('RGBA')
    image.putpixel((33, 24), (*image.getpixel((33, 24))[:3], alpha)); image.save(source)
    row['source_sha256'] = sha(source)
    example['inventory'][0]['source_sha256'] = row['source_sha256']
    review_path = Path(row['review']['path']); reviewed = json.loads(review_path.read_text())
    reviewed['checked_assets'][0]['source_sha256'] = row['source_sha256']
    review_path.write_text(json.dumps(reviewed)); row['review']['sha256'] = sha(review_path)
    with pytest.raises(IllustrationError, match='原图插图区域含透明或半透明'):
        load(example)


def test_physical_pdf_clip_is_replayed_without_reference_material(example):
    import pymupdf
    from source_illustrations import _source_png
    source = example['package_root'] / 'device27.pdf'
    pdf = pymupdf.open(); page = pdf.new_page(width=200, height=180)
    page.draw_rect(pymupdf.Rect(50, 40, 100, 110), color=(1, 0, 0), fill=(1, 0, 0))
    pdf.save(source); pdf.close()
    row = example['project']['source_illustrations'][0]
    row.update(source_file=source.name, source_sha256=sha(source), source_region=[40, 30, 120, 130],
               transform={'backend': 'pymupdf', 'dpi': 144, 'encode': {'format': 'PNG'}})
    expected, _ = _source_png(source, 1, row['source_region'], row['transform'])
    Path(row['image_path']).write_bytes(expected); row['image_sha256'] = sha(row['image_path'])
    review_path = Path(row['review']['path']); review = json.loads(review_path.read_text())
    review['checked_assets'][0].update({key: row[key] for key in CORE})
    review_path.write_text(json.dumps(review)); row['review']['sha256'] = sha(review_path)
    example['inventory'][0].update(source_file=source.name, path=str(source), source_sha256=sha(source))
    example['selected_pages'] = {source: [1]}
    item = load(example)[27][0]
    raw, record = cache_source_illustration(item, example['workspace_root'] / 'cache')
    assert raw.read_bytes() == expected
    assert reproduce_illustration_cache(source, 1, record) == (expected, 1)
    for region in ([0, 0, 201, 180], [0, 0, float('nan'), 10]):
        changed = deepcopy(record); changed['source_region'] = region
        with pytest.raises(IllustrationError):
            reproduce_illustration_cache(source, 1, changed)
