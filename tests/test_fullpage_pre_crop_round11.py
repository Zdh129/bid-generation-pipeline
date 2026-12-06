from copy import deepcopy
import hashlib
import io
from pathlib import Path
import sys

from docx import Document
from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_illustrations import _source_png, IllustrationError
from reference_image_equivalence import (replay_transform, verify_equivalences,
                                         inspect_docx_images, EquivalenceError)


def codec(quality):
    return dict(format='JPEG', quality=quality, subsampling=2, optimize=True, progressive=False)


def encode(image, spec):
    buffer = io.BytesIO()
    image.save(buffer, spec['format'], **{k: v for k, v in spec.items() if k != 'format'})
    return buffer.getvalue()


def decode(blob):
    with Image.open(io.BytesIO(blob)) as image:
        return image.convert('RGB')


def pixels(blob):
    image = decode(blob)
    return image.size, image.tobytes()


@pytest.fixture
def source(tmp_path):
    import pymupdf
    image = Image.new('RGB', (240, 180))
    image.putdata([((x * 43 + y * 5) % 256, (x * 7 + y * 31) % 256,
                    (x * 23 + y * 13) % 256) for y in range(180) for x in range(240)])
    buffer = io.BytesIO(); image.save(buffer, 'PNG')
    source = tmp_path / 'source.pdf'
    pdf = pymupdf.open(); page = pdf.new_page(width=240, height=180)
    page.insert_image(page.rect, stream=buffer.getvalue())
    page.insert_text((30, 24), 'Source only, full original retained', fontsize=7)
    pdf.save(source); pdf.close()
    return source


