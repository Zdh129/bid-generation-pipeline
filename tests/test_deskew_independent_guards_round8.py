"""Independent checks that metadata never substitutes for actual full pixels."""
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


def jpeg(image, quality):
    buffer = io.BytesIO()
    image.save(buffer, 'JPEG', quality=quality, subsampling=2, optimize=True,
               progressive=False)
    return buffer.getvalue()


def prepared(tmp_path):
    original = Image.new('RGB', (311, 229), 'white')
    draw = ImageDraw.Draw(original)
    for index, color in enumerate(['red', 'blue', 'green', 'black']):
        x = 0 if index % 2 == 0 else 301
        y = 0 if index < 2 else 219
        draw.rectangle((x, y, x + 9, y + 9), fill=color)
    for y in range(12, 218, 9):
        draw.line((3, y, 307, y + 2), fill=(31, 71, 19), width=2)
    path = tmp_path / 'original.png'
    original.save(path)
    recipe = {'backend': 'native_image',
              'deskew': {'angle_degrees': 1.15, 'resample': 'BICUBIC',
                         'expand': True, 'fill_rgb': [255, 255, 255]},
              'intermediate_encode': {'format': 'JPEG', 'quality': 82,
                                      'subsampling': 2, 'optimize': True,
                                      'progressive': False},
              'encode': {'format': 'JPEG', 'quality': 62, 'subsampling': 2,
                         'optimize': True, 'progressive': False}}
    return path, original, recipe


def proof_for(tmp_path, source, candidate_blob, recipe):
    paths = [tmp_path / 'reference.docx', tmp_path / 'candidate.docx']
    for path, blob in zip(paths, [source.read_bytes(), candidate_blob]):
        doc = Document()
        doc.add_picture(io.BytesIO(blob))
        doc.save(path)
    proof = {'reference_index': 0, 'candidate_index': 0,
             'reference_asset_sha256': inspect_docx_images(paths[0])[0]['asset_sha256'],
             'candidate_asset_sha256': inspect_docx_images(paths[1])[0]['asset_sha256'],
             'source_file': source.name,
             'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
             'source_page': 1, 'source_region': None,
             'reference_transform': {'backend': 'native_image', 'encode': {'format': 'PNG'}},
             'candidate_transform': recipe}
    return paths, proof


def test_wrong_lossy_stage_cannot_be_approved_by_a_saved_angle(tmp_path):
    source, original, recipe = prepared(tmp_path)
    intermediate = Image.open(io.BytesIO(jpeg(original, 82))).convert('RGB')
    wrong = intermediate.rotate(1.15, resample=Image.Resampling.BICUBIC,
                                expand=True, fillcolor='white')
    paths, proof = proof_for(tmp_path, source, jpeg(wrong, 62), recipe)
    result = verify_equivalences(*paths, [proof], package_root=tmp_path)
    assert result['verified_equivalences'] == 0
    assert result['pending_equivalences'] == 1


def test_trimmed_rotated_content_cannot_use_fullpage_proof(tmp_path):
    source, original, recipe = prepared(tmp_path)
    full = Image.open(io.BytesIO(replay_transform(source, 1, recipe))).convert('RGB')
    assert full.width > original.width and full.height > original.height
    trimmed = full.crop((2, 2, full.width - 2, full.height - 2))
    paths, proof = proof_for(tmp_path, source, jpeg(trimmed, 62), recipe)
    result = verify_equivalences(*paths, [proof], package_root=tmp_path)
    assert result['verified_equivalences'] == 0


def test_even_full_rectangle_clip_is_not_an_approved_deskew_region(tmp_path):
    source, original, recipe = prepared(tmp_path)
    with pytest.raises(EquivalenceError):
        replay_transform(source, 1, recipe,
                         source_region=[0, 0, original.width, original.height])
