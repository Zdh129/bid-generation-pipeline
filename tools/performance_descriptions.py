"""Format reviewed contract equipment descriptions without inferring facts.

This pure formatter does not approve evidence or read files. Its caller supplies
source-reviewed observations, retaining the original title and complete raw
inventory separately. Provider-generated candidates must pass local review
before entering that trusted project configuration.
"""
from __future__ import annotations

from decimal import Decimal
import re


def _text(value) -> str:
    if type(value) is not str or not value.strip() or value != value.strip():
        raise ValueError("A source description cell must be a nonempty literal string")
    return value


def integer_count(raw) -> str:
    """Keep an exact positive integer; never round or treat bool as a count."""
    if type(raw) is not str or not re.fullmatch(r"[1-9][0-9]*(?:\.0+)?", raw):
        raise ValueError("Item count must be its printed positive integer decimal string")
    return str(int(Decimal(raw)))


def _instrument_category(raw: str) -> str:
    # Finite, complete instrument names only; all modifiers remain in the
    # caller's raw inventory. Never apply these replacements to arbitrary text.
    return {
        "分析天平": "分析天平", "超微量分析天平": "分析天平",
        "台式PH计": "pH计", "PH计": "pH计", "pH计": "pH计",
        "卡尔费休水份仪": "卡尔费休水分仪",
        "卡尔费休水分仪": "卡尔费休水分仪",
    }.get(raw, raw)


def compose_contract_equipment_summary(title: str, observation: dict) -> str:
    """Append a descriptive equipment summary to the unchanged legal title."""
    title = _text(title)
    if not isinstance(observation, dict):
        raise ValueError("A reviewed equipment observation must be an object")
    kind = observation.get("kind")
    if kind == "multiple_instrument_categories":
        inventory = observation.get("instrument_names_in_source_order")
        if not isinstance(inventory, list) or not inventory:
            raise ValueError("A category summary needs the complete reviewed main-instrument inventory")
        categories, previous_page, previous_group = [], 0, 0
        for item in inventory:
            if not isinstance(item, dict):
                raise ValueError("Invalid instrument inventory row")
            page, group = item.get("page"), item.get("group_number")
            if (type(page) is not int or type(group) is not int or page < previous_page
                    or page < 1 or group <= previous_group):
                raise ValueError("Instrument inventory must retain its original page and group order")
            category = _instrument_category(_text(item.get("raw_name")))
            if item.get("category", category) != category:
                raise ValueError("An arbitrary category cannot override a source instrument name")
            if category not in categories:
                categories.append(category)
            previous_page, previous_group = page, group
        description = "、".join(categories[:4]) + ("等" if len(categories) > 4 else "")
    else:
        cells = observation.get("cells")
        if not isinstance(cells, dict):
            raise ValueError("Equipment summary needs reviewed source cells")
        name = cells.get("产品名称")
        if name is None:
            project_name = observation.get("official_project_name")
            if not isinstance(project_name, dict) or project_name.get("label") != "项目名称":
                raise ValueError("Missing source product or explicit original project name")
            name = project_name.get("value")
        name = _text(name)
        classifier = cells.get("单位") or cells.get("计量单位")
        if classifier is None:
            if ("source_classifier" not in observation or observation["source_classifier"] is not None
                    or not observation.get("quantity_basis")):
                raise ValueError("A grammatical classifier must remain distinct from an absent source unit")
            classifier = observation.get("public_classifier")
        if classifier not in {"台", "套"}:
            raise ValueError("Unknown source or grammatical equipment classifier")
        count = integer_count(cells.get("数量")) + classifier
        if kind == "manufacturer_then_model":
            details = [_text(cells.get("厂家")) + " " + _text(cells.get("规格/型号"))]
        elif kind == "model_then_manufacturer":
            details = [_text(cells.get("规格型号")), _text(cells.get("生产厂家"))]
        elif kind == "combined_brand_model":
            details = [_text(cells.get("品牌型号规格及主要技术参数"))]
        else:
            raise ValueError("Unknown equipment-summary mode")
        description = "，".join([name, *details, count])
    return title + "（" + description + "）"
