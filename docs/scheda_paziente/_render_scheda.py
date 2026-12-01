"""Render della scheda paziente: misura altezza A4, genera PDF e anteprima PNG."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
HTML = BASE / "scheda_paziente_anetomy_knt.html"
PDF = BASE / "Scheda_paziente_aNETomy_KNT_SportHealth.pdf"
PNG = BASE / "preview_scheda.png"

MM_PER_PX = 25.4 / 96.0


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1000, "height": 1400})
        page.goto(HTML.as_uri())
        page.emulate_media(media="print")
        page.wait_for_timeout(1500)

        box = page.evaluate(
            """() => {
                const s = document.querySelector('.sheet');
                const r = s.getBoundingClientRect();
                return {h: r.height, w: r.width};
            }"""
        )
        h_mm = box["h"] * MM_PER_PX
        print(f"sheet height = {box['h']:.1f}px = {h_mm:.2f}mm (A4 = 297mm)")

        page.pdf(path=str(PDF), format="A4", print_background=True,
                 margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        page.emulate_media(media="screen")
        page.screenshot(path=str(PNG), full_page=True)
        browser.close()

    print(f"PDF  -> {PDF}")
    print(f"PNG  -> {PNG}")
    return 0 if h_mm <= 297.5 else 2


if __name__ == "__main__":
    sys.exit(main())
