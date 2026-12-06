"""仓库内路径与项目信息加载。优先 config/*.json，否则用 example 文件。"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _load(root: Path, name: str) -> dict:
    override = os.environ.get(f"BID_{name.upper()}_CONFIG")
    candidates = (Path(override).expanduser().resolve(),) if override else (root / "config" / f"{name}.json", root / "config" / f"{name}.example.json")
    for cand in candidates:
        if cand.exists():
            data = json.loads(cand.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"配置必须为 JSON 对象：{cand}")
            return data
    if override:
        raise FileNotFoundError(f"配置文件不存在：{candidates[0]}")
    return {}


def load_paths(root: Path) -> dict:
    data = _load(root, "paths")
    out = {}
    for k, v in data.items():
        if k in {"comment", "$comment"} or not isinstance(v, str) or not v:
            continue
        p = Path(v)
        out[k] = str(p if p.is_absolute() else (root / p).resolve())
    return out


def load_project(root: Path) -> dict:
    defaults = {
        "project_name": "示例采购项目",
        "project_code": "EXAM-ZB-20260001",
        "package_no": "1",
        "bidder_name": "示例投标人有限公司",
        "addressee": "示例招标人有限公司",
        "package_ceiling": 100000.0,
        "delivery": "合同签订之后，接招标人通知之日起 30 日历日内完成供货，并通过验收",
        "warranty": "验收合格之日起 1 年",
    }
    data = _load(root, "project")
    defaults.update({k: v for k, v in data.items() if not str(k).startswith("$")})
    defaults["_configured_fields"] = sorted(data)
    profile = root / "work" / "entity_profile.json"
    if profile.is_file():
        from entity_source_bridge import merge_profile
        paths = load_paths(root)
        defaults = merge_profile(defaults, profile, Path(paths.get("package_root", root / "data")))
    return defaults


def validate_project(project: dict) -> list[str]:
    """真实项目不能继承公开示例的默认值；缺项在构建前集中报告。"""
    errors = []
    for field in ("project_name", "project_code", "package_no", "bidder_name", "addressee", "delivery", "warranty"):
        if "_configured_fields" in project and field not in project["_configured_fields"]:
            errors.append(f"项目字段 {field} 必须显式配置，不能继承示例默认值")
        value = project.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"项目字段 {field} 未填写")
        elif "示例" in value or value.startswith("EXAM-"):
            errors.append(f"项目字段 {field} 仍为示例值")
    ceiling = project.get("package_ceiling")
    if "_configured_fields" in project and "package_ceiling" not in project["_configured_fields"]:
        errors.append("package_ceiling 必须显式配置")
    if isinstance(ceiling, bool) or not isinstance(ceiling, (int, float)) or not (0 < ceiling < float('inf')):
        errors.append("package_ceiling 必须为正数且有限")
    return errors
