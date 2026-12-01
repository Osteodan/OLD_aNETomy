"""Flowable ReportLab: un solo punto di import per Paragraph (evita NameError su deploy parziali)."""

# Re-export keep helpers so UI PDF builders share the same orphan-chapter rule.
from core.pdf_keep import (  # noqa: F401
    append_kept_chapter,
    ensure_keep_with_next,
    keep_chapter_start,
)


def rl_paragraph(text, style):
    """Paragraph ReportLab con import sempre locale."""
    from reportlab.platypus import Paragraph

    return Paragraph(text, style)
