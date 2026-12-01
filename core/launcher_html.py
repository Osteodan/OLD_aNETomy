"""
Generazione HTML della pagina launcher del portale paziente (icona + redirect).
Stesso formato del file "Portale_aNETomy.html" scaricabile, usato anche dal server launcher
per il link condiviso su WhatsApp (accesso diretto come HTML, senza Streamlit).
"""
import base64
from urllib.parse import quote


def get_launcher_html(redirect_url: str, for_iframe: bool = False) -> str:
    """
    Genera l'HTML della pagina launcher (icona blu + "Portale aNETomy" + redirect).
    - redirect_url: URL a cui reindirizzare (es. ANAGRAFICA_APP_URL?portale=1&token=xxx).
    - for_iframe: se True usa top.location per uscire da iframe (vista Streamlit);
      se False usa lo stesso formato del file scaricato (window.location, meta refresh).
    """
    link_esc = redirect_url.replace("&", "&amp;").replace('"', "&quot;")
    svg_icon = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192">'
        '<rect width="192" height="192" rx="40" fill="#0d47a1"/>'
        '<text x="96" y="132" font-family="Arial,sans-serif" font-size="100" font-weight="700" fill="white" text-anchor="middle">A</text>'
        '</svg>'
    )
    icon_b64 = base64.b64encode(svg_icon.encode("utf-8")).decode("ascii")
    icon_data_uri = f"data:image/svg+xml;base64,{icon_b64}"

    if for_iframe:
        script = 'setTimeout(function(){ var u = document.body.getAttribute("data-redirect"); if(u) top.location.href = u; }, 800);'
        body_extra = f' data-redirect="{link_esc}"'
    else:
        # Identico al file scaricato: meta refresh + script su link
        script = "setTimeout(function(){ var a=document.getElementById('launcher');if(a)window.location.href=a.href;},800);"
        body_extra = ""

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Portale aNETomy">
<meta name="theme-color" content="#0d47a1">
<link rel="icon" href="{icon_data_uri}"><link rel="apple-touch-icon" href="{icon_data_uri}">
<meta http-equiv="refresh" content="1;url={link_esc}">
<title>Portale aNETomy</title>
<style>*{{box-sizing:border-box;}}body{{margin:0;min-height:100vh;font-family:sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;background:linear-gradient(180deg,#0d47a1 0%,#1565c0 100%);padding:1rem;}}
a{{display:flex;flex-direction:column;align-items:center;justify-content:center;max-width:280px;min-height:200px;background:#fff;color:#0d47a1;text-decoration:none;border-radius:24px;box-shadow:0 8px 24px rgba(0,0,0,.2);}}
.icon-img{{width:80px;height:80px;}}.title{{font-size:1.2rem;font-weight:700;}}.hint{{margin-top:1rem;color:rgba(255,255,255,.95);font-size:0.85rem;text-align:center;}}</style>
</head>
<body{body_extra}>
<a href="{link_esc}" id="launcher"><img src="{icon_data_uri}" alt="Portale" class="icon-img"><span class="title">Portale aNETomy</span><span>Tocca per aprire</span></a>
<p class="hint">Salva come icona: Menu → Aggiungi alla Home</p>
<script>{script}</script>
</body>
</html>"""
