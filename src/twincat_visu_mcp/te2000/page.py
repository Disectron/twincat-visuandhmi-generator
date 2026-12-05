"""Page model for TE2000 files (.view / .content / .usercontrol / .partial).

parse_text()  source -> tree of Control / Script / Raw nodes. Tolerant: never raises on bad markup.
emit()        tree -> source in the format the TE2000 Designer writes:
                <div id="X" data-tchmi-type="T" attr="v">
                <script data-tchmi-target-attribute="data-tchmi-y" type="application/json">
                { indented JSON, two spaces }
                </script>
                ...children...
                </div>
semantic()    order-preserving plain structure used to prove a round trip (parse -> emit -> parse) loses nothing.

Anything that is not a control or a control's JSON script block (for example the free HTML inside a
TcHmiHtmlHost) is kept verbatim as a Raw node.

Version history
  1.0  2026-12-05  First version, replaces the flat parser in parse.py for all new code.
"""

from __future__ import annotations

import bisect
import html
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterator, Optional, Union

EXT = (".view", ".content", ".usercontrol", ".partial")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
TARGET = "data-tchmi-target-attribute"


@dataclass
class Script:
    """A <script data-tchmi-target-attribute="..." type="application/json"> block of a control."""
    target: str
    raw: str                       # text exactly as found between the tags
    line: int = 0
    attrs: dict[str, str] = field(default_factory=dict)
    value: Any = None
    valid: bool = False            # True when raw parsed as JSON
    empty: bool = False            # True when the block has no content (the Designer writes these)

    @classmethod
    def of(cls, target: str, value: Any) -> "Script":
        return cls(target, json.dumps(value, indent=2, ensure_ascii=False), 0,
                   {TARGET: target, "type": "application/json"}, value, True)


@dataclass
class Raw:
    """Verbatim markup or text that is not a control (HtmlHost content, comments, stray text)."""
    text: str
    line: int = 0
    comment: bool = False


@dataclass
class Control:
    attrs: dict[str, str]                                   # all attributes incl. id and data-tchmi-type, in file order
    line: int = 0
    items: list[Union["Control", Script, Raw]] = field(default_factory=list)
    parent: Optional["Control"] = None

    @property
    def type(self) -> str:
        return self.attrs.get("data-tchmi-type", "")

    @property
    def stype(self) -> str:
        return self.type.rsplit(".", 1)[-1]

    @property
    def id(self) -> Optional[str]:
        return self.attrs.get("id") or None

    @property
    def label(self) -> str:
        return self.id or f"<{self.stype}@L{self.line}>"

    @property
    def scripts(self) -> list[Script]:
        return [i for i in self.items if isinstance(i, Script)]

    @property
    def children(self) -> list["Control"]:
        return [i for i in self.items if isinstance(i, Control)]

    @property
    def raws(self) -> list[Raw]:
        return [i for i in self.items if isinstance(i, Raw)]

    def script(self, target: str) -> Optional[Script]:
        return next((s for s in self.scripts if s.target == target), None)

    def walk(self) -> Iterator["Control"]:
        yield self
        for c in self.children:
            yield from c.walk()


@dataclass
class Page:
    path: str
    roots: list[Union[Control, Raw]]
    problems: list[str] = field(default_factory=list)       # structural oddities found while parsing

    @property
    def root(self) -> Optional[Control]:
        return next((r for r in self.roots if isinstance(r, Control)), None)

    def controls(self) -> Iterator[Control]:
        for r in self.roots:
            if isinstance(r, Control):
                yield from r.walk()

    @property
    def comments(self) -> int:
        n = sum(1 for r in self.roots if isinstance(r, Raw) and r.comment)
        return n + sum(1 for c in self.controls() for r in c.raws if r.comment)


