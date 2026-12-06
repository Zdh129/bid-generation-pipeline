from copy import deepcopy
import hashlib
import io
from pathlib import Path
import sys

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from reference_image_equivalence import (EquivalenceError, inspect_docx_images,
                                         replay_transform, verify_equivalences)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jpeg(width, height, quality):
    return {"backend": "native_image", "resize": {"width": width, "height": height, "resample": "lanczos"},
            "encode": {"format": "JPEG", "quality": quality, "subsampling": 2, "optimize": True, "progressive": False}}


def save_docx(path, blobs):
    doc = Document()
    for blob in blobs:
        doc.add_picture(io.BytesIO(blob))
    doc.save(path)


@pytest.fixture
def example(tmp_path):
    source = tmp_path / "original.png"
    im = Image.new("RGB", (100, 80))
    im.putdata([((x * 17) % 256, (y * 19) % 256, ((x + y) * 23) % 256) for y in range(80) for x in range(100)])
    im.save(source)
    rt, ct = jpeg(100, 80, 92), jpeg(80, 64, 62)
    reference, candidate = tmp_path / "reference.docx", tmp_path / "candidate.docx"
    save_docx(reference, [replay_transform(source, 1, rt)])
    save_docx(candidate, [replay_transform(source, 1, ct)])
    proof = {"reference_index": 0, "reference_asset_sha256": inspect_docx_images(reference)[0]["asset_sha256"],
             "candidate_index": 0, "candidate_asset_sha256": inspect_docx_images(candidate)[0]["asset_sha256"],
             "source_file": source.name, "source_sha256": digest(source), "source_page": 1, "source_region": None,
             "reference_transform": rt, "candidate_transform": ct}
    return tmp_path, source, reference, candidate, proof


def verify(example, proofs=None):
    root, _, reference, candidate, proof = example
    return verify_equivalences(reference, candidate, proofs if proofs is not None else [proof], package_root=root)


def test_different_encoded_pixels_need_both_exact_common_source_replays(example):
    _, _, reference, candidate, _ = example
    assert inspect_docx_images(reference)[0]["pixel_sha256"] != inspect_docx_images(candidate)[0]["pixel_sha256"]
    report = verify(example)
    assert report["verified_equivalences"] == 1
    proof = report["images"][0]["proof"]
    assert proof["replay"]["reference"]["replayed_pixel_sha256"] == inspect_docx_images(reference)[0]["pixel_sha256"]
    assert proof["replay"]["candidate"]["replayed_pixel_sha256"] == inspect_docx_images(candidate)[0]["pixel_sha256"]


def test_empty_proof_does_not_upgrade_same_source_or_size(example):
    report = verify(example, [])
    assert report["verified_equivalences"] == 0 and report["pending_equivalences"] == 1


def test_changed_source_is_pending(example):
    _, source, _, _, _ = example
    with Image.open(source) as original:
        image = original.copy()
    image.putpixel((0, 0), (255, 255, 255)); image.save(source)
    report = verify(example)
    assert report["verified_equivalences"] == 0
    assert "原件SHA" in report["images"][0]["reason"]


def test_same_dimensions_and_almost_same_content_are_not_proof(example):
    _, _, _, candidate, proof = example
    wrong = Image.new("RGB", (80, 64), "white")
    buffer = io.BytesIO(); wrong.save(buffer, "PNG"); save_docx(candidate, [buffer.getvalue()])
    proof["candidate_asset_sha256"] = inspect_docx_images(candidate)[0]["asset_sha256"]
    report = verify(example)
    assert report["verified_equivalences"] == 0
    assert "完整像素" in report["images"][0]["reason"]


@pytest.mark.parametrize("field,value", [("candidate_index", True), ("reference_index", False),
    ("candidate_index", 5), ("source_page", 2), ("source_page", True),
    ("source_file", "../original.png"), ("source_file", "/private/tmp/original.png"),
    ("candidate_asset_sha256", "0" * 64), ("source_sha256", "0" * 64)])
def test_identity_page_path_and_bool_boundaries(example, field, value):
    proof = example[-1]
    proof[field] = value
    assert verify(example)["verified_equivalences"] == 0


def test_unknown_transform_steps_and_reference_answer_fields_are_rejected(example):
    proof = example[-1]
    proof["candidate_transform"]["after_crop"] = [0, 0, 5, 5]
    assert verify(example)["verified_equivalences"] == 0
    del proof["candidate_transform"]["after_crop"]
    proof["match"] = True
    assert verify(example)["verified_equivalences"] == 0


def test_repeated_occurrence_cannot_be_consumed_twice(example):
    proof = example[-1]
    report = verify(example, [proof, deepcopy(proof)])
    assert report["verified_equivalences"] == 0 and report["pending_equivalences"] == 1


@pytest.mark.parametrize("display", ["crop", "flip", "rotate", "anchor"])
def test_asset_equality_does_not_ignore_docx_visible_transforms(example, display):
    _, _, _, candidate, _ = example
    doc = Document(candidate)
    if display == "crop":
        fill = next(doc.element.body.iter(qn("pic:blipFill")))
        crop = OxmlElement("a:srcRect"); crop.set("l", "30000"); fill.append(crop)
    elif display in {"flip", "rotate"}:
        transform = next(doc.element.body.iter(qn("a:xfrm")))
        transform.set("flipH" if display == "flip" else "rot", "1" if display == "flip" else "5400000")
    else:
        next(doc.element.body.iter(qn("wp:inline"))).tag = qn("wp:anchor")
    doc.save(candidate)
    report = verify(example)
    assert report["verified_equivalences"] == 0
    assert any(word in report["images"][0]["reason"] for word in ["裁剪", "旋转", "镜像", "inline"])


