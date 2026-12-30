"""Local defaults. Only explicit preferences and an optional brand path persist."""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from _brief import NAMES, DENSITIES, MOTIONS, TRANSITIONS, STYLES_BY_NAME, units
from verify_contrast import contrast_ratio
from _series import warning

OPTIONS = {"style": STYLES_BY_NAME, "density": DENSITIES, "motion": MOTIONS, "transition": TRANSITIONS, "theme": NAMES}


def profile_path():
    return Path(os.environ.get("OTTO_SLIDE_HOME", Path.home()/".otto-slide"))/"preferences.json"


def read_defaults():
    file = profile_path()
    if not file.is_file():
        return {}
    values = json.loads(file.read_text("utf-8-sig"))
    if not isinstance(values, dict) or any(k not in OPTIONS and k != "brand" for k in values):
        raise ValueError("本地偏好格式错误，可用 --forget 清除")
    for k, options in OPTIONS.items():
        if k in values and values[k] not in options:
            raise ValueError(f"无效偏好 {k}")
    return values


def remember(values):
    file = profile_path()
    file.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf8", dir=file.parent, delete=False) as f:
        json.dump(values, f, ensure_ascii=False, indent=2)
    Path(f.name).replace(file)


def validate_brand(data):
    limits = {"name": 18, "footer": 40, "font": 48, "accent": 7, "logo": 260}
    if not isinstance(data, dict):
        raise ValueError("品牌文件必须是 JSON 对象")
    for k, v in data.items():
        if k not in limits or not isinstance(v, str) or not v.strip() or units(v) > limits[k]:
            raise ValueError(f"无效品牌字段 {k}")
    if not re.fullmatch(r"#[a-fA-F0-9]{6}", data.get("accent", "#000000")):
        raise ValueError("品牌色使用 #RRGGBB")
    if not re.fullmatch(r"[\w .-]+", data.get("font", "default")):
        raise ValueError("无效品牌字体")


def load_brand(path):
    data = json.loads(path.read_text("utf-8-sig"))
    validate_brand(data)
    if "logo" in data:
        logo = (path.parent/data["logo"]).resolve()
        if not logo.is_relative_to(path.parent.resolve()) or logo.suffix.lower() != ".png":
            raise ValueError("标志应为品牌目录下的 PNG")
        if logo.stat().st_size > 5_000_000 or not logo.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("请使用小于 5 MB 的 PNG")
        data["logo"] = str(logo)
    return data


def mix(start, end, amount):
    return "#" + "".join(f"{round(int(start[i:i+2],16)*(1-amount)+int(end[i:i+2],16)*amount):02X}"
                         for i in (1, 3, 5))


def apply_brand(theme, brand):
    color = brand.get("accent", theme["accent"])
    theme["mark"] = color
    theme["accent"] = next(mix(color, theme["ink"], i/20) for i in range(21)
                           if contrast_ratio(mix(color, theme["ink"], i/20), theme["bg"]) >= 4.5)
    theme["rule"] = mix(theme["bg"], theme["ink"], .2)
    # Badges and total rows share this fill. Keep both signs readable on it.
    foregrounds = (theme["accent"], warning(theme))
    for percent in range(9, -1, -1):
        theme["tint"] = mix(theme["bg"], theme["accent"], percent / 100)
        if all(contrast_ratio(color, theme["tint"]) >= 4.5 for color in foregrounds):
            break
    theme["brand"] = brand
