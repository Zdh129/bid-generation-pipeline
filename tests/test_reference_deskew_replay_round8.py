"""A deskew recipe still needs full-source exact replay on both DOCX sides."""
from copy import deepcopy
import hashlib
import io
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from reference_image_equivalence import (EquivalenceError, inspect_docx_images,
                                         replay_transform, verify_equivalences)


def spec(angle=0.75):
    return {'angle_degrees': angle, 'resample': 'BICUBIC', 'expand': True,
            'fill_rgb': [255, 255, 255]}


def jpeg(quality):
    return {'format': 'JPEG', 'quality': quality, 'subsampling': 2,
            'optimize': True, 'progressive': False}


@pytest.fixture
def source(tmp_path):
    image = Image.new('RGB', (260, 180), 'white')
    draw = ImageDraw.Draw(image)
    for y in range(5, 176, 11):
        draw.line((0, y, 259, y), fill=(20 + y, 35, 80), width=2)
    draw.rectangle((0, 0, 9, 9), fill='red')
    draw.rectangle((250, 170, 259, 179), fill='blue')
    path = tmp_path / 'complete_original.png'
    image.save(path)
    return path


@pytest.mark.parametrize('angle', [0.05, -0.05, 0.75, -1.3, 4.75, -4.75])
def test_full_source_expands_and_replays_before_lossy_encoding(source, angle):
    with Image.open(source) as original:
        corrected = original.convert('RGB').rotate(angle, resample=Image.Resampling.BICUBIC,
                                                   expand=True, fillcolor=(255, 255, 255))
    assert corrected.width >= 260 and corrected.height >= 180
    raw = io.BytesIO(); corrected.save(raw, 'JPEG', quality=82, subsampling=2,
                                      optimize=True, progressive=False)
    expected = io.BytesIO()
    with Image.open(io.BytesIO(raw.getvalue())) as intermediate:
        intermediate.convert('RGB').save(expected, 'JPEG', quality=62, subsampling=2,
                                         optimize=True, progressive=False)
    recipe = {'backend': 'native_image', 'deskew': spec(angle),
              'intermediate_encode': jpeg(82), 'encode': jpeg(62)}
    assert replay_transform(source, 1, recipe) == expected.getvalue()


@pytest.mark.parametrize('invalid', [True, False, None, '0.75', float('nan'),
    float('inf'), float('-inf'), 4.8, -4.8, 45, 0.075, -0.025])
def test_invalid_or_unbounded_angles_fail_closed(source, invalid):
    with pytest.raises(EquivalenceError):
        replay_transform(source, 1, {'backend': 'native_image', 'deskew': spec(invalid),
                                      'encode': {'format': 'PNG'}})


@pytest.mark.parametrize('change', [
    {'expand': False}, {'expand': 1}, {'resample': 'NEAREST'},
    {'fill_rgb': [0, 0, 0]}, {'fill_rgb': [255, 255]}, {'crop': [0, 0, 200, 150]},
    {'mask': 'red'}, {'angle_degrees': 5},
])
def test_no_trim_mask_background_or_sampler_variants(source, change):
    deskew = spec(); deskew.update(change)
    with pytest.raises(EquivalenceError):
        replay_transform(source, 1, {'backend': 'native_image', 'deskew': deskew,
                                      'encode': {'format': 'PNG'}})


def test_deskew_cannot_be_combined_with_a_cropped_source_region(source):
    with pytest.raises(EquivalenceError, match='完整共同原页'):
        replay_transform(source, 1, {'backend': 'native_image', 'deskew': spec(),
                                      'encode': {'format': 'PNG'}}, source_region=[0, 0, 200, 150])


def test_saved_angle_is_not_an_approval_when_actual_pixels_differ(source, tmp_path):
    reference_recipe = {'backend': 'native_image', 'encode': {'format': 'PNG'}}
    candidate_recipe = {'backend': 'native_image', 'deskew': spec(), 'encode': jpeg(62)}
    paths = [tmp_path / 'reference.docx', tmp_path / 'candidate.docx']
    for path, recipe in zip(paths, (reference_recipe, candidate_recipe)):
        document = Document(); document.add_picture(io.BytesIO(replay_transform(source, 1, recipe))); document.save(path)
    proof = {'reference_index': 0, 'candidate_index': 0,
        'reference_asset_sha256': inspect_docx_images(paths[0])[0]['asset_sha256'],
        'candidate_asset_sha256': inspect_docx_images(paths[1])[0]['asset_sha256'],
        'source_file': source.name, 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'source_page': 1, 'source_region': None,
        'reference_transform': reference_recipe, 'candidate_transform': candidate_recipe}
    assert verify_equivalences(*paths, [proof], package_root=tmp_path)['verified_equivalences'] == 1
    changed = deepcopy(proof)
    changed['candidate_transform']['deskew'] = spec(0.8)
    result = verify_equivalences(*paths, [changed], package_root=tmp_path)
    assert result['verified_equivalences'] == 0
    assert '完整像素' in result['images'][0]['reason']