def test_manifest_is_bound_to_both_actual_docx_files(example):
    _, _, reference, candidate, proof = example
    manifest = {"schema_version": "1.0.0", "reference_docx_sha256": digest(reference),
                "candidate_docx_sha256": digest(candidate), "proofs": [proof]}
    assert verify(example, manifest)["verified_equivalences"] == 1
    manifest["reference_docx_sha256"] = "0" * 64
    with pytest.raises(EquivalenceError, match="DOCX SHA"):
        verify(example, manifest)


@pytest.mark.parametrize("style_case", ["character_based_on", "paragraph_based_on", "unknown", "cycle"])
def test_style_inheritance_cannot_hide_an_asset_and_still_match(example, style_case):
    _, _, _, candidate, _ = example
    doc = Document(candidate)
    paragraph = next(p for p in doc.paragraphs if any(r._r.findall('.//' + qn('w:drawing')) for r in p.runs))
    run = next(r for r in paragraph.runs if r._r.findall('.//' + qn('w:drawing')))
    kind = WD_STYLE_TYPE.PARAGRAPH if style_case == "paragraph_based_on" else WD_STYLE_TYPE.CHARACTER
    base = doc.styles.add_style("HiddenEvidenceBase", kind)
    derived = doc.styles.add_style("DerivedEvidence", kind)
    derived.base_style = base
    if style_case in {"character_based_on", "paragraph_based_on"}:
        base.font.hidden = True
    if style_case == "paragraph_based_on":
        paragraph.style = derived
    else:
        run.style = derived
    if style_case == "unknown":
        run._r.get_or_add_rPr().find(qn("w:rStyle")).set(qn("w:val"), "MissingEvidenceStyle")
    elif style_case == "cycle":
        parent = OxmlElement("w:basedOn"); parent.set(qn("w:val"), derived.style_id); base.element.append(parent)
    doc.save(candidate)
    assert inspect_docx_images(candidate)[0]["display_pending_reason"]
    report = verify(example)
    assert report["verified_equivalences"] == 0


@pytest.mark.parametrize("native_rotation", [0, 90])
def test_pdf_matrix_rotation_and_intermediate_jpeg_are_explicitly_replayed(tmp_path, native_rotation):
    import pymupdf
    source = tmp_path / "original.pdf"
    pdf = pymupdf.open(); page = pdf.new_page(width=119.3, height=103.7)
    page.draw_rect((7.4, 9.2, 90.8, 80.6), color=(0.1, 0.3, 0.8), fill=(0.8, 0.5, 0.1))
    page.insert_text((13.28, 67.91), "Exact source 2026", fontsize=9)
    page.set_rotation(native_rotation)
    pdf.save(source); pdf.close()
    pdf = pymupdf.open(source)
    def raw_image(matrix):
        pix = pdf[0].get_pixmap(matrix=matrix, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    render_scale = min(3, 300 / max(pdf[0].rect.width, pdf[0].rect.height))
    ref_image = raw_image(pymupdf.Matrix(render_scale, render_scale).prerotate(90))
    ref_blob = io.BytesIO(); ref_image.save(ref_blob, "PNG")
    original = raw_image(pymupdf.Matrix(185 / 72, 185 / 72))
    intermediate = io.BytesIO(); original.save(intermediate, "JPEG", quality=82, optimize=True)
    decoded = Image.open(io.BytesIO(intermediate.getvalue())).convert("RGB")
    candidate_blob = io.BytesIO(); decoded.save(candidate_blob, "JPEG", quality=62, optimize=True)
    pdf.close()
    reference, candidate = tmp_path / "reference.docx", tmp_path / "candidate.docx"
    save_docx(reference, [ref_blob.getvalue()]); save_docx(candidate, [candidate_blob.getvalue()])
    candidate_transform = {"backend": "pymupdf", "dpi": 185,
        "intermediate_encode": jpeg(1, 1, 82)["encode"], "encode": jpeg(1, 1, 62)["encode"]}
    proof = {"reference_index": 0, "reference_asset_sha256": inspect_docx_images(reference)[0]["asset_sha256"],
        "candidate_index": 0, "candidate_asset_sha256": inspect_docx_images(candidate)[0]["asset_sha256"],
        "source_file": source.name, "source_sha256": digest(source), "source_page": 1, "source_region": None,
        "reference_transform": {"backend": "pymupdf", "dpi": 216, "render_max_dimension": 300, "render_rotate": 90, "encode": {"format": "PNG"}},
        "candidate_transform": candidate_transform}
    report = verify_equivalences(reference, candidate, [proof], package_root=tmp_path)
    assert report["verified_equivalences"] == 1
    if native_rotation:
        proof["source_region"] = [0, 0, 20, 20]
        assert verify_equivalences(reference, candidate, [proof], package_root=tmp_path)["verified_equivalences"] == 0
        proof["source_region"] = None
    del candidate_transform["intermediate_encode"]
    assert verify_equivalences(reference, candidate, [proof], package_root=tmp_path)["verified_equivalences"] == 0
