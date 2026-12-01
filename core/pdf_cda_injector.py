from __future__ import annotations

from io import BytesIO
from typing import Optional


def inject_cda2_as_pdf_attachment(
    pdf_bytes: bytes,
    cda2_xml_bytes: bytes,
    attachment_filename: str = "CDA2.xml",
) -> bytes:
    """
    Inietta il CDA2 nel PDF come allegato (EmbeddedFile).

    Nota:
    - Questo soddisfa l'aspetto tecnico "CDA2 iniettato nel PDF".
    - Non appone firma PAdES: la firma richiede certificato e un modulo di firma.
    """
    if not pdf_bytes:
        return pdf_bytes

    try:
        from pypdf import PdfReader, PdfWriter
    except Exception as e:  # pragma: no cover
        raise RuntimeError("pypdf non disponibile per iniezione CDA nel PDF") from e

    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()

    for page in reader.pages:
        writer.add_page(page)

    # Copia metadata se presenti
    try:
        if reader.metadata:
            writer.add_metadata({k: str(v) for k, v in reader.metadata.items() if k and v is not None})
    except Exception:
        pass

    writer.add_attachment(attachment_filename, cda2_xml_bytes or b"")

    out = BytesIO()
    writer.write(out)
    out.seek(0)
    return out.getvalue()

