from pathlib import Path
import hashlib
import sys
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from bid_r6_fixes import compress_for_embed


@pytest.mark.parametrize('widths', [(4.0, 8.0), (8.0, 4.0)])
@pytest.mark.parametrize('dpi', [0, 150])
def test_cached_dimensions_follow_each_display_width_without_upscaling(tmp_path, widths, dpi):
    src = tmp_path / 'original.png'; Image.new('RGB', (1000, 1400), 'white').save(src)
    original_sha = hashlib.sha256(src.read_bytes()).hexdigest(); paths = []
    for width in widths:
        result = compress_for_embed(src, width, tmp_path / 'embed', dpi, 62)
        cap = round(width / 2.54 * dpi) if dpi else int(width / 2.54 * 300) - 2
        expected_w = min(1000, cap)
        with Image.open(result) as image:
            assert image.size == (expected_w, round(1400 * expected_w / 1000))
        assert compress_for_embed(src, width, tmp_path / 'embed', dpi, 62) == result
        paths.append(result)
    assert paths[0] != paths[1]
    assert hashlib.sha256(src.read_bytes()).hexdigest() == original_sha


def test_original_resolution_cap_does_not_enlarge_small_images(tmp_path):
    src = tmp_path / 'small.png'; Image.new('RGB', (40, 60), 'white').save(src)
    for dpi in [0, 150]:
        result = compress_for_embed(src, 16.0, tmp_path / 'embed', dpi, 62)
        with Image.open(result) as image:
            assert image.size == (40, 60)


def test_replaced_source_bytes_cannot_hit_same_name_and_size_cache(tmp_path):
    src = tmp_path / 'same-name.png'; cache = tmp_path / 'embed'
    Image.new('RGB', (1000, 1400), 'white').save(src)
    first = compress_for_embed(src, 4.0, cache, 0, 62)
    first_bytes = first.read_bytes()
    Image.new('RGB', (1000, 1400), 'black').save(src)
    second = compress_for_embed(src, 4.0, cache, 0, 62)
    assert first != second and first.read_bytes() == first_bytes
    with Image.open(second) as image:
        expected = Image.new('RGB', image.size, 'black')
    fresh = tmp_path / 'fresh-black.jpg'
    expected.save(fresh, 'JPEG', quality=62, optimize=True)
    assert second.read_bytes() == fresh.read_bytes()


def test_legacy_width_blind_cache_is_not_reused(tmp_path):
    src = tmp_path / 'certificate.png'; cache = tmp_path / 'embed'; cache.mkdir()
    Image.new('RGB', (2000, 2800), 'white').save(src)
    stale = cache / 'certificate_dorig_q62.jpg'
    Image.new('RGB', (1814, 2568), 'black').save(stale)
    result = compress_for_embed(src, 14.677, cache, 0, 62)
    with Image.open(result) as image:
        assert image.width == int(14.677 / 2.54 * 300) - 2
        assert image.getpixel((1, 1)) == (255, 255, 255)


def test_unchanged_transform_stays_byte_identical_to_existing_algorithm(tmp_path):
    src = tmp_path / 'source.png'
    image = Image.new('RGB', (1000, 1400), 'white')
    image.paste('black', (30, 50, 700, 950)); image.save(src)
    width, dpi, quality = 8.0, 0, 62
    result = compress_for_embed(src, width, tmp_path / 'embed', dpi, quality)
    target = min(1000, int(width / 2.54 * 300) - 2)
    with Image.open(src) as original:
        expected = original.convert('RGB').resize((target, round(1400 * target / 1000)), Image.LANCZOS)
    prior = tmp_path / 'previous-algorithm.jpg'; expected.save(prior, 'JPEG', quality=quality, optimize=True)
    assert result.read_bytes() == prior.read_bytes()
