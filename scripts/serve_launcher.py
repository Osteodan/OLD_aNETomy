"""
Server minimo che serve la pagina launcher del portale come HTML puro.
Usare l'URL di questo server per "Invia con WhatsApp": il link apre direttamente
l'HTML (icona + redirect), come il file scaricato, senza caricare Streamlit.

Avvio: dalla root del progetto
  python scripts/serve_launcher.py

Variabili d'ambiente:
  ANAGRAFICA_APP_URL  URL base dell'App Anagrafica (es. http://192.168.1.142:8502)
  LAUNCHER_PORT       Porta del server launcher (default 8503)

Poi configurare ANAGRAFICA_LAUNCHER_URL nell'ambiente dell'App Anagrafica
(es. http://192.168.1.142:8503) così "Invia con WhatsApp" userà quel link.
"""
import os
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote

# Permette di importare core dalla root del progetto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.launcher_html import get_launcher_html


def main():
    base_url = os.getenv("ANAGRAFICA_APP_URL", "http://localhost:8502").rstrip("/")
    port = int(os.getenv("LAUNCHER_PORT", "8503"))

    class LauncherHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            token = (params.get("token") or [None])[0]
            if not token or not token.strip():
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Parametro token mancante. Uso: /?token=xxx")
                return
            redirect_url = f"{base_url}?portale=1&token={quote(token.strip())}"
            html = get_launcher_html(redirect_url, for_iframe=False)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))

        def log_message(self, format, *args):
            print(f"[Launcher] {args[0]}")

    server = HTTPServer(("", port), LauncherHandler)
    print(f"Launcher portale in ascolto su http://0.0.0.0:{port}/?token=xxx")
    print(f"Redirect verso: {base_url}")
    print("Imposta ANAGRAFICA_LAUNCHER_URL nell'App Anagrafica (es. http://TUO_IP:8503)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
