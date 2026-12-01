from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import html
import uuid
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class Cda2BuildInput:
    """
    Builder minimale di CDA R2.

    Nota: questo CDA NON garantisce conformità alle Implementation Guide HL7 Italia
    (templateId/sections/codifiche) e serve come base tecnica per:
    - includere dati strutturati nel PDF
    - evolvere verso CDA2 conforme (schematron + validazione gateway)
    """

    document_title: str
    document_code: str  # es: "REF" placeholder
    effective_time: datetime
    patient_id: str  # idealmente CF; qui può essere un id interno
    author_id: str
    author_name: str
    custodian_name: str
    soap: Dict[str, Any]
    metadata: Dict[str, Any]


def _dt_to_hl7(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    ts = ts.astimezone(timezone.utc)
    # HL7 TS basic (YYYYMMDDhhmmss+0000)
    return ts.strftime("%Y%m%d%H%M%S+0000")


def _xml_text(s: Any) -> str:
    if s is None:
        return ""
    return html.escape(str(s), quote=True)


def build_cda2_minimal_xml(inp: Cda2BuildInput) -> bytes:
    doc_id_root = "2.16.840.1.113883.2.9.2.999.4.4"  # OID placeholder (NON ufficiale)
    doc_id_ext = str(uuid.uuid4())
    set_id_ext = str(uuid.uuid4())

    # Narrazione in <text> (grezza) per S/O/A/P
    subj = inp.soap.get("subjective") or {}
    obj = inp.soap.get("objective") or {}
    ass = inp.soap.get("assessment") or {}
    plan = inp.soap.get("plan") or {}

    def _render_dict(d: Any) -> str:
        if not isinstance(d, dict):
            return _xml_text(d)
        parts = []
        for k, v in d.items():
            if v is None or v == "":
                continue
            label = _xml_text(str(k).replace("_", " ").title())
            if isinstance(v, list):
                vals = "".join(f"<li>{_xml_text(x)}</li>" for x in v if x not in (None, ""))
                if vals:
                    parts.append(f"<paragraph><content styleCode=\"Bold\">{label}:</content></paragraph><list>{vals}</list>")
            else:
                parts.append(f"<paragraph><content styleCode=\"Bold\">{label}:</content> {_xml_text(v)}</paragraph>")
        return "".join(parts) or "<paragraph/>"

    narrative = (
        "<section><title>S - Soggettivo</title><text>"
        + _render_dict(subj)
        + "</text></section>"
        + "<section><title>O - Obiettivo</title><text>"
        + _render_dict(obj)
        + "</text></section>"
        + "<section><title>A - Valutazione</title><text>"
        + _render_dict(ass)
        + "</text></section>"
        + "<section><title>P - Piano</title><text>"
        + _render_dict(plan)
        + "</text></section>"
    )

    # Metadati "prestazione" in sezione separata
    meta_pairs = []
    for k, v in (inp.metadata or {}).items():
        if v is None or v == "":
            continue
        meta_pairs.append(f"<paragraph><content styleCode=\"Bold\">{_xml_text(k)}:</content> {_xml_text(v)}</paragraph>")
    meta_text = "".join(meta_pairs) or "<paragraph/>"

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ClinicalDocument xmlns="urn:hl7-org:v3"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <typeId root="2.16.840.1.113883.1.3" extension="POCD_HD000040"/>
  <id root="{doc_id_root}" extension="{doc_id_ext}"/>
  <code code="{_xml_text(inp.document_code)}" codeSystem="2.16.840.1.113883.5.4" displayName="{_xml_text(inp.document_title)}"/>
  <title>{_xml_text(inp.document_title)}</title>
  <effectiveTime value="{_dt_to_hl7(inp.effective_time)}"/>
  <confidentialityCode code="N" codeSystem="2.16.840.1.113883.5.25"/>
  <languageCode code="it-IT"/>
  <setId root="{doc_id_root}" extension="{set_id_ext}"/>
  <versionNumber value="1"/>

  <recordTarget>
    <patientRole>
      <id extension="{_xml_text(inp.patient_id)}" root="2.16.840.1.113883.2.9.4.3.2"/>
      <patient>
        <name><given>ND</given><family>ND</family></name>
      </patient>
    </patientRole>
  </recordTarget>

  <author>
    <time value="{_dt_to_hl7(datetime.now(timezone.utc))}"/>
    <assignedAuthor>
      <id extension="{_xml_text(inp.author_id)}" root="2.16.840.1.113883.2.9.4.3.2"/>
      <assignedPerson>
        <name>{_xml_text(inp.author_name)}</name>
      </assignedPerson>
    </assignedAuthor>
  </author>

  <custodian>
    <assignedCustodian>
      <representedCustodianOrganization>
        <name>{_xml_text(inp.custodian_name)}</name>
      </representedCustodianOrganization>
    </assignedCustodian>
  </custodian>

  <component>
    <structuredBody>
      <component>
        <section>
          <title>Dati prestazione</title>
          <text>{meta_text}</text>
        </section>
      </component>
      <component>
        <section>
          <title>SOAP</title>
          <text>{narrative}</text>
        </section>
      </component>
    </structuredBody>
  </component>
</ClinicalDocument>
"""
    return xml.encode("utf-8")

