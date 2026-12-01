from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional
import xml.etree.ElementTree as ET


def _d(v: Decimal | int | float | str) -> Decimal:
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v))


def _money(v: Decimal | int | float | str) -> str:
    q = _d(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{q:.2f}"


@dataclass(frozen=True)
class FatturaPAIssuer:
    denominazione: str
    piva: str
    cf: Optional[str] = None
    pec: Optional[str] = None
    email: Optional[str] = None
    telefono: Optional[str] = None
    regime_fiscale: str = "RF19"
    indirizzo: str = ""
    cap: str = ""
    comune: str = ""
    provincia: str = ""
    nazione: str = "IT"


@dataclass(frozen=True)
class FatturaPARecipient:
    denominazione: str
    cf: Optional[str] = None
    piva: Optional[str] = None
    indirizzo: str = ""
    cap: str = ""
    comune: str = ""
    provincia: str = ""
    nazione: str = "IT"
    codice_destinatario: str = "0000000"
    pec: Optional[str] = None


@dataclass(frozen=True)
class FatturaPALine:
    descrizione: str
    quantita: Decimal
    prezzo_unitario: Decimal
    aliquota_iva: Decimal = Decimal("0.00")
    natura: Optional[str] = "N4"


@dataclass(frozen=True)
class FatturaPA:
    numero: str
    data: date
    issuer: FatturaPAIssuer
    recipient: FatturaPARecipient
    lines: List[FatturaPALine]
    valuta: str = "EUR"
    causale: Optional[str] = None


@dataclass(frozen=True)
class DatiBonificoProforma:
    """Coordinate e note per copia proforma / bonifico (PDF paziente, non SDI)."""
    intestatario: str = ""
    iban: str = ""
    bic_swift: str = ""
    banca: str = ""
    causale: str = ""
    note_pagamento: str = ""


def build_fatturapa_xml(invoice: FatturaPA) -> bytes:
    """
    Genera un XML FatturaPA (struttura minimale) per export/interop con intermediari.
    Non sostituisce la validazione SDI né la firma digitale richiesta da alcuni canali.
    """
    ns = "http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2"
    p = "{%s}" % ns
    ET.register_namespace("p", ns)

    root = ET.Element(p + "FatturaElettronica", attrib={"versione": "FPR12"})

    # Header
    header = ET.SubElement(root, p + "FatturaElettronicaHeader")
    dte = ET.SubElement(header, p + "DatiTrasmissione")
    idt = ET.SubElement(dte, p + "IdTrasmittente")
    ET.SubElement(idt, p + "IdPaese").text = "IT"
    ET.SubElement(idt, p + "IdCodice").text = (invoice.issuer.piva or "").replace("IT", "").strip()
    ET.SubElement(dte, p + "ProgressivoInvio").text = invoice.numero[-10:].replace("/", "").replace("-", "")[:10] or "0000000001"
    ET.SubElement(dte, p + "FormatoTrasmissione").text = "FPR12"
    ET.SubElement(dte, p + "CodiceDestinatario").text = invoice.recipient.codice_destinatario or "0000000"
    if invoice.recipient.pec:
        ET.SubElement(dte, p + "PECDestinatario").text = invoice.recipient.pec
    # Contatti trasmittente (opzionali) — spesso richiesti dagli intermediari per contatti tecnici
    if invoice.issuer.email or invoice.issuer.telefono:
        ct = ET.SubElement(dte, p + "ContattiTrasmittente")
        if invoice.issuer.telefono:
            ET.SubElement(ct, p + "Telefono").text = invoice.issuer.telefono
        if invoice.issuer.email:
            ET.SubElement(ct, p + "Email").text = invoice.issuer.email

    cp = ET.SubElement(header, p + "CedentePrestatore")
    anag_cp = ET.SubElement(cp, p + "DatiAnagrafici")
    idf = ET.SubElement(anag_cp, p + "IdFiscaleIVA")
    ET.SubElement(idf, p + "IdPaese").text = "IT"
    ET.SubElement(idf, p + "IdCodice").text = invoice.issuer.piva
    if invoice.issuer.cf:
        ET.SubElement(anag_cp, p + "CodiceFiscale").text = invoice.issuer.cf
    anagrafica = ET.SubElement(ET.SubElement(anag_cp, p + "Anagrafica"), p + "Denominazione")
    anagrafica.text = invoice.issuer.denominazione
    ET.SubElement(anag_cp, p + "RegimeFiscale").text = invoice.issuer.regime_fiscale
    sede_cp = ET.SubElement(cp, p + "Sede")
    ET.SubElement(sede_cp, p + "Indirizzo").text = invoice.issuer.indirizzo or "N/D"
    ET.SubElement(sede_cp, p + "CAP").text = invoice.issuer.cap or "00000"
    ET.SubElement(sede_cp, p + "Comune").text = invoice.issuer.comune or "N/D"
    if invoice.issuer.provincia:
        ET.SubElement(sede_cp, p + "Provincia").text = invoice.issuer.provincia
    ET.SubElement(sede_cp, p + "Nazione").text = invoice.issuer.nazione or "IT"
    # Contatti cedente/prestatore (opzionali)
    if invoice.issuer.telefono or invoice.issuer.email or invoice.issuer.pec:
        cont = ET.SubElement(cp, p + "Contatti")
        if invoice.issuer.telefono:
            ET.SubElement(cont, p + "Telefono").text = invoice.issuer.telefono
        if invoice.issuer.email:
            ET.SubElement(cont, p + "Email").text = invoice.issuer.email
        # In tracciato FatturaPA non esiste un campo PEC specifico nei Contatti; la valorizziamo in Email se manca.
        if invoice.issuer.pec and not invoice.issuer.email:
            ET.SubElement(cont, p + "Email").text = invoice.issuer.pec

    cc = ET.SubElement(header, p + "CessionarioCommittente")
    anag_cc = ET.SubElement(cc, p + "DatiAnagrafici")
    if invoice.recipient.piva:
        idf2 = ET.SubElement(anag_cc, p + "IdFiscaleIVA")
        ET.SubElement(idf2, p + "IdPaese").text = "IT"
        ET.SubElement(idf2, p + "IdCodice").text = invoice.recipient.piva
    if invoice.recipient.cf:
        ET.SubElement(anag_cc, p + "CodiceFiscale").text = invoice.recipient.cf
    ET.SubElement(ET.SubElement(anag_cc, p + "Anagrafica"), p + "Denominazione").text = invoice.recipient.denominazione
    sede_cc = ET.SubElement(cc, p + "Sede")
    ET.SubElement(sede_cc, p + "Indirizzo").text = invoice.recipient.indirizzo or "N/D"
    ET.SubElement(sede_cc, p + "CAP").text = invoice.recipient.cap or "00000"
    ET.SubElement(sede_cc, p + "Comune").text = invoice.recipient.comune or "N/D"
    if invoice.recipient.provincia:
        ET.SubElement(sede_cc, p + "Provincia").text = invoice.recipient.provincia
    ET.SubElement(sede_cc, p + "Nazione").text = invoice.recipient.nazione or "IT"

    # Body
    body = ET.SubElement(root, p + "FatturaElettronicaBody")
    dgc = ET.SubElement(body, p + "DatiGenerali")
    dgd = ET.SubElement(dgc, p + "DatiGeneraliDocumento")
    ET.SubElement(dgd, p + "TipoDocumento").text = "TD01"
    ET.SubElement(dgd, p + "Divisa").text = invoice.valuta
    ET.SubElement(dgd, p + "Data").text = invoice.data.isoformat()
    ET.SubElement(dgd, p + "Numero").text = invoice.numero
    if invoice.causale:
        ET.SubElement(dgd, p + "Causale").text = invoice.causale

    beni = ET.SubElement(body, p + "DatiBeniServizi")
    imponibile_tot = Decimal("0.00")
    imposta_tot = Decimal("0.00")

    for i, line in enumerate(invoice.lines, start=1):
        dett = ET.SubElement(beni, p + "DettaglioLinee")
        ET.SubElement(dett, p + "NumeroLinea").text = str(i)
        ET.SubElement(dett, p + "Descrizione").text = line.descrizione[:1000]
        ET.SubElement(dett, p + "Quantita").text = str(_d(line.quantita).quantize(Decimal("0.01")))
        ET.SubElement(dett, p + "PrezzoUnitario").text = _money(line.prezzo_unitario)
        prezzo_tot = (_d(line.quantita) * _d(line.prezzo_unitario)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        ET.SubElement(dett, p + "PrezzoTotale").text = _money(prezzo_tot)
        ET.SubElement(dett, p + "AliquotaIVA").text = _money(line.aliquota_iva)
        if _d(line.aliquota_iva) == Decimal("0.00") and line.natura:
            ET.SubElement(dett, p + "Natura").text = line.natura
        imponibile_tot += prezzo_tot
        imposta_tot += (prezzo_tot * _d(line.aliquota_iva) / Decimal("100.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    riepilogo = ET.SubElement(beni, p + "DatiRiepilogo")
    ET.SubElement(riepilogo, p + "AliquotaIVA").text = _money(Decimal("0.00"))
    if imposta_tot == Decimal("0.00"):
        ET.SubElement(riepilogo, p + "Natura").text = "N4"
    ET.SubElement(riepilogo, p + "ImponibileImporto").text = _money(imponibile_tot)
    ET.SubElement(riepilogo, p + "Imposta").text = _money(imposta_tot)
    ET.SubElement(riepilogo, p + "EsigibilitaIVA").text = "I"

    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return xml_bytes


# Dicitura per opposizione assistito al tracciato TS (D.M. 31/07/2015 art. 3) — ricevuta/documento al paziente
RICEVUTA_TESTO_OPPOSIZIONE_TS = (
    "Fattura non trasmessa al Sistema TS ai fini della predisposizione del 730 precompilato, "
    "per opposizione dell'assistito ai sensi dell'art. 3 D.M. 31/07/2015."
)


def build_ricevuta_pdf_bytes(
    invoice: FatturaPA,
    titolo_documento: str = "Ricevuta di prestazione",
    titolo_emittente: str = "Studio / professionista",
    titolo_destinatario: str = "Paziente",
    titolo_riquadro: str = "Dettaglio documento",
    is_proforma: bool = False,
    dati_bonifico: Optional[DatiBonificoProforma] = None,
    riepilogo_rows: Optional[list[list[str]]] = None,
    opposizione_ts: bool = False,
) -> bytes:
    """
    PDF non FatturaPA: documento per il paziente (nessun invio SDI da questo file).
    Coerente con gli importi calcolati sulle righe come in build_fatturapa_xml.

    Se `riepilogo_rows` è valorizzato (es. scorporo INPS + bollo), l'elenco testuale delle
    righe non viene ripetuto sopra la tabella per evitare duplicazioni: resta solo il riepilogo.
    Con una sola unità, le righe mostrate usano il formato compatto «Descrizione — €…».

    Ordine contenuti: titolo → numero/data documento → emittente → destinatario → importi;
    la nota legale (non FatturaPA / XML) è in chiusura.
    """
    from html import escape
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    imponibile_tot = Decimal("0.00")
    imposta_tot = Decimal("0.00")
    righe_html: List[str] = []
    for line in invoice.lines:
        prezzo_tot = (_d(line.quantita) * _d(line.prezzo_unitario)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        imponibile_tot += prezzo_tot
        imposta_tot += (prezzo_tot * _d(line.aliquota_iva) / Decimal("100.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        desc = escape((line.descrizione or "")[:500])
        q = _d(line.quantita)
        pu = _d(line.prezzo_unitario)
        # Una sola unità: niente "q.tà 1 × … = …" (INPS, bollo, voci fisse)
        if q == Decimal("1"):
            righe_html.append(f"{desc} — €{_money(prezzo_tot)}")
        else:
            righe_html.append(
                f"{desc} — q.tà {_money(q)} × €{_money(pu)} = €{_money(prezzo_tot)}"
            )

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    try:
        styles["Heading4"].keepWithNext = 1
        styles["Heading3"].keepWithNext = 1
    except Exception:
        pass
    if is_proforma:
        disc = (
            "<i>Proforma / richiesta di pagamento per il paziente: non è una fattura elettronica, non è FatturaPA e non sostituisce consulenza fiscale. "
            "Utile per saldo differito o bonifico. Per fattura elettronica e invio SDI usare l’export XML FatturaPA dall’app.</i>"
        )
    else:
        disc = (
            "<i>Ricevuta/documento per il paziente: non è una FatturaPA e non sostituisce consulenza fiscale. "
            "Per fattura elettronica e invio SDI usare l’export XML FatturaPA dall’app.</i>"
        )

    story = []
    story.append(Paragraph(f"<b>{escape(titolo_documento)}</b>", styles["Title"]))
    story.append(Spacer(1, 10))

    em = invoice.issuer
    rc = invoice.recipient

    # Dati documento (numero/data) prima di emittente e destinatario
    story.append(Paragraph(f"<b>{escape(titolo_riquadro)}</b>", styles["Heading4"]))
    story.append(
        Paragraph(
            f"Numero: <b>{escape(invoice.numero)}</b> &nbsp; Data: <b>{invoice.data.isoformat()}</b>",
            styles["BodyText"],
        )
    )
    if invoice.causale:
        story.append(Paragraph(f"Causale: {escape(invoice.causale)}", styles["BodyText"]))

    story.append(Spacer(1, 10))
    story.append(Paragraph(f"<b>{escape(titolo_emittente)}</b>", styles["Heading4"]))
    story.append(
        Paragraph(
            f"{escape(em.denominazione)}<br/>P.IVA {escape(em.piva or '—')}"
            + (f"<br/>CF {escape(em.cf)}" if em.cf else "")
            + f"<br/>{escape(em.indirizzo or '')} — {escape(em.cap or '')} {escape(em.comune or '')} ({escape(em.provincia or '')})",
            styles["BodyText"],
        )
    )

    story.append(Spacer(1, 8))
    story.append(Paragraph(f"<b>{escape(titolo_destinatario)}</b>", styles["Heading4"]))
    id_cli = []
    if rc.cf:
        id_cli.append(f"CF {escape(rc.cf)}")
    if rc.piva:
        id_cli.append(f"P.IVA {escape(rc.piva)}")
    id_cli_s = " · ".join(id_cli) if id_cli else ""
    story.append(
        Paragraph(
            f"{escape(rc.denominazione)}<br/>{id_cli_s}<br/>"
            f"{escape(rc.indirizzo or '')} — {escape(rc.cap or '')} {escape(rc.comune or '')}",
            styles["BodyText"],
        )
    )

    story.append(Spacer(1, 6))
    # Se c'è già un riepilogo tabellare (es. INPS + bollo), non ripetere le stesse voci nell'elenco sopra
    if riepilogo_rows is None:
        for riga in righe_html:
            story.append(Paragraph(riga, styles["BodyText"]))
            story.append(Spacer(1, 2))

    data_tbl = (
        riepilogo_rows
        if riepilogo_rows is not None
        else [
            ["Imponibile €", _money(imponibile_tot)],
            ["IVA €", _money(imposta_tot)],
            ["Totale €", _money(imponibile_tot + imposta_tot)],
        ]
    )
    tbl = Table(data_tbl, colWidths=[doc.width * 0.55, doc.width * 0.45])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -2), colors.HexColor("#f1f5f9")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e2e8f0")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ]
        )
    )
    story.append(Spacer(1, 8))
    story.append(tbl)

    if opposizione_ts:
        story.append(Spacer(1, 10))
        story.append(
            Paragraph(
                f"<b>{escape(RICEVUTA_TESTO_OPPOSIZIONE_TS)}</b>",
                styles["BodyText"],
            )
        )

    db = dati_bonifico
    bonifico_any = bool(
        db
        and any(
            (x or "").strip()
            for x in (
                db.intestatario,
                db.iban,
                db.bic_swift,
                db.banca,
                db.causale,
                db.note_pagamento,
            )
        )
    )
    if is_proforma or bonifico_any:
        story.append(Spacer(1, 10))
        story.append(Paragraph("<b>Pagamento e coordinate bancarie</b>", styles["Heading4"]))
        if db and (db.note_pagamento or "").strip():
            story.append(Paragraph(escape((db.note_pagamento or "").strip()), styles["BodyText"]))
            story.append(Spacer(1, 4))
        if db:
            if (db.intestatario or "").strip():
                story.append(
                    Paragraph(f"Intestatario conto: <b>{escape(db.intestatario.strip())}</b>", styles["BodyText"])
                )
            if (db.iban or "").strip():
                iban_s = "".join((db.iban or "").split()).upper()
                story.append(Paragraph(f"IBAN: <b>{escape(iban_s)}</b>", styles["BodyText"]))
            if (db.banca or "").strip():
                story.append(Paragraph(f"Banca: {escape(db.banca.strip())}", styles["BodyText"]))
            if (db.bic_swift or "").strip():
                story.append(Paragraph(f"BIC/SWIFT: {escape(db.bic_swift.strip())}", styles["BodyText"]))
            if (db.causale or "").strip():
                story.append(Paragraph(f"Causale bonifico: {escape(db.causale.strip())}", styles["BodyText"]))
        if is_proforma and not bonifico_any:
            story.append(
                Paragraph(
                    "<i>Nessuna coordinata bancaria indicata: compila il modulo nell’app prima di generare il PDF.</i>",
                    styles["BodyText"],
                )
            )

    story.append(Spacer(1, 14))
    story.append(Paragraph(disc, styles["BodyText"]))

    doc.build(story)
    return buf.getvalue()

