"""Lessons store.

Packaged seed lessons (L1..L11 for te2000) are read-only. New lessons are added as
`pending` through the MCP tool. Changing a lesson's status (promote / reject) is
deliberately NOT exposed as an MCP tool - it is a CLI command a human runs.

Evidence rule (from the te2000-hmi-builder skill): only VERIFIED evidence (a working
file or a real Designer error) can become a hard rule. Promoting an INFERRED lesson
yields status 'suspected', which is shown but never enforced.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Optional

from ..config import data_dir
from .fsio import atomic_write_json, read_json
from .registry import BACKENDS, packaged_text

STATUSES = ("pending", "promoted", "suspected", "rejected")
EVIDENCE = ("VERIFIED", "INFERRED")
ID_PREFIX = {"te2000": "L", "tf1800": "F"}


def _store():
    return data_dir() / "lessons.json"


def _seed(backend: str) -> list[dict[str, Any]]:
    try:
        return json.loads(packaged_text(backend, "lessons_seed.json"))
    except (FileNotFoundError, ModuleNotFoundError):
        return []


def _user() -> list[dict[str, Any]]:
    return read_json(_store(), {"lessons": []})["lessons"]


def _num(lesson_id: str) -> int:
    m = re.search(r"(\d+)$", lesson_id)
    return int(m.group(1)) if m else 0


def list_lessons(backend: Optional[str] = None, status: Optional[str] = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for b in BACKENDS:
        if backend and b != backend:
            continue
        for s in _seed(b):
            out.append({**s, "backend": b, "origin": "seed"})
    for u in _user():
        if backend and u.get("backend") != backend:
            continue
        out.append({**u, "origin": "user"})
    if status:
        out = [x for x in out if x["status"] == status]
    return sorted(out, key=lambda x: (x["backend"], _num(x["id"])))


def _next_id(backend: str) -> str:
    nums = [_num(x["id"]) for x in list_lessons(backend)]
    return f"{ID_PREFIX[backend]}{(max(nums) if nums else 0) + 1}"


def add_pending(backend: str, title: str, wrong: str, right: str, evidence: str, source: str) -> dict[str, Any]:
    if backend not in BACKENDS:
        raise ValueError(f"Unknown backend '{backend}'. Use one of {BACKENDS}.")
    if evidence not in EVIDENCE:
        raise ValueError(f"evidence must be one of {EVIDENCE}.")
    norm = re.sub(r"\W+", " ", title).strip().lower()
    for x in list_lessons(backend):
        if x["status"] != "rejected" and re.sub(r"\W+", " ", x["title"]).strip().lower() == norm:
            raise ValueError(f"Duplicate of {x['id']} ('{x['title']}', {x['status']}). Edit or reject that one instead.")
    lesson = {
        "id": _next_id(backend),
        "backend": backend,
        "status": "pending",
        "title": title,
        "wrong": wrong,
        "right": right,
        "evidence": evidence,
        "source": source,
        "date": date.today().isoformat(),
    }
    data = read_json(_store(), {"lessons": []})
    data["lessons"].append(lesson)
    atomic_write_json(_store(), data)
    return lesson


def set_status(lesson_id: str, action: str) -> dict[str, Any]:
    """CLI-only. action: 'promote' | 'reject'. Seed lessons cannot be changed."""
    data = read_json(_store(), {"lessons": []})
    for x in data["lessons"]:
        if x["id"] == lesson_id:
            if action == "reject":
                x["status"] = "rejected"
            elif action == "promote":
                x["status"] = "promoted" if x["evidence"] == "VERIFIED" else "suspected"
            else:
                raise ValueError("action must be 'promote' or 'reject'.")
            x["decided"] = date.today().isoformat()
            atomic_write_json(_store(), data)
            return x
    if any(s["id"] == lesson_id for b in BACKENDS for s in _seed(b)):
        raise ValueError(f"{lesson_id} is a packaged lesson and cannot be changed here.")
    raise ValueError(f"No lesson '{lesson_id}'. Run: twincat-visu-mcp lessons")
