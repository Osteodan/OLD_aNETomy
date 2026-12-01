from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional
import re
import xml.etree.ElementTree as ET


def _money_2(v: Decimal | int | float | str) -> str:
    q = Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    # TS richiede pattern con "." e due decimali
    return f"{q:.2f}"


def _sanitize_num_doc(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"[^A-Za-z0-9_./\\\-]", "_", s)[:20]
    return s or "ND"


@dataclass(frozen=True)
class TsVoceSpesa:
    tipo_spesa: str
    importo: Decimal
    flag_tipo_spesa: Optional[str] = None  # "1" o "2"
    natura_iva: Optional[str] = None
    aliquota_iva: Optional[str] = None  # "22.00"


@dataclass(frozen=True)
class TsDocumentoSpesa:
    piva_erogatore: str
    data_emissione: date
    dispositivo: int
    num_documento: str
    data_pagamento: date
    flag_operazione: str = "I"
    cf_cittadino: Optional[str] = None
    pagamento_tracciato: Optional[bool] = None
    tipo_documento: Optional[str] = "F"
    opposizione: Optional[bool] = None
    voci: List[TsVoceSpesa] = None


def build_ts_precompilata_xml(
    documenti: List[TsDocumentoSpesa],
    cf_proprietario: Optional[str] = None,
    codice_regione: Optional[str] = None,
    codice_asl: Optional[str] = None,
    codice_ssa: Optional[str] = None,
) -> bytes:
    """
    Genera XML conforme allo schema `730_precompilata.xsd` (kit Sistema TS).
    Root: <precompilata> con <proprietario> e N <documentoSpesa>.
    """
    root = ET.Element("precompilata")
    prop = ET.SubElement(root, "proprietario")
    if codice_regione:
        ET.SubElement(prop, "codiceRegione").text = codice_regione
    if codice_asl:
        ET.SubElement(prop, "codiceAsl").text = codice_asl
    if codice_ssa:
        ET.SubElement(prop, "codiceSSA").text = codice_ssa
    if cf_proprietario:
        ET.SubElement(prop, "cfProprietario").text = cf_proprietario

    for doc in documenti:
        d = ET.SubElement(root, "documentoSpesa")

        id_spesa = ET.SubElement(d, "idSpesa")
        ET.SubElement(id_spesa, "pIva").text = str(doc.piva_erogatore)
        ET.SubElement(id_spesa, "dataEmissione").text = doc.data_emissione.isoformat()
        ndf = ET.SubElement(id_spesa, "numDocumentoFiscale")
        ET.SubElement(ndf, "dispositivo").text = str(int(doc.dispositivo or 1))
        ET.SubElement(ndf, "numDocumento").text = _sanitize_num_doc(doc.num_documento)

        ET.SubElement(d, "dataPagamento").text = doc.data_pagamento.isoformat()
        ET.SubElement(d, "flagOperazione").text = doc.flag_operazione or "I"

        if doc.cf_cittadino:
            ET.SubElement(d, "cfCittadino").text = doc.cf_cittadino
        if doc.pagamento_tracciato is not None:
            ET.SubElement(d, "pagamentoTracciato").text = "SI" if doc.pagamento_tracciato else "NO"
        if doc.tipo_documento:
            ET.SubElement(d, "tipoDocumento").text = doc.tipo_documento
        if doc.opposizione is not None:
            ET.SubElement(d, "flagOpposizione").text = "1" if doc.opposizione else "0"

        for voce in (doc.voci or []):
            v = ET.SubElement(d, "voceSpesa")
            ET.SubElement(v, "tipoSpesa").text = voce.tipo_spesa
            if voce.flag_tipo_spesa:
                ET.SubElement(v, "flagTipoSpesa").text = voce.flag_tipo_spesa
            ET.SubElement(v, "importo").text = _money_2(voce.importo)
            if voce.aliquota_iva:
                ET.SubElement(v, "aliquotaIVA").text = voce.aliquota_iva
            elif voce.natura_iva:
                ET.SubElement(v, "naturaIVA").text = voce.natura_iva

    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return xml

