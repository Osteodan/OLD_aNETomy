"""Misura altezza delle fasce e delle due colonne (debug fit A4)."""
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
HTML = BASE / "scheda_paziente_anetomy_knt.html"
MM = 25.4 / 96.0

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1000, "height": 1400})
    page.goto(HTML.as_uri())
    page.emulate_media(media="print")
    page.wait_for_timeout(1200)
    data = page.evaluate(
        """() => {
            const out = [];
            const push = (label, el) => { if (el) out.push([label, el.getBoundingClientRect().height]); };
            push('sheet', document.querySelector('.sheet'));
            push('header', document.querySelector('.header'));
            push('hero', document.querySelector('.hero'));
            push('stats', document.querySelector('.stats'));
            push('body', document.querySelector('.body'));
            push('footer', document.querySelector('.footer'));
            const cols = document.querySelectorAll('.body > .col');
            cols.forEach((c, i) => push('col' + i, c));
            document.querySelectorAll('.body section').forEach((s, i) => {
                const h2 = s.querySelector('h2');
                push('  sec:' + (h2 ? h2.textContent.trim().slice(0, 28) : i), s);
            });
            return out;
        }"""
    )
    for label, h in data:
        print(f"{label:38s} {h*MM:7.2f} mm")
    browser.close()
