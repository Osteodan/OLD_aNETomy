#!/usr/bin/env python3
"""
Converte il font Opificio (o altri TTF/OTF) in WOFF2 per la landing page.
Metti il file .ttf o .otf in static/fonts/ (es. Opificio.ttf), poi esegui:
  python scripts/convert_opificio_to_woff2.py
"""
import os
import sys

def main():
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fonts_dir = os.path.join(base, "static", "fonts")
    if not os.path.isdir(fonts_dir):
        os.makedirs(fonts_dir, exist_ok=True)

    # Cerca TTF/OTF (preferenza per Opificio)
    candidates = [
        os.path.join(fonts_dir, "Opificio-Bold.ttf"),
        os.path.join(fonts_dir, "Opificio.ttf"),
        os.path.join(fonts_dir, "opificio.ttf"),
    ]
    if os.path.isdir(fonts_dir):
        for f in os.listdir(fonts_dir):
            if f.lower().endswith((".ttf", ".otf")):
                candidates.append(os.path.join(fonts_dir, f))
    candidates = [p for p in candidates if os.path.isfile(p)]

    input_path = candidates[0] if candidates else None

    if not input_path:
        print("Nessun font TTF/OTF trovato in static/fonts/.")
        print("Scarica Opificio da https://www.dafont.com/opificio.font")
        print("Estrai e copia il file .ttf in static/fonts/ (es. Opificio.ttf), poi riesegui.")
        sys.exit(1)

    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        print("Installa fonttools e brotli: pip install fonttools brotli")
        sys.exit(1)

    out_name = "Opificio-Bold.woff2"
    if "Bold" in os.path.basename(input_path) or "bold" in os.path.basename(input_path).lower():
        out_name = "Opificio-Bold.woff2"
    else:
        out_name = "Opificio.woff2"
    output_path = os.path.join(fonts_dir, out_name)

    print(f"Input:  {input_path}")
    print(f"Output: {output_path}")
    try:
        f = TTFont(input_path)
        f.flavor = "woff2"
        f.save(output_path)
        print("OK: conversione completata.")
        print("In ui/pages_anagrafica.py decommenta il blocco @font-face e aggiorna il nome file se serve:", out_name)
    except Exception as e:
        print("Errore:", e)
        sys.exit(1)

if __name__ == "__main__":
    main()
