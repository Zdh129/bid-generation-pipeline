"""Independent source-photo, complete-page retention and fingerprint guards."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import source_illustrations as si


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def sample(tmp_path):
    package = tmp_path / 'originals'; package.mkdir()
    source = package / 'equipment91.png'
    image = Image.new('RGB', (80, 60))
    image.putdata([(x * 3, y * 4, (x + y) % 256) for y in range(60) for x in range(80)])
    image.save(source)
    asset = tmp_path / 'region.png'; image.crop((4, 5, 49, 44)).save(asset)
    row = {'device_seq': 91, 'source_file': source.name, 'source_page': 1,
           'source_sha256': sha(source), 'source_region': [4, 5, 49, 44],
           'transform': {'backend': 'native_image', 'encode': {'format': 'PNG'}},
           'image_sha256': sha(asset), 'image_path': str(asset),
           'kind': 'source_illustration', 'role': 'equipment_photo',
           'verification_status': 'auto_passed', 'needs_review': False,
           'human_review_claimed': False}
    checked = {key: deepcopy(row[key]) for key in si.CORE}
    checked.update(equipment_photo_only=True, full_original_and_region_actually_viewed=True)
    review = tmp_path / 'independent_checked.json'
    review.write_text(json.dumps({'human_review_claimed': False, 'checked_assets': [checked]}))
    row['review'] = {'path': str(review), 'sha256': sha(review)}
    return {'project': {'source_illustrations': [row]}, 'workspace_root': tmp_path,
            'package_root': package, 'inventory': [{'seq': 91, 'source_file': source.name,
            'path': str(source), 'role': 'device_attachment', 'source_sha256': sha(source),
            'page_count': 1}], 'selected_pages': {source: [1]}}


def row(sample):
    return sample['project']['source_illustrations'][0]


def revise_review(sample, mutate):
    path = Path(row(sample)['review']['path']); value = json.loads(path.read_text())
    mutate(value); path.write_text(json.dumps(value)); row(sample)['review']['sha256'] = sha(path)


def test_real_region_is_supplemental_and_never_replaces_complete_source(sample):
    item = si.load_source_illustrations(**sample)[91][0]
    for attached in [set(), {(item['source_file'], 2)}, {('another.png', 1)}, {(item['source_file'], True)}, {(item['source_file'], 1.0)}]:
        with pytest.raises(si.IllustrationError):
            si.require_full_source_attached(item, attached)
    si.require_full_source_attached(item, {(item['source_file'], 1)})
    sample['selected_pages'] = {}
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)


@pytest.mark.parametrize('new_region', [[5, 5, 50, 44], [4, 6, 49, 45]])
def test_region_change_requires_new_exact_review_even_when_new_crop_is_correct(sample, new_region):
    item = row(sample); item['source_region'] = new_region
    with Image.open(sample['package_root'] / item['source_file']) as original:
        original.crop(new_region).save(item['image_path'])
    item['image_sha256'] = sha(item['image_path'])
    with pytest.raises(si.IllustrationError, match='独立复核定义'):
        si.load_source_illustrations(**sample)


@pytest.mark.parametrize('flag', ['equipment_photo_only', 'full_original_and_region_actually_viewed'])
def test_boolean_review_flags_cannot_be_claimed_with_one_or_missing_value(sample, flag):
    revise_review(sample, lambda value: value['checked_assets'][0].update({flag: 1}))
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)


def test_review_with_duplicate_exact_definitions_is_ambiguous(sample):
    revise_review(sample, lambda value: value['checked_assets'].append(deepcopy(value['checked_assets'][0])))
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)


@pytest.mark.parametrize('operation', ['opaque_mask', 'alpha_mask'])
def test_even_updated_review_hash_cannot_authorize_pixel_or_alpha_edits(sample, operation):
    item = row(sample)
    with Image.open(item['image_path']) as original:
        changed = original.convert('RGBA')
    changed.putpixel((3, 3), (255, 255, 255, 255) if operation == 'opaque_mask' else (9, 20, 8, 0))
    changed.save(item['image_path']); item['image_sha256'] = sha(item['image_path'])
    revise_review(sample, lambda value: value['checked_assets'][0].update(image_sha256=item['image_sha256']))
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)


@pytest.mark.parametrize('pages', [[True], [1.0]])
def test_complete_original_selection_requires_typed_physical_pages(sample, pages):
    source = sample['package_root'] / row(sample)['source_file']
    sample['selected_pages'] = {source: pages}
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)


def test_typed_cache_branch_keeps_original_region_replay(sample):
    item = si.load_source_illustrations(**sample)[91][0]
    cache, record = si.cache_source_illustration(item, sample['workspace_root'] / 'cache')
    from evidence_chain import _reproduce_cache
    reproduced, count = _reproduce_cache(Path(item['source_path']), 1, cache, record, None)
    assert count == 1 and reproduced == cache.read_bytes()
    bad = deepcopy(record); bad['transform']['remove_stamp'] = True
    with pytest.raises(si.IllustrationError):
        _reproduce_cache(Path(item['source_path']), 1, cache, bad, None)


def test_same_length_image_bytes_are_part_of_build_fingerprint(sample, monkeypatch):
    import run_generation
    candidate = sample['workspace_root'] / 'candidate'; candidate.mkdir()
    monkeypatch.setattr(run_generation, 'ROOT', candidate)
    monkeypatch.setattr(run_generation, 'load_paths', lambda _: {})
    monkeypatch.setattr(run_generation, 'load_project', lambda _: sample['project'])
    first = run_generation.input_signature(); path = Path(row(sample)['image_path'])
    original = path.read_bytes(); edited = bytearray(original); edited[-12] ^= 1; path.write_bytes(edited)
    assert len(original) == len(path.read_bytes())
    assert run_generation.input_signature() != first


@pytest.mark.parametrize('alpha', [0, 128])
def test_nonopaque_original_region_cannot_expose_hidden_source_rgb(sample, alpha):
    item = row(sample); source = sample['package_root'] / item['source_file']
    with Image.open(source) as original:
        changed = original.convert('RGBA')
    changed.putpixel((8, 9), (*changed.getpixel((8, 9))[:3], alpha)); changed.save(source)
    item['source_sha256'] = sha(source); sample['inventory'][0]['source_sha256'] = sha(source)
    revise_review(sample, lambda value: value['checked_assets'][0].update(source_sha256=item['source_sha256']))
    # The existing opaque asset contains exactly those formerly hidden RGB values.
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)


def test_same_length_review_bytes_change_fingerprint_even_when_declared_hash_stays(sample, monkeypatch):
    import run_generation
    candidate = sample['workspace_root'] / 'candidate'; candidate.mkdir()
    monkeypatch.setattr(run_generation, 'ROOT', candidate)
    monkeypatch.setattr(run_generation, 'load_paths', lambda _: {})
    monkeypatch.setattr(run_generation, 'load_project', lambda _: sample['project'])
    first = run_generation.input_signature(); path = Path(row(sample)['review']['path'])
    original = path.read_bytes(); changed = original.replace(b'equipment91.png', b'equipment92.png')
    assert changed != original and len(changed) == len(original)
    path.write_bytes(changed)
    assert run_generation.input_signature() != first
    with pytest.raises(si.IllustrationError):
        si.load_source_illustrations(**sample)