class _Parser(HTMLParser):
    def __init__(self, src: str) -> None:
        super().__init__(convert_charrefs=False)
        self.src = src
        self.line_start = [0]
        for i, ch in enumerate(src):
            if ch == "\n":
                self.line_start.append(i + 1)
        self.roots: list[Union[Control, Raw]] = []
        self.stack: list[Control] = []
        self.script: Optional[Script] = None
        self.raw_depth = 0
        self.raw_start = 0
        self.raw_line = 0
        self.text_start: Optional[int] = None
        self.text_end = 0
        self.problems: list[str] = []

    # -- helpers
    def _off(self) -> int:
        line, col = self.getpos()
        return self.line_start[line - 1] + col

    def _add(self, node: Union[Control, Script, Raw]) -> None:
        if self.stack:
            self.stack[-1].items.append(node)
        elif isinstance(node, Script):
            self.problems.append(f"line {node.line}: script block outside any control")
        else:
            self.roots.append(node)

    def _flush_text(self) -> None:
        if self.text_start is not None:
            text = self.src[self.text_start:self.text_end]
            if text.strip():
                self._add(Raw(text.strip("\r\n"), bisect.bisect_right(self.line_start, self.text_start)))
            self.text_start = None

    def _text(self, raw_len: int) -> None:
        if self.script is not None or self.raw_depth:
            return
        off = self._off()
        if self.text_start is None:
            self.text_start = off
        self.text_end = off + raw_len

    # -- events
    def handle_starttag(self, tag, attrs):
        if self.script is not None:
            return
        if self.raw_depth:
            if tag not in VOID:
                self.raw_depth += 1
            return
        self._flush_text()
        a = {k: (v if v is not None else "") for k, v in attrs}
        line = self.getpos()[0]
        if tag == "div" and "data-tchmi-type" in a:
            c = Control(a, line, parent=self.stack[-1] if self.stack else None)
            self._add(c)
            self.stack.append(c)
        elif tag == "script" and self.stack and TARGET in a:
            self.script = Script(a.get(TARGET, ""), "", line, a)
        else:
            self.raw_start, self.raw_line = self._off(), line
            if tag in VOID:
                self._add(Raw(self.get_starttag_text() or "", line))
            else:
                self.raw_depth = 1

    def handle_startendtag(self, tag, attrs):
        if self.script is not None or self.raw_depth:
            return
        self._flush_text()
        self._add(Raw(self.get_starttag_text() or "", self.getpos()[0]))

    def handle_endtag(self, tag):
        if self.script is not None:
            if tag == "script":
                s = self.script
                self.script = None
                body = s.raw.strip()
                s.empty = not body
                try:
                    s.value, s.valid = json.loads(body), True
                except ValueError:
                    s.valid = False
                self._add(s)
            return
        if self.raw_depth:
            self.raw_depth -= 1
            if self.raw_depth == 0:
                end = self.src.find(">", self._off())
                end = len(self.src) if end < 0 else end + 1
                self._add(Raw(self.src[self.raw_start:end], self.raw_line))
            return
        self._flush_text()
        if tag == "div":
            if self.stack:
                self.stack.pop()
            else:
                self.problems.append(f"line {self.getpos()[0]}: closing </div> without an open control")

    def handle_data(self, data):
        if self.script is not None:
            self.script.raw += data
        else:
            self._text(len(data))

    def handle_entityref(self, name):
        if self.script is not None:
            self.script.raw += f"&{name};"
        else:
            self._text(len(name) + 2)

    def handle_charref(self, name):
        if self.script is not None:
            self.script.raw += f"&#{name};"
        else:
            self._text(len(name) + 3)

    def handle_comment(self, data):
        if self.script is not None or self.raw_depth:
            return
        self._flush_text()
        self._add(Raw(f"<!--{data}-->", self.getpos()[0], comment=True))

    def finish(self) -> None:
        self._flush_text()
        if self.raw_depth:
            self._add(Raw(self.src[self.raw_start:], self.raw_line))
            self.problems.append(f"line {self.raw_line}: unclosed HTML element inside a control")
        if self.script is not None:
            self.problems.append(f"line {self.script.line}: unclosed <script> block")
        for c in self.stack:
            self.problems.append(f"line {c.line}: control '{c.label}' is never closed")


def parse_text(text: str, name: str = "<memory>") -> Page:
    if text.startswith("﻿"):
        text = text[1:]
    p = _Parser(text)
    try:
        p.feed(text)
        p.close()
    except Exception as e:  # noqa: BLE001 - tolerant by design
        p.problems.append(f"parser stopped: {e}")
    p.finish()
    return Page(name, p.roots, p.problems)


def parse_file(path: Path) -> Page:
    return parse_text(path.read_text(encoding="utf-8-sig", errors="replace"), str(path))


# ----------------------------------------------------------------------------------------------- emit

def _attr(k: str, v: str) -> str:
    return f'{k}="{html.escape(v, quote=True)}"'


def _emit_script(s: Script) -> str:
    extra = {k: v for k, v in s.attrs.items() if k not in (TARGET, "type")}
    head = f'<script {_attr(TARGET, s.target)} type="{html.escape(s.attrs.get("type", "application/json"), quote=True)}"'
    head += "".join(" " + _attr(k, v) for k, v in extra.items()) + ">"
    body = json.dumps(s.value, indent=2, ensure_ascii=False) if s.valid else s.raw.strip("\r\n")
    if s.valid:
        # "<!--" followed by "<script" inside a script element puts a browser into a state in which the block's
        # own </script> is ignored and every control after it is swallowed (reproduced in Chromium, review B-F1);
        # "</script" would end the block early. \u003c is the same JSON value.
        body = re.sub(r"<(?=!--|/?script)", r"\\u003c", body, flags=re.I)
    return f"{head}\n{body}\n</script>\n"


def _emit_control(c: Control) -> str:
    out = "<div " + " ".join(_attr(k, v) for k, v in c.attrs.items()) + ">\n"
    for i in c.items:
        if isinstance(i, Control):
            out += _emit_control(i)
        elif isinstance(i, Script):
            out += _emit_script(i)
        else:
            out += i.text + "\n"
    return out + "</div>\n"


def emit(page: Page) -> str:
    out = ""
    for r in page.roots:
        out += _emit_control(r) if isinstance(r, Control) else r.text + "\n"
    return out.rstrip("\n")


# ------------------------------------------------------------------------------------------- semantic

def _norm_raw(t: str) -> str:
    return " ".join(t.split())


def semantic(page: Page) -> list[Any]:
    """Plain structure for equality checks: what the framework would see, ignoring whitespace/formatting."""
    def ctrl(c: Control) -> dict[str, Any]:
        items: list[Any] = []
        for i in c.items:
            if isinstance(i, Control):
                items.append(ctrl(i))
            elif isinstance(i, Script):
                items.append({"script": i.target, "value": i.value if i.valid else _norm_raw(i.raw),
                              "attrs": {k: v for k, v in i.attrs.items() if k != TARGET}})
            elif _norm_raw(i.text):
                items.append({"raw": _norm_raw(i.text)})
        return {"attrs": dict(c.attrs), "items": items}
    return [ctrl(r) if isinstance(r, Control) else {"raw": _norm_raw(r.text)} for r in page.roots
            if isinstance(r, Control) or _norm_raw(r.text)]
