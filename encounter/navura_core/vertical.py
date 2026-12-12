"""Vertical registry (spec §16.1). A vertical registers once and the runtime, website
and Sheets mirror pick it up:

    register_vertical("encounter", build_graph, Brief, list(GATES))
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel


@dataclass(frozen=True)
class Vertical:
    name: str
    graph_builder: Callable[..., Any]  # (runtime) -> langgraph StateGraph (not compiled)
    intake_schema: type[BaseModel]
    gates: list[str]
    initial_state: Callable[..., dict] | None = None  # (runtime, episode_id) -> graph input
    extra: dict[str, Any] = field(default_factory=dict)


_registry: dict[str, Vertical] = {}


def register_vertical(name: str, graph_builder: Callable[..., Any], intake_schema: type[BaseModel],
                      gates: list[str], **kw: Any) -> Vertical:
    v = Vertical(name, graph_builder, intake_schema, list(gates), **kw)
    _registry[name] = v
    return v


def get_vertical(name: str) -> Vertical:
    if name not in _registry:
        importlib.import_module(f"verticals.{name}.graph")  # registers on import
    return _registry[name]


def list_verticals() -> list[str]:
    return sorted(_registry)