def full_canvas(source, scale):
    import pymupdf
    with pymupdf.open(source) as pdf:
        pix = pdf[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                                colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes('RGB', (pix.width, pix.height), pix.samples)


def recipe(maximum=600):
    return {'backend': 'pymupdf', 'dpi': 180, 'render_max_dimension': maximum,
            'render_region_mode': 'fullpage_then_crop', 'pre_crop_encode': codec(92),
            'encode': {'format': 'PNG'}}


def region_for(scale):
    return [value / scale for value in [26, 22, 301, 337]]


@pytest.mark.parametrize('maximum', [600, 480])
def test_both_replayers_equal_independent_fulljpeg_then_crop(source, maximum):
    scale = min(2.5, maximum / 240)
    region = region_for(scale)
    expected = encode(decode(encode(full_canvas(source, scale), codec(92))).crop([26, 22, 301, 337]),
                      {'format': 'PNG'})
    illustration, count = _source_png(source, 1, region, recipe(maximum))
    proof = replay_transform(source, 1, recipe(maximum), source_region=region)
    assert illustration == proof == expected and count == 1
    wrong = encode(decode(encode(full_canvas(source, scale).crop([26, 22, 301, 337]), codec(92))),
                   {'format': 'PNG'})
    assert pixels(wrong) != pixels(expected), 'Fixture must distinguish encode/crop order'


def test_crop_before_jpeg_or_lost_pre_crop_stage_cannot_match(source):
    rt = recipe(); region = region_for(2.5)
    cropped = decode(replay_transform(source, 1, rt, source_region=region))
    ct = {**rt, 'intermediate_encode': codec(82), 'encode': codec(62)}
    expected = encode(decode(encode(cropped, codec(82))), codec(62))
    assert replay_transform(source, 1, ct, source_region=region) == expected
    assert pixels(replay_transform(source, 1, {**rt, 'encode': codec(62)}, source_region=region)) != pixels(expected)
    plain = {'backend': 'pymupdf', 'dpi': 180, 'encode': codec(92)}
    assert pixels(replay_transform(source, 1, plain, source_region=region)) != pixels(
        replay_transform(source, 1, rt, source_region=region))


@pytest.mark.parametrize('mutation', [
    {'render_region_mode': 'clip_first'}, {'render_region_mode': True},
    {'pre_crop_encode': {'format': 'JPEG', 'quality': 92}},
    {'pre_crop_encode': codec(91)}, {'pre_crop_encode': {**codec(92), 'quality': 92.0}},
    {'pre_crop_encode': {**codec(92), 'subsampling': True}},
    {'pre_crop_encode': {**codec(92), 'optimize': 1}},
    {'pre_crop_encode': {**codec(92), 'progressive': 0}},
    {'pre_crop_encode': {**codec(92), 'mask': 'white'}},
    {'after_crop': [0, 0, 10, 10]}, {'crop_units': 'pixels'}, {'colorize': 'hide text'},
    {'render_max_dimension': True}, {'render_max_dimension': 600.0},
    {'render_max_dimension': 0}, {'render_max_dimension': 10001},
])
def test_unknown_flags_units_codec_and_type_changes_fail_both_replayers(source, mutation):
    transform = {**recipe(), **mutation}
    with pytest.raises(IllustrationError):
        _source_png(source, 1, region_for(2.5), transform)
    with pytest.raises(EquivalenceError):
        replay_transform(source, 1, transform, source_region=region_for(2.5))


@pytest.mark.parametrize('field', ['render_region_mode'])
def test_pre_crop_encoding_requires_explicit_fullpage_mode(source, field):
    transform = recipe(); transform.pop(field)
    with pytest.raises(IllustrationError):
        _source_png(source, 1, region_for(2.5), transform)
    with pytest.raises(EquivalenceError):
        replay_transform(source, 1, transform, source_region=region_for(2.5))


@pytest.mark.parametrize('maximum', [600, 480])
def test_explicit_fullpage_mode_without_pre_crop_encode_replays_raw_rgb(source, maximum):
    transform = recipe(maximum); transform.pop('pre_crop_encode')
    scale = min(2.5, maximum / 240)
    region = region_for(scale)
    expected = encode(full_canvas(source, scale).crop([26, 22, 301, 337]), {'format': 'PNG'})
    assert _source_png(source, 1, region, transform) == (expected, 1)
    assert replay_transform(source, 1, transform, source_region=region) == expected
    legacy = replay_transform(source, 1, recipe(maximum), source_region=region)
    assert pixels(legacy) != pixels(expected)


@pytest.mark.parametrize('region', [None, [10.41, 8.8, 120.4, 150.8], [-.4, 0, 30, 30],
                                   [0, 0, 241, 180], [0, 0, float('nan'), 10],
                                   [False, 0, 20, 20], [20, 20, 10, 10]])
def test_only_original_page_bounds_and_aligned_integer_grid_are_allowed(source, region):
    with pytest.raises(IllustrationError):
        _source_png(source, 1, region, recipe())
    with pytest.raises(EquivalenceError):
        replay_transform(source, 1, recipe(), source_region=region)


def test_native_rotated_pdf_and_combined_deskew_do_not_enter_new_profile(source):
    import pymupdf
    rotated = source.with_name('rotated.pdf')
    with pymupdf.open(source) as pdf:
        pdf[0].set_rotation(90); pdf.save(rotated)
    for path in [rotated, source]:
        transform = recipe()
        if path == source:
            transform['deskew'] = {'angle_degrees': .5, 'resample': 'BICUBIC',
                                   'expand': True, 'fill_rgb': [255, 255, 255]}
        with pytest.raises(IllustrationError):
            _source_png(path, 1, region_for(2.5), transform)
        with pytest.raises(EquivalenceError):
            replay_transform(path, 1, transform, source_region=region_for(2.5))
    image = source.with_suffix('.png'); Image.new('RGB', (240, 180), 'white').save(image)
    for change in [{'backend': 'native_image'}, {'backend': 'pdfium'}, {'render_rotate': 90}]:
        with pytest.raises(EquivalenceError):
            replay_transform(image if change.get('backend') == 'native_image' else source, 1,
                             {**recipe(), **change}, source_region=region_for(2.5))


def save_docx(path, blob):
    doc = Document(); doc.add_picture(io.BytesIO(blob)); doc.save(path)


def test_proof_requires_actual_both_assets_and_one_shared_source_region(source):
    region = region_for(2.5)
    rt = recipe(); ct = {**rt, 'intermediate_encode': codec(82), 'encode': codec(62)}
    ref, candidate = source.with_name('reference.docx'), source.with_name('candidate.docx')
    save_docx(ref, replay_transform(source, 1, rt, source_region=region))
    save_docx(candidate, replay_transform(source, 1, ct, source_region=region))
    proof = {'reference_index': 0, 'candidate_index': 0,
             'reference_asset_sha256': inspect_docx_images(ref)[0]['asset_sha256'],
             'candidate_asset_sha256': inspect_docx_images(candidate)[0]['asset_sha256'],
             'source_file': source.name, 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
             'source_page': 1, 'source_region': region, 'reference_transform': rt, 'candidate_transform': ct}
    def verify(p):
        return verify_equivalences(ref, candidate, [p], package_root=source.parent)
    assert verify(proof)['verified_equivalences'] == 1
    wrong = deepcopy(proof); wrong['source_region'][0] += .4
    assert verify(wrong)['verified_equivalences'] == 0
    wrong = deepcopy(proof); wrong['candidate_transform'].pop('intermediate_encode')
    assert verify(wrong)['verified_equivalences'] == 0


def test_old_clip_contract_stays_byte_identical(source):
    import pymupdf
    region = [10.4, 8.8, 120.4, 150.8]
    old = {'backend': 'pymupdf', 'dpi': 144, 'encode': {'format': 'PNG'}}
    with pymupdf.open(source) as pdf:
        pix = pdf[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=pymupdf.Rect(*region),
                                colorspace=pymupdf.csRGB, alpha=False)
    expected = encode(Image.frombytes('RGB', (pix.width, pix.height), pix.samples), {'format': 'PNG'})
    assert _source_png(source, 1, region, old) == (expected, 1)
    assert replay_transform(source, 1, old, source_region=region) == expected
