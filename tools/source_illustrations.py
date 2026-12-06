"""Source-derived equipment illustrations, separate from complete page assets.

No reference document, OCR, network service or scoring module is read. Explicit
review cannot replace source/region pixel replay or retention of the full page.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import re

from PIL import Image

CORE = ('device_seq', 'source_file', 'source_page', 'source_sha256',
        'source_region', 'transform', 'image_sha256')
ALLOWED = set(CORE) | {'kind', 'role', 'image_path', 'verification_status',
                       'needs_review', 'review', 'caption', 'human_review_claimed'}
CAPTIONS = {'equipment_photo': '资料局部示意（完整原页另附）',
            'manufacturer_source_excerpt': '厂家资料局部示意（完整原页另附）'}


class IllustrationError(ValueError):
    pass


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{64}', value):
        raise IllustrationError('来源插图必须提供小写SHA256')
    return value


def _local(value, *, base, relative=False):
    if (not isinstance(value, str) or not value or '\x00' in value or '\\' in value
            or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', value) or value.startswith('//')):
        raise IllustrationError('来源插图路径必须为本地文件，不能使用URI')
    parts = PurePosixPath(value)
    if '..' in parts.parts or (relative and parts.is_absolute()):
        raise IllustrationError('来源插图路径不能越出指定根目录')
    root = Path(base).resolve()
    path = (root / value).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise IllustrationError('来源插图文件缺失或跨根')
    return path


def illustration_dependency_paths(project, workspace_root):
    """Hash explicit image and review receipt bytes, without dynamic discovery."""
    rows = project.get('source_illustrations', [])
    if not isinstance(rows, list):
        raise IllustrationError('project.source_illustrations必须为显式记录数组')
    paths = []
    for row in rows:
        if not isinstance(row, dict):
            _invalid_record()
        paths.append(_local(row.get('image_path'), base=workspace_root))
        review = row.get('review')
        if not isinstance(review, dict) or set(review) != {'path', 'sha256'}:
            raise IllustrationError('来源插图缺少显式独立复核文件依赖')
        paths.append(_local(review['path'], base=workspace_root))
    return paths


def _invalid_record():
    raise IllustrationError('来源插图记录必须为对象')


def _positive_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise IllustrationError(label + '必须为正整数')
    return value


def _region(value, width, height, *, integers=False):
    if (not isinstance(value, list) or len(value) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) for v in value)
            or not 0 <= value[0] < value[2] <= width
            or not 0 <= value[1] < value[3] <= height
            or (integers and any(not isinstance(v, int) for v in value))):
        raise IllustrationError('来源插图区域必须是原页内明确矩形')
    return value


def _source_png(source, page_number, region, transform):
    """Replay a physical clip or explicit raw/JPEG92 full-render-before-crop."""
    _positive_int(page_number, '物理页码')
    if not isinstance(transform, dict) or transform.get('encode') != {'format': 'PNG'}:
        raise IllustrationError('来源插图只允许明确PNG输出')
    source = Path(source)
    if source.suffix.lower() == '.pdf':
        fullpage_crop = ('render_region_mode' in transform or 'pre_crop_encode' in transform)
        allowed = {'backend', 'dpi', 'encode'}
        if fullpage_crop:
            allowed |= {'render_region_mode', 'pre_crop_encode', 'render_max_dimension'}
        required = allowed - {'render_max_dimension', 'pre_crop_encode'} if fullpage_crop else allowed
        if (set(transform) - allowed or not required.issubset(transform)
                or transform['backend'] != 'pymupdf'):
            raise IllustrationError('PDF插图变换只允许原页裁区及明确DPI')
        if fullpage_crop:
            _pre_crop_spec(transform)
        dpi = _positive_int(transform['dpi'], '插图DPI')
        if not 36 <= dpi <= 600:
            raise IllustrationError('插图DPI越界')
        import pymupdf
        with pymupdf.open(source) as pdf:
            count = len(pdf)
            if page_number > count:
                raise IllustrationError('插图物理页码越界')
            page = pdf[page_number - 1]
            if page.rotation:
                raise IllustrationError('原生旋转PDF的插图坐标需单独复核')
            clip = _region(region, page.rect.width, page.rect.height)
            maximum = transform.get('render_max_dimension')
            if 'render_max_dimension' in transform:
                _positive_int(maximum, '整页渲染尺寸上限')
                if maximum > 10000:
                    raise IllustrationError('整页渲染尺寸上限越界')
            scale = min(dpi / 72, maximum / max(page.rect.width, page.rect.height)) if maximum else dpi / 72
            pixels = (math.ceil(page.rect.width * scale) * math.ceil(page.rect.height * scale)
                      if fullpage_crop else ((clip[2] - clip[0]) * dpi / 72)
                      * ((clip[3] - clip[1]) * dpi / 72))
            if pixels > 80_000_000:
                raise IllustrationError('来源插图过大')
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                                  clip=None if fullpage_crop else pymupdf.Rect(*clip),
                                  colorspace=pymupdf.csRGB, alpha=False)
            image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
            if fullpage_crop:
                bounds = _aligned_crop(clip, scale, image.width, image.height)
                if 'pre_crop_encode' in transform:
                    encoded = io.BytesIO()
                    image.save(encoded, 'JPEG', quality=92, subsampling=2, optimize=True, progressive=False)
                    with Image.open(io.BytesIO(encoded.getvalue())) as decoded:
                        image = decoded.convert('RGB')
                image = image.crop(bounds)
    else:
        if (source.suffix.lower() not in {'.png', '.jpg', '.jpeg'} or page_number != 1
                or transform != {'backend': 'native_image', 'encode': {'format': 'PNG'}}):
            raise IllustrationError('原图插图只允许单帧原图第1页整数裁区')
        with Image.open(source) as original:
            if getattr(original, 'n_frames', 1) != 1:
                raise IllustrationError('多帧原图不可作为单页插图')
            clip = _region(region, original.width, original.height, integers=True)
            visible_region = original.convert('RGBA').crop(clip)
            if visible_region.getextrema()[3] != (255, 255):
                raise IllustrationError('原图插图区域含透明或半透明像素，需另行复核可见基准')
            image = visible_region.convert('RGB')
        count = 1
    if image.width * image.height > 80_000_000:
        raise IllustrationError('来源插图过大')
    output = io.BytesIO(); image.save(output, 'PNG')
    return output.getvalue(), count


def _pre_crop_spec(transform):
    if transform.get('render_region_mode') != 'fullpage_then_crop':
        raise IllustrationError('整页裁图须明确fullpage_then_crop')
    # Omission explicitly selects the raw RGB full-page raster. Null or other
    # invalid present encodings cannot silently select that lossless path.
    if 'pre_crop_encode' not in transform:
        return
    spec = transform['pre_crop_encode']
    if (not isinstance(spec, dict)
            or set(spec) != {'format', 'quality', 'subsampling', 'optimize', 'progressive'}
            or spec.get('format') != 'JPEG' or type(spec.get('quality')) is not int
            or spec['quality'] != 92 or type(spec.get('subsampling')) is not int
            or spec['subsampling'] != 2 or spec.get('optimize') is not True
            or spec.get('progressive') is not False):
        raise IllustrationError('整页裁图须明确fullpage_then_crop和完整JPEG92前置编码')


def _aligned_crop(region, scale, width, height):
    scaled = [value * scale for value in region]
    if any(abs(value - round(value)) > 1e-6 for value in scaled):
        raise IllustrationError('原页裁区必须严格对齐整页渲染整数像素网格')
    bounds = [round(value) for value in scaled]
    _region(bounds, width, height, integers=True)
    return bounds


def _pixels(blob):
    with Image.open(io.BytesIO(blob)) as image:
        image.load()
        if (image.format != 'PNG' or getattr(image, 'n_frames', 1) != 1
                or image.width * image.height > 80_000_000):
            raise IllustrationError('来源插图必须为单帧PNG')
        rgba = image.convert('RGBA')
        if rgba.getextrema()[3] != (255, 255):
            raise IllustrationError('来源插图不能透明遮盖原像素')
        return rgba.size, rgba.tobytes()


def source_illustration_caption(illustration):
    """Use two fixed purpose labels, never a free-form configuration claim."""
    role = illustration.get('role')
    if role not in CAPTIONS:
        raise IllustrationError('来源插图用途类型未知')
    return CAPTIONS[role]


def _reviewed_for_role(item, role):
    if item.get('full_original_and_region_actually_viewed') is not True:
        return False
    if role == 'equipment_photo':
        # Keep old photo receipts valid without lending excerpt approval to a
        # stronger equipment-photo assertion.
        return (item.get('role') in (None, 'equipment_photo')
                and item.get('equipment_photo_only') is True)
    return (item.get('role') == 'manufacturer_source_excerpt'
            and item.get('source_region_illustration_only') is True
            and item.get('not_used_as_configuration_or_parameter_evidence') is True)


def load_source_illustrations(project, *, workspace_root, package_root, inventory, selected_pages):
    rows = project.get('source_illustrations', [])
    if not isinstance(rows, list):
        raise IllustrationError('project.source_illustrations必须为显式记录数组')
    validated, seen = {}, set()
    selected = {}
    for path, pages in selected_pages.items():
        if not isinstance(pages, list):
            raise IllustrationError('完整原页选择必须为物理页整数列表')
        selected[Path(path).resolve()] = [_positive_int(page, '完整原页物理页码') for page in pages]
    for row in rows:
        if not isinstance(row, dict) or set(row) - ALLOWED or not set(CORE).issubset(row):
            raise IllustrationError('来源插图字段缺失或含未允许变换字段')
        if (row.get('kind') != 'source_illustration' or row.get('role') not in CAPTIONS
                or row.get('verification_status') not in {'auto_passed', 'human_verified'}
                or row.get('needs_review') is not False):
            raise IllustrationError('来源插图必须有明确已复核的用途类型')
        if (row['role'] == 'manufacturer_source_excerpt'
                and row.get('caption') != source_illustration_caption(row)):
            raise IllustrationError('厂家资料局部示意必须使用固定用途题注')
        seq = _positive_int(row['device_seq'], '设备序号')
        page = _positive_int(row['source_page'], '物理页码')
        source = _local(row['source_file'], base=package_root, relative=True)
        matches = [document for document in inventory
                   if document.get('source_file') == row['source_file']
                   and type(document.get('seq')) is int and document.get('seq') == seq
                   and document.get('role') == 'device_attachment']
        if (len(matches) != 1 or Path(matches[0]['path']).resolve() != source
                or matches[0].get('source_sha256') != _hash(row['source_sha256'])
                or _sha(source) != row['source_sha256']):
            raise IllustrationError('来源插图与真实库存的设备/来源SHA不符')
        _positive_int(matches[0].get('page_count'), '库存原件物理页数')
        if page not in selected.get(source, []):
            raise IllustrationError('插图对应完整原物理页未被选入附件')
        review = row.get('review')
        if not isinstance(review, dict) or set(review) != {'path', 'sha256'}:
            raise IllustrationError('来源插图缺少绑定原区域的独立复核记录')
        review_path = _local(review['path'], base=workspace_root)
        if _sha(review_path) != _hash(review['sha256']):
            raise IllustrationError('来源插图独立复核记录SHA已变化')
        reviewed = json.loads(review_path.read_text())
        core = {key: row[key] for key in CORE}
        checked = [item for item in reviewed.get('checked_assets', [])
                   if isinstance(item, dict) and {key: item.get(key) for key in CORE} == core
                   and _reviewed_for_role(item, row['role'])]
        if len(checked) != 1:
            raise IllustrationError('来源插图区域/图片SHA与独立复核定义不一致')
        asset_path = _local(row.get('image_path'), base=workspace_root)
        if _sha(asset_path) != _hash(row['image_sha256']):
            raise IllustrationError('来源插图实际图片SHA已变化')
        generated, count = _source_png(source, page, row['source_region'], row['transform'])
        if (count != matches[0].get('page_count') or _pixels(generated) != _pixels(asset_path.read_bytes())
                or _sha(source) != row['source_sha256']):
            raise IllustrationError('真实原件区域不能完整逐像素重放来源插图')
        identity = json.dumps(core, sort_keys=True, ensure_ascii=False)
        if identity in seen:
            raise IllustrationError('重复来源插图记录不可重复追加')
        seen.add(identity)
        validated.setdefault(seq, []).append({**deepcopy(row), 'source_path': str(source),
                                              'image_path': str(asset_path), 'source_page_count': count})
    return validated


def require_full_source_attached(illustration, attached_pages):
    for entry in attached_pages:
        if not isinstance(entry, tuple) or len(entry) != 2 or not isinstance(entry[0], str):
            raise IllustrationError('实际完整附件回执必须绑定来源文件和物理页')
        _positive_int(entry[1], '实际完整附件物理页码')
    if (illustration['source_file'], illustration['source_page']) not in attached_pages:
        raise IllustrationError('插图对应完整原页尚未实际附入，不能用局部替换原件')


def reproduce_illustration_cache(source, page, record):
    """Trace checker replays crop pixels from the actual original, never a flag."""
    if (record.get('asset_kind') != 'source_illustration' or record.get('applied') is not False
            or record.get('src_page') != page or record.get('source_sha256') != _sha(source)):
        raise IllustrationError('来源插图缓存类型/物理页/原件SHA不一致')
    generated, count = _source_png(source, page, record.get('source_region'), record.get('transform'))
    if _sha(source) != record['source_sha256']:
        raise IllustrationError('来源插图重放期间原件发生变化')
    return generated, count


def cache_source_illustration(illustration, cache_dir):
    record = {'applied': False, 'asset_kind': 'source_illustration',
              'src': Path(illustration['source_path']).name, 'src_page': illustration['source_page'],
              'source_file': illustration['source_file'], 'source_sha256': illustration['source_sha256'],
              'source_region': illustration['source_region'], 'transform': illustration['transform'],
              'image_sha256': illustration['image_sha256']}
    blob, _ = reproduce_illustration_cache(illustration['source_path'], illustration['source_page'], record)
    if _sha(illustration['image_path']) != illustration['image_sha256']:
        raise IllustrationError('来源插图在附入前发生变化')
    folder = Path(cache_dir) / 'source_illustrations'; folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
    path = folder / (key + '.png')
    if path.exists() and path.read_bytes() != blob:
        raise IllustrationError('来源插图缓存与真实源重放不一致')
    path.write_bytes(blob)
    path.with_suffix('.deskew.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
    return path, record
