from __future__ import annotations

from pydantic import BaseModel


def render_markdown(model: BaseModel) -> str:
    name = type(model).__name__
    body = model.model_dump_json(indent=2)
    return f"## {name}\n\n```json\n{body}\n```\n"
