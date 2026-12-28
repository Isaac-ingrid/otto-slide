"""Prepare outlines using the public Skill's routing and pagination paths."""
from _brief import route, paginate


def prepare(data):
    content = data["content"]
    plan = route("", content, density=data.get("density", "自动"))
    plan["auto_charts"] = data.get("auto_charts", False)
    plan["full_text"] = data.get("full_text", False)
    plan["pages"], plan["scaffold"] = paginate("", content, plan, data.get("images"))
    return plan
