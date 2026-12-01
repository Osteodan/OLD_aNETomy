# -*- coding: utf-8 -*-
"""
Keep chapter / section headings with the start of their body in ReportLab PDFs.

Rule: never end a page with only a numbered/major chapter start (heading alone,
or heading + table header / spacer) while the body continues on the next page.
Prefer pushing the whole chapter start to the next page.
"""

from __future__ import annotations

from typing import Any, List, Optional, Sequence

__all__ = [
    "ensure_keep_with_next",
    "keep_chapter_start",
    "append_kept_chapter",
]


def _is_spacer(flowable: Any) -> bool:
    try:
        from reportlab.platypus import Spacer

        return isinstance(flowable, Spacer)
    except Exception:
        return type(flowable).__name__ == "Spacer"


def ensure_keep_with_next(style: Any, *, name_suffix: str = "Keep") -> Any:
    """
    Return a ParagraphStyle with ``keepWithNext=1``.

    If ``style`` already has keepWithNext truthy, returns it unchanged.
    Otherwise returns a shallow clone (new name) so callers can share bases safely.
    """
    if style is None:
        return style
    try:
        if int(getattr(style, "keepWithNext", 0) or 0):
            return style
    except (TypeError, ValueError):
        pass
    from reportlab.lib.styles import ParagraphStyle

    base_name = str(getattr(style, "name", None) or "Style")
    return ParagraphStyle(
        f"{base_name}{name_suffix}",
        parent=style,
        keepWithNext=1,
    )


def keep_chapter_start(
    heading: Any,
    *following: Any,
    min_follow: int = 1,
) -> List[Any]:
    """
    Glue ``heading`` to at least ``min_follow`` non-spacer body flowables.

    Leading spacers after the heading are included inside the KeepTogether so
    a title + empty gap cannot sit alone at the bottom of a page.

    Returns a list suitable for ``story.extend(...)``:
    ``[KeepTogether([...]), ...remaining flowables]``.
    """
    from reportlab.platypus import KeepTogether

    if heading is None:
        return [f for f in following if f is not None]

    parts: List[Any] = [heading]
    for f in following:
        if f is not None:
            parts.append(f)

    if len(parts) == 1:
        return parts

    keep: List[Any] = [parts[0]]
    body_kept = 0
    i = 1
    need = max(1, int(min_follow or 1))
    while i < len(parts):
        item = parts[i]
        keep.append(item)
        i += 1
        if not _is_spacer(item):
            body_kept += 1
            if body_kept >= need:
                break

    rest = parts[i:]
    return [KeepTogether(keep)] + rest


def append_kept_chapter(
    story: List[Any],
    heading: Any,
    *following: Any,
    min_follow: int = 1,
) -> None:
    """Append ``keep_chapter_start(...)`` onto an existing story list."""
    story.extend(keep_chapter_start(heading, *following, min_follow=min_follow))


def first_non_spacer(flowables: Sequence[Any]) -> Optional[Any]:
    """First non-spacer flowable in ``flowables``, or None."""
    for f in flowables:
        if f is not None and not _is_spacer(f):
            return f
    return None
