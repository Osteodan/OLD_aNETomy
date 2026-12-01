"""Sync GDPR UI + nomina PDF da repo di riferimento in questa copia VPS."""
from pathlib import Path

REF_UI = Path(r"D:/NETWORK AI/aNETomy_Clinica_e_Anagrafica/ui/pages_management.py")
REF_PDF = Path(r"D:/NETWORK AI/aNETomy_Clinica_e_Anagrafica/core/pdf_generator_reportlab.py")
HERE_UI = Path(__file__).resolve().parent.parent / "ui" / "pages_management.py"
HERE_PDF = Path(__file__).resolve().parent.parent / "core" / "pdf_generator_reportlab.py"


def _slice_method(src: str, name: str, next_name: str) -> tuple[int, int]:
    a = src.find(f"    def {name}(")
    b = src.find(f"    def {next_name}(", a + 1)
    assert a >= 0 and b > a, (name, a, b)
    return a, b


def main():
    ws = REF_UI.read_text(encoding="utf-8")
    vps = HERE_UI.read_text(encoding="utf-8")

    ws_s, ws_e = _slice_method(ws, "_mostra_form_gdpr", "_mostra_informativa_paziente_stampabile")
    vps_s, vps_e = _slice_method(vps, "_mostra_form_gdpr", "_mostra_informativa_paziente_stampabile")
    vps = vps[:vps_s] + ws[ws_s:ws_e] + vps[vps_e:]

    if "_archivia_nomina_firma_schermo" not in vps:
        ws_a = ws.find("    def _archivia_nomina_firma_schermo(")
        ws_b = ws.find("    @staticmethod", ws_a + 1)
        arch = ws[ws_a:ws_b]
        old = (
            '        return True, "Archiviati: " + ", ".join(done) + f" in `{contratti_dir}`."\n\n'
            "    @staticmethod\n"
            "    def _pick_contratto_row"
        )
        new = (
            '        return True, "Archiviati: " + ", ".join(done) + f" in `{contratti_dir}`."\n\n'
            + arch
            + "    @staticmethod\n"
            "    def _pick_contratto_row"
        )
        if old not in vps:
            raise SystemExit("Anchor for _archivia_nomina insert not found.")
        vps = vps.replace(old, new, 1)

    HERE_UI.write_text(vps, encoding="utf-8")
    print("OK:", HERE_UI)

    wsp = REF_PDF.read_text(encoding="utf-8")
    vp = HERE_PDF.read_text(encoding="utf-8")
    ps, pe = _slice_method(wsp, "genera_nomina_incaricato", "genera_nomina_responsabile")
    vs, ve = _slice_method(vp, "genera_nomina_incaricato", "genera_nomina_responsabile")
    vp = vp[:vs] + wsp[ps:pe] + vp[ve:]
    HERE_PDF.write_text(vp, encoding="utf-8")
    print("OK:", HERE_PDF)

    assert "Passo 2 — Nomina" in vps
    assert "_archivia_nomina_firma_schermo" in vps
    assert "firma_incaricato_png" in vp


if __name__ == "__main__":
    main()
