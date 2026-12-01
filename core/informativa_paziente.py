"""
Informativa privacy per pazienti/partecipanti alla ricerca (Art. 13 GDPR).
Fonte unificata: `get_informativa_sezioni_unificate_per_pdf()` (ricerca + fatturazione/TS/FSE + assistenza clinica)
per PDF e HTML. Template Jinja opzionale per export legacy.
"""
import os
from datetime import datetime
from html import escape as html_escape
from typing import Any, Dict, List, Optional, Tuple

VERSIONE_INFORMATIVA_UNIFICATA = "2.7"


def _str_paziente(paziente: Optional[Dict[str, Any]], key: str) -> str:
    if not paziente:
        return ""
    v = paziente.get(key)
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%d/%m/%Y")
        except Exception:
            return str(v).strip()
    return str(v).strip()


def formato_intestazione_paziente_html(paziente: Optional[Dict[str, Any]]) -> str:
    """Riquadro dati paziente per HTML (campi noti in anagrafica)."""
    if not paziente:
        return ""
    righe = []
    cognome = _str_paziente(paziente, "cognome")
    nome = _str_paziente(paziente, "nome")
    if cognome or nome:
        righe.append(f"<strong>Cognome e nome:</strong> {html_escape(cognome)} {html_escape(nome)}".strip())
    dn = _str_paziente(paziente, "data_nascita")
    if dn:
        righe.append(f"<strong>Data di nascita:</strong> {html_escape(dn)}")
    ln = _str_paziente(paziente, "luogo_nascita")
    if ln:
        righe.append(f"<strong>Luogo di nascita:</strong> {html_escape(ln)}")
    cf = _str_paziente(paziente, "codice_fiscale")
    if cf:
        righe.append(f"<strong>Codice fiscale:</strong> {html_escape(cf)}")
    ind = _str_paziente(paziente, "indirizzo_completo")
    if ind:
        righe.append(f"<strong>Indirizzo:</strong> {html_escape(ind)}")
    tel = _str_paziente(paziente, "telefono")
    if tel:
        righe.append(f"<strong>Telefono:</strong> {html_escape(tel)}")
    em = _str_paziente(paziente, "email")
    if em:
        righe.append(f"<strong>Email:</strong> {html_escape(em)}")
    if not righe:
        return ""
    inner = "<br/>".join(righe)
    return (
        '<div style="background:#f0f9ff;border:1px solid #0369a1;border-radius:8px;padding:12px 14px;margin-bottom:18px;">'
        '<div style="font-weight:700;margin-bottom:8px;color:#0c4a6e;">Dati del paziente (autocompilati da anagrafica)</div>'
        f'<div style="font-size:0.95rem;line-height:1.5;">{inner}</div></div>'
    )


def formato_intestazione_paziente_pdf_lines(
    paziente: Optional[Dict[str, Any]],
    codice_scheda_fallback: Optional[str] = None,
) -> List[str]:
    """Righe testuali per PDF ReportLab (già senza markup HTML).
    Il codice scheda non viene mostrato nel documento (solo dati anagrafici).
    `codice_scheda_fallback` è mantenuto solo per compatibilità con le chiamate esistenti.
    """
    _ = codice_scheda_fallback
    if not paziente:
        return []
    from xml.sax.saxutils import escape as xml_escape

    lines = []
    cognome = _str_paziente(paziente, "cognome")
    nome = _str_paziente(paziente, "nome")
    if cognome or nome:
        lines.append(xml_escape(f"Cognome e nome: {cognome} {nome}".strip()))
    dn = _str_paziente(paziente, "data_nascita")
    if dn:
        lines.append(f"Data di nascita: {xml_escape(dn)}")
    ln = _str_paziente(paziente, "luogo_nascita")
    if ln:
        lines.append(f"Luogo di nascita: {xml_escape(ln)}")
    cf = _str_paziente(paziente, "codice_fiscale")
    if cf:
        lines.append(f"Codice fiscale: {xml_escape(cf)}")
    ind = _str_paziente(paziente, "indirizzo_completo")
    if ind:
        lines.append(f"Indirizzo: {xml_escape(ind)}")
    tel = _str_paziente(paziente, "telefono")
    if tel:
        lines.append(f"Telefono: {xml_escape(tel)}")
    em = _str_paziente(paziente, "email")
    if em:
        lines.append(f"Email: {xml_escape(em)}")
    return lines


def campi_testuali_paziente_modulo_pdf(paziente: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """
    Valori per il modulo Art. 9 stampato: nome e cognome, data di nascita, codice fiscale.
    Se mancanti, segnaposto con lineette.
    """
    blank = "_________________________"
    if not paziente:
        return {"nome_cognome": blank, "data_nascita": blank, "codice_fiscale": blank}
    cognome = _str_paziente(paziente, "cognome")
    nome = _str_paziente(paziente, "nome")
    nc = f"{cognome} {nome}".strip()
    if not nc:
        nc = blank
    dn = _str_paziente(paziente, "data_nascita") or blank
    cf = _str_paziente(paziente, "codice_fiscale") or blank
    return {"nome_cognome": nc, "data_nascita": dn, "codice_fiscale": cf}


def _get_context_informativa():
    """Contesto per il template Jinja2 informativa_paziente.html (export / PDF helper)."""
    sezioni_unificate = [
        {"titolo": t, "testo": txt} for t, txt in get_informativa_sezioni_unificate_per_pdf()
    ]
    return {
        "data_generazione": datetime.now().strftime("%d/%m/%Y"),
        "versione_informativa": VERSIONE_INFORMATIVA_UNIFICATA,
        "sezioni_unificate": sezioni_unificate,
        "titolare": {
            "nome_completo": "Associazione The Anatomical Network, rappresentata dal Dr. Daniele Della Posta",
            "indirizzo": "_________________________",
            "partita_iva": "",
            "codice_fiscale": "",
            "telefono": "",
            "email": "",
            "pec": "",
            "codice_destinatario": "",
        },
    }


def _render_informativa_template():
    """
    Carica e renderizza il template ufficiale informativa_paziente.html.
    Restituisce l'HTML completo (documento). Se il template non è disponibile, restituisce None.
    """
    try:
        from jinja2 import Environment, FileSystemLoader, select_autoescape
    except ImportError:
        return None
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    template_dir = os.path.join(base_dir, "templates", "pdf_legali")
    template_path = os.path.join(template_dir, "informativa_paziente.html")
    if not os.path.isfile(template_path):
        return None
    env = Environment(
        loader=FileSystemLoader(template_dir),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("informativa_paziente.html")
    return template.render(**_get_context_informativa())


def get_informativa_sezioni_unificate_per_pdf() -> List[Tuple[str, str]]:
    """
    Informativa Art. 13 unificata: ricerca scientifica + fatturazione/TS/FSE + assistenza clinica.
    Stessa struttura per PDF copia consensi, PDF informativa stampabile e rendering HTML.
    """
    ricerca: List[Tuple[str, str]] = [
        (
            "1. Titolare del Trattamento",
            "Il Titolare del trattamento dei dati personali è Associazione The Anatomical Network, rappresentata dal Dr. Daniele Della Posta, per il progetto di ricerca scientifica. I ricercatori/fisioterapisti utilizzano l'applicazione aNETomy Clinic AI per la gestione dei dati dei pazienti.",
        ),
        (
            "2. Finalità del Trattamento – RICERCA SCIENTIFICA",
            "IMPORTANTE: I dati vengono trattati ESCLUSIVAMENTE per finalità di ricerca scientifica. Questo NON è un progetto commerciale o di assistenza sanitaria clinica. Finalità specifiche: sviluppo e validazione sistema AI per analisi standardizzata valutazioni SOAP; validazione accuratezza codici ICD-11; validazione efficacia algoritmo anonimizzazione local-first; studio efficacia validazione umana obbligatoria (human-in-the-loop); creazione dataset anonimizzato per future ricerche; pubblicazione risultati in riviste scientifiche (dati anonimizzati).",
        ),
        (
            "3. Base Giuridica – RICERCA SCIENTIFICA",
            "La base giuridica deve essere definita dal Titolare per lo specifico protocollo. Se la partecipazione è fondata sul consenso: Art. 6(1)(a) e Art. 9(2)(a) GDPR. L'eventuale ricorso agli Art. 6(1)(e) e 9(2)(j), con le garanzie dell'Art. 89 GDPR, è possibile solo in presenza di una base nel diritto dell'Unione o nazionale e deve essere documentato nel protocollo, nel registro e nella DPIA. Non si cumulano basi giuridiche alternative senza precisarne l'ambito.",
        ),
        (
            "4. Dati Trattati (ricerca)",
            "Vengono trattati dati anagrafici, sanitari e clinici necessari per la partecipazione alla ricerca (valutazioni SOAP, dati anonimizzati per elaborazione AI). "
            "Nell’App Clinica il riferimento identificativo strutturato è il codice paziente assegnato in sede di registrazione anagrafica (sezione 7). "
            "Per finalità distinte (fatturazione, Tessera Sanitaria, Fascicolo Sanitario Elettronico, prestazioni cliniche in regime di cura ordinaria o a pagamento) si rimanda alle sezioni 9 e 10 di questa informativa unificata e ai consensi specifici in anagrafica.",
        ),
        (
            "5. Conservazione – RICERCA SCIENTIFICA",
            "Dati identificativi: conservati per durata progetto di ricerca + 5 anni (massimo) per eventuali analisi post-hoc ove necessarie, con anonimizzazione il prima possibile dopo la fine del progetto. "
            "Questo schema è coerente con il Manuale di Gestione Privacy aNETomy (Sez. 8.1 – Conservazione dei dati per ricerca). "
            "Ove il protocollo di ricerca approvato dal Comitato Etico o norme applicabili prevedano periodi diversi (ad esempio allineamento a tempi di conservazione della documentazione clinica o prassi di 10 anni in specifici ambiti), prevalgono quanto indicato nel protocollo approvato e nel Manuale aggiornato, senza conflitto con la presente informativa sintetica. "
            "I dati personali, inclusi quelli pseudonimizzati, sono conservati per il periodo definito nel protocollo e nel registro dei trattamenti. Solo i dati resi effettivamente anonimi, previa verifica documentata del ragionevole rischio di reidentificazione, escono dall'ambito del GDPR e possono essere conservati secondo il piano scientifico. Il partecipante può ritirare il consenso senza pregiudicare la liceità del trattamento precedente; gli effetti sui dati già raccolti sono quelli descritti nel protocollo e dalla normativa applicabile.",
        ),
        (
            "6. Diritti del Partecipante alla Ricerca",
            "Il partecipante può esercitare i diritti previsti dagli Art. 15–22 GDPR nei limiti e alle condizioni applicabili allo specifico trattamento, nonché ritirare il consenso quando questa è la base giuridica. Ha inoltre diritto di proporre reclamo al Garante per la protezione dei dati personali (www.gpdp.it). Eventuali limitazioni connesse alla ricerca devono essere motivate e documentate ai sensi della normativa applicabile; il diritto di opposizione non può essere escluso in modo generale e preventivo.",
        ),
        (
            "7. Codice paziente, colloquio, dettatura vocale e trasferimenti verso l’AI",
            "In sede di registrazione nell’App Anagrafica ti viene attribuito un codice paziente (es. P-XXXXXX). Nell’App Clinica tale codice è il riferimento identificativo strutturato per collegare sedute, colloqui e valutazioni al tuo percorso: non sei obbligato a comunicare al professionista, in sede di colloquio clinico, i propri dati anagrafici completi (nome, cognome, indirizzo, codice fiscale, recapiti, ecc.) ai fini dell’utilizzo nell’App Clinica o della trasmissione ai servizi di intelligenza artificiale; l’identificazione digitale nel flusso clinico si basa sul codice. I dati anagrafici di dettaglio sono trattati nell’App Anagrafica e nei trattamenti connessi (amministrativi, fatturazione, ecc., ove applicabile), secondo separazione dei trattamenti. "
            "Il testo del colloquio o altre informazioni cliniche digitato o dettato può tuttavia contenere menzioni spontanee di dati identificativi: la piattaforma è progettata affinché tali riferimenti, ove presenti nel testo, siano sottoposti ad anonimizzazione o de-identificazione in locale sul server dell’applicazione (VPS ospitata presso OVH, Roubaix, Francia – UE) prima della memorizzazione nel database clinico e, in ogni caso, prima dell’invio verso servizi AI esterni (es. Google Gemini tramite l’account del ricercatore). "
            "Dettatura facoltativa della nota clinica: la funzione, disponibile solo agli utenti che scelgono il servizio aggiuntivo, aiuta il professionista a compilare brevi note e non è destinata a registrare o trascrivere il colloquio del paziente. Il microfono si attiva esclusivamente mediante comando esplicito push-to-talk; l'operatore è istruito a non pronunciare identificativi diretti. Il breve segmento audio è trattato da Google Cloud Speech-to-Text mediante progetto centralizzato dell'Associazione The Anatomical Network configurato per l'elaborazione UE e disciplinato dal Cloud Data Processing Addendum applicabile. aNETomy non conserva file audio; il testo restituito viene immediatamente anonimizzato in locale prima della visualizzazione, persistenza e dell'eventuale invio a Gemini. Digitazione e incolla restano sempre disponibili. La funzione resta disabilitata finché non siano completate e verificate configurazione UE, disattivazione del data logging, accordi, DPIA, registro e misure tecniche descritte nel Manuale. "
            "Verso fornitori AI esterni non devono essere trasmessi identificativi diretti. I contenuti devono essere de-identificati e trattati come dati personali pseudonimizzati finché non sia dimostrata l'anonimizzazione effettiva. Regione, conservazione, uso dei dati, sub-responsabili e trasferimenti devono risultare dal prodotto Google concretamente utilizzato e dai relativi accordi; la sola disponibilità di una API key o una configurazione dell'account non costituisce prova sufficiente.",
        ),
        (
            "8. Contatti",
            "Informativa unificata: per questioni relative alla ricerca scientifica e ai trattamenti descritti nelle sezioni 1–8 (inclusi diritti del partecipante alla ricerca), il riferimento è il Titolare del trattamento — Associazione The Anatomical Network, rappresentata dal Dr. Daniele Della Posta. "
            "Per fatturazione, adempimenti amministrativi, Tessera Sanitaria, FSE e prestazioni di cura ordinaria (sezioni 9–10), il referente è il professionista / lo studio presso cui si riceve la prestazione, salvo diversa indicazione contrattuale o documentata dallo studio. "
            "Puoi avvalerti anche dei contatti operativi del professionista indicati sul presente documento o in anagrafica.",
        ),
        (
            "9. Fatturazione, Tessera Sanitaria (TS) e Fascicolo Sanitario Elettronico (FSE)",
            "9.1 Dati per la fatturazione e gli adempimenti amministrativi. Per emettere ricevute, fatture o altri documenti fiscali conformi, lo studio può trattare i dati identificativi e fiscali da te forniti (es. codice fiscale, partita IVA se applicabile, anagrafica, indirizzo, modalità di pagamento) e i dati connessi alle prestazioni erogate. Il trattamento è finalizzato agli obblighi contabili, fiscali e di conservazione previsti dalla legge. Eventuali informative privacy specifiche del professionista/struttura restano valide e si affiancano a questo testo. "
            "9.2 Sistema Tessera Sanitaria (TS). La Tessera Sanitaria è lo strumento nazionale attraverso cui, secondo le regole vigenti, possono essere tracciate le prestazioni sanitarie e gestiti flussi informativi tra operatori e sistema pubblico (es. per esenzioni, rimborsi, controlli). Ti informiamo che, ove applicabile, i dati relativi alle prestazioni possono essere trasmessi o registrati secondo i canali previsti dalla normativa (incluso il codice identificativo della tessera). "
            "9.3 Fascicolo Sanitario Elettronico (FSE). Il Fascicolo Sanitario Elettronico è il dossier sanitario digitale personale, nel rispetto delle norme regionali e nazionali. Possono essere versati documenti clinici secondo le modalità consentite. Hai diritti di accesso, consultazione e gestione del consenso secondo quanto previsto dalla normativa applicabile e dai portali regionali. "
            "9.4 Il consenso associato in anagrafica a questa sezione documenta di aver ricevuto le informazioni essenziali su fatturazione, TS e FSE e, ove richiesto dallo studio, di autorizzare le operazioni amministrative e di interoperabilità previste, nel rispetto delle norme vigenti. Integrare con policy dello studio se necessario.",
        ),
        (
            "10. Prestazioni cliniche e assistenza sanitaria (distinte dalla sola ricerca)",
            "Oltre a eventuali attività di ricerca scientifica condotte nell’ambito del progetto aNETomy, il professionista o la struttura possono erogare prestazioni sanitarie o riabilitative nell’ambito dell’assistenza ordinaria (privato, convenzionato, altre modalità previste dallo studio). "
            "Possono essere trattati dati identificativi, dati sanitari (diagnosi, terapie, esami, note cliniche), dati economici e amministrativi connessi all’erogazione della prestazione, e i dati necessari agli adempimenti verso la Cassa e verso i sistemi istituzionali ove applicabili. "
            "La partecipazione a studi di ricerca e il consenso per finalità di ricerca/AI sono regolati dalle sezioni 1–8; il rapporto di cura nell’ambito dell’assistenza clinica può coesistere ma non coincide automaticamente con la sola ricerca: ove applicabile, potranno esserti chiesti consensi distinti in anagrafica. "
            "L’eventuale rifiuto di partecipare alla ricerca scientifica (sezioni 1–8) non pregiudica in alcun modo l’erogazione delle prestazioni di assistenza di cui alla presente sezione 10 (consenso libero e scorrelato, come richiesto dalle buone pratiche e dai Comitati Etici). "
            "Il consenso associato a questa sezione documenta di aver preso visione di questo testo per le prestazioni cliniche in regime di assistenza, fatto salvo quanto già sottoscritto con contratti o documenti presso lo studio. Personalizzare con il titolare e la policy dello studio.",
        ),
        (
            "11. Chiusura",
            "Questa informativa unificata (Art. 13 GDPR) sostituisce la lettura separata delle sole informative su fatturazione/TS/FSE e su assistenza clinica in versioni precedenti dell’app; i consensi restano distinti per finalità nelle caselle in anagrafica.",
        ),
    ]
    return ricerca


def get_informativa_sezioni_per_pdf() -> List[Tuple[str, str]]:
    """
    Restituisce le sezioni (titolo, testo) dell'informativa per uso in PDF ReportLab e HTML unificato.
    Alias dell'informativa completa ricerca + TS/FSE + assistenza clinica.
    """
    return get_informativa_sezioni_unificate_per_pdf()


def _body_content_from_html(full_html: str) -> str:
    """Estrae il contenuto interno di <body>...</body> dall'HTML."""
    if not full_html:
        return ""
    low = full_html.lower()
    start = low.find("<body>")
    if start == -1:
        start = low.find("<body ")
    if start != -1:
        start = full_html.find(">", start) + 1
    else:
        start = 0
    end = low.rfind("</body>")
    if end == -1:
        end = len(full_html)
    return full_html[start:end].strip()


def get_informativa_paziente_html(
    embed_style: bool = True, paziente: Optional[Dict[str, Any]] = None
) -> str:
    """
    Frammento HTML dell'informativa unificata (expander/embed).
    embed_style: se True include stili base per lettura in pagina.
    paziente: opzionale, riquadro dati in testa se valorizzato.
    """
    sezioni = get_informativa_sezioni_unificate_per_pdf()
    parts: List[str] = [
        '<div class="informativa-titolo">INFORMATIVA PRIVACY UNIFICATA</div>',
        '<div class="informativa-sottotitolo">per i Pazienti di aNETomy Clinic AI (Art. 13 GDPR)</div>',
    ]
    hdr = formato_intestazione_paziente_html(paziente)
    if hdr:
        parts.append(hdr)
    for titolo, testo in sezioni:
        parts.append('<div class="informativa-sezione">')
        parts.append(f'<div class="informativa-sezione-titolo">{html_escape(titolo)}</div>')
        parts.append(f'<div class="informativa-sezione-testo">{html_escape(testo)}</div>')
        parts.append("</div>")
    parts.append(
        f'<div class="informativa-data">Documento informativa privacy unificata – Versione {VERSIONE_INFORMATIVA_UNIFICATA}</div>'
    )
    inner = '<div class="informativa-container">' + "".join(parts) + "</div>"
    style = ""
    if embed_style:
        style = """
        <style>
        .informativa-container { font-family: 'Times New Roman', serif; font-size: 13px; line-height: 1.55; color: #222; max-width: 100%; }
        .informativa-titolo { text-align: center; font-size: 1.15rem; font-weight: bold; margin-bottom: 6px; }
        .informativa-sottotitolo { text-align: center; font-size: 0.95rem; color: #555; margin-bottom: 16px; }
        .informativa-sezione { margin-top: 14px; margin-bottom: 10px; }
        .informativa-sezione-titolo { font-size: 1rem; font-weight: bold; margin-bottom: 4px; }
        .informativa-sezione-testo { text-align: justify; margin-bottom: 10px; }
        .informativa-data { text-align: right; font-style: italic; margin-top: 16px; font-size: 0.85rem; color: #666; }
        </style>
        """
    return style + inner


def render_informativa_unificata_sezioni_html_print() -> str:
    """
    Sezioni dell'informativa unificata in HTML con classi .sezione / .sezione-titolo / .sezione-testo
    (vista stampabile area management GDPR).
    """
    sezioni = get_informativa_sezioni_unificate_per_pdf()
    parts: List[str] = []
    for titolo, testo in sezioni:
        parts.append('<div class="sezione">')
        parts.append(f'<div class="sezione-titolo">{html_escape(titolo)}</div>')
        parts.append(f'<div class="sezione-testo">{html_escape(testo)}</div>')
        parts.append("</div>")
    return "".join(parts)


def render_informativa_unificata_footer_stampabile_html() -> str:
    """Footer con versione e data di generazione per la vista stampabile management."""
    return (
        '<div class="data-generazione">'
        f"Documento informativa privacy unificata – Versione {html_escape(VERSIONE_INFORMATIVA_UNIFICATA)} – "
        f"generato il {html_escape(datetime.now().strftime('%d/%m/%Y'))}"
        "</div>"
    )


def get_informativa_paziente_html_per_portale(paziente: Optional[Dict[str, Any]] = None) -> str:
    """
    Frammento HTML con stili inline per st.markdown(..., unsafe_allow_html=True).
    Box bianco su tema scuro; informativa unificata; dati paziente opzionali.
    """
    sezioni = get_informativa_sezioni_unificate_per_pdf()
    blocks: List[str] = [
        '<div style="text-align:center;font-size:1.35rem;font-weight:700;margin-bottom:8px;color:#000;">INFORMATIVA PRIVACY UNIFICATA</div>',
        '<div style="text-align:center;font-size:1.05rem;color:#333;margin-bottom:20px;">per i Pazienti di aNETomy Clinic AI (Art. 13 GDPR)</div>',
    ]
    hdr = formato_intestazione_paziente_html(paziente)
    if hdr:
        blocks.append(hdr)
    for titolo, testo in sezioni:
        blocks.append(
            '<div style="margin-top:18px;">'
            f'<div style="font-weight:700;margin-bottom:6px;color:#000;">{html_escape(titolo)}</div>'
            f'<div style="text-align:justify;margin-bottom:12px;">{html_escape(testo)}</div>'
            "</div>"
        )
    blocks.append(
        f'<div style="text-align:right;font-style:italic;margin-top:20px;font-size:0.95rem;color:#555;">'
        f"Documento informativa privacy unificata – Versione {html_escape(VERSIONE_INFORMATIVA_UNIFICATA)}</div>"
    )
    wrapper_start = (
        '<div style="background:#ffffff;color:#1a1a1a;padding:16px;border-radius:8px;'
        'font-family:-apple-system,BlinkMacSystemFont,&quot;Segoe UI&quot;,Roboto,Arial,sans-serif;'
        'font-size:17px;line-height:1.65;text-align:left;">'
    )
    return wrapper_start + "".join(blocks) + "</div>"


def get_informativa_unificata_html_document(paziente: Optional[Dict[str, Any]] = None) -> str:
    """
    HTML completo per iframe / portale: informativa Art. 13 unificata
    (ricerca + fatturazione/TS/FSE + assistenza clinica).
    Se `paziente` è valorizzato, mostra in testa i dati anagrafici noti.
    """
    sezioni = get_informativa_sezioni_unificate_per_pdf()
    parts: List[str] = [
        '<div class="informativa-titolo">INFORMATIVA PRIVACY UNIFICATA</div>',
        '<div class="informativa-sottotitolo">per i Pazienti di aNETomy Clinic AI (Art. 13 GDPR)</div>',
    ]
    hdr = formato_intestazione_paziente_html(paziente)
    if hdr:
        parts.append(hdr)
    for titolo, testo in sezioni:
        parts.append('<div class="informativa-sezione">')
        parts.append(f'<div class="informativa-sezione-titolo">{html_escape(titolo)}</div>')
        parts.append(f'<div class="informativa-sezione-testo">{html_escape(testo)}</div>')
        parts.append("</div>")
    parts.append(
        f'<div class="informativa-data">Documento informativa privacy unificata – Versione {VERSIONE_INFORMATIVA_UNIFICATA}</div>'
    )
    body_content = '<div class="informativa-container">' + "".join(parts) + "</div>"
    style = """
    <style>
    * { box-sizing: border-box; }
    body { margin: 0; padding: 16px; background: #fff; -webkit-text-size-adjust: 100%; }
    .informativa-container { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; font-size: 17px; line-height: 1.65; color: #1a1a1a; max-width: 100%; }
    .informativa-titolo { text-align: center; font-size: 1.35rem; font-weight: 700; margin-bottom: 8px; color: #000; }
    .informativa-sottotitolo { text-align: center; font-size: 1.05rem; color: #333; margin-bottom: 20px; }
    .informativa-sezione { margin-top: 18px; margin-bottom: 14px; }
    .informativa-sezione-titolo { font-size: 1.1rem; font-weight: 700; margin-bottom: 6px; color: #000; }
    .informativa-sezione-testo { text-align: justify; margin-bottom: 12px; }
    .informativa-data { text-align: right; font-style: italic; margin-top: 20px; font-size: 0.95rem; color: #555; }
    </style>
    """
    return (
        "<!DOCTYPE html><html><head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=5">'
        + style
        + "</head><body>"
        + body_content
        + "</body></html>"
    )


def get_informativa_paziente_html_document(paziente: Optional[Dict[str, Any]] = None) -> str:
    """
    Restituisce l'HTML completo (documento) per rendering in iframe (es. st.components.v1.html).
    Usa l'informativa unificata; passare `paziente` per intestazione con dati autocompilati.
    """
    return get_informativa_unificata_html_document(paziente)


def get_informativa_fatturazione_ts_fse_html_document() -> str:
    """
    Testo informativo sintetico su: dati per fatturazione, Sistema Tessera Sanitaria (TS),
    Fascicolo Sanitario Elettronico (FSE). Da leggere prima del relativo consenso in anagrafica.
    Non sostituisce documenti legali dello studio né normative regionali/nazionali aggiornate.
    """
    body = """
    <div class="informativa-container">
        <div class="informativa-titolo">Fatturazione, Tessera Sanitaria e Fascicolo Sanitario Elettronico</div>
        <div class="informativa-sottotitolo">Informativa per il paziente (lettura prima del consenso)</div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">1. Dati per la fatturazione e gli adempimenti amministrativi</div>
            <div class="informativa-sezione-testo">
                Per emettere ricevute, fatture o altri documenti fiscali conformi, lo studio può trattare i dati
                identificativi e fiscali da te forniti (es. codice fiscale, partita IVA se applicabile, anagrafica,
                indirizzo, modalità di pagamento) e i dati connessi alle prestazioni erogate. Il trattamento è
                finalizzato agli obblighi contabili, fiscali e di conservazione previsti dalla legge. Eventuali
                informative privacy specifiche del professionista/struttura restano valide e si affiancano a questo testo.
            </div>
        </div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">2. Sistema Tessera Sanitaria (TS)</div>
            <div class="informativa-sezione-testo">
                La Tessera Sanitaria è lo strumento nazionale attraverso cui, secondo le regole vigenti, possono
                essere tracciate le prestazioni sanitarie e gestiti flussi informativi tra operatori e sistema
                pubblico (es. per esenzioni, rimborsi, controlli). Ti informiamo che, ove applicabile, i dati
                relativi alle prestazioni possono essere trasmessi o registrati secondo i canali previsti dalla
                normativa (incluso il codice identificativo della tessera). Per dettagli operativi e tempistiche
                aggiornate, lo studio può fornirti indicazioni o rimandi alla documentazione del proprio ente di
                riferimento.
            </div>
        </div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">3. Fascicolo Sanitario Elettronico (FSE)</div>
            <div class="informativa-sezione-testo">
                Il Fascicolo Sanitario Elettronico è il dossier sanitario digitale personale, nel rispetto delle
                norme regionali e nazionali. Possono essere versati documenti clinici secondo le modalità consentite
                (incluso contributo da parte del paziente o del professionista ove previsto). Hai diritti di accesso,
                consultazione e gestione del consenso secondo quanto previsto dalla normativa applicabile e dai
                portali regionali. L’invio o la disponibilità di documenti nel FSE non sostituisce la cartella clinica
                locale dello studio ove questa sia ancora utilizzata.
            </div>
        </div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">4. Consenso</div>
            <div class="informativa-sezione-testo">
                Con il consenso associato a questa sezione dichiari di aver ricevuto le informazioni essenziali su
                fatturazione, TS e FSE nella misura sopra descritta e, ove richiesto dallo studio, di autorizzare le
                operazioni amministrative e di interoperabilità previste dalla pratica clinica del professionista,
                nel rispetto delle norme vigenti.
            </div>
        </div>
        <div class="informativa-data">Testo informativo generale — integrare con policy dello studio se necessario</div>
    </div>
    """
    style = """
    <style>
    * { box-sizing: border-box; }
    body { margin: 0; padding: 16px; background: #fff; -webkit-text-size-adjust: 100%; }
    .informativa-container { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
      font-size: 17px; line-height: 1.65; color: #1a1a1a; max-width: 100%; }
    .informativa-titolo { text-align: center; font-size: 1.25rem; font-weight: 700; margin-bottom: 8px; color: #000; }
    .informativa-sottotitolo { text-align: center; font-size: 1rem; color: #333; margin-bottom: 18px; }
    .informativa-sezione { margin-top: 16px; margin-bottom: 12px; }
    .informativa-sezione-titolo { font-size: 1.05rem; font-weight: 700; margin-bottom: 6px; color: #000; }
    .informativa-sezione-testo { text-align: justify; margin-bottom: 10px; }
    .informativa-data { text-align: right; font-style: italic; margin-top: 18px; font-size: 0.9rem; color: #555; }
    </style>
    """
    return (
        "<!DOCTYPE html><html><head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=5">'
        + style
        + "</head><body>"
        + body
        + "</body></html>"
    )


def get_informativa_prestazioni_cliniche_pagante_html_document() -> str:
    """
    Informativa sintetica per il paziente sul trattamento dati legato alle prestazioni cliniche
    nell’ambito dell’assistenza sanitaria, distinto dalla sola fase di ricerca.
    Testo generico: lo studio deve integrare con documenti propri e normativa applicabile.
    """
    body = """
    <div class="informativa-container">
        <div class="informativa-titolo">Prestazioni cliniche e assistenza sanitaria</div>
        <div class="informativa-sottotitolo">Informativa sintetica (distinta dalla partecipazione alla sola ricerca)</div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">1. Finalità</div>
            <div class="informativa-sezione-testo">
                Oltre a eventuali attività di ricerca scientifica condotte nell’ambito del progetto aNETomy, il professionista
                o la struttura possono erogare <strong>prestazioni sanitarie o riabilitative</strong> nell’ambito
                dell’assistenza ordinaria (privato, convenzionato, altre modalità previste dallo studio). Questa informativa riguarda il trattamento dei dati personali e sanitari
                <strong>per finalità di assistenza, gestione del rapporto di cura e adempimenti connessi</strong>, ai sensi
                del GDPR e della normativa sanitaria vigente.
            </div>
        </div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">2. Dati trattati</div>
            <div class="informativa-sezione-testo">
                Possono essere trattati dati identificativi, dati sanitari (diagnosi, terapie, esami, note cliniche),
                dati economici e amministrativi connessi all’erogazione della prestazione, e i dati necessari agli adempimenti verso la Cassa e verso i sistemi
                istituzionali ove applicabili. Il trattamento è limitato a quanto necessario per la corretta erogazione
                della prestazione e per gli obblighi di legge.
            </div>
        </div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">3. Distinzione dalla ricerca</div>
            <div class="informativa-sezione-testo">
                La partecipazione a studi di ricerca e il consenso per finalità di ricerca/AI sono regolati da informative
                e moduli specifici. Il rapporto di <strong>assistenza clinica</strong> può coesistere ma non
                coincide automaticamente con la partecipazione alla ricerca: ove applicabile, potranno esserti chiesti
                consensi distinti o aggiornamenti informativi.
            </div>
        </div>
        <div class="informativa-sezione">
            <div class="informativa-sezione-titolo">4. Consenso</div>
            <div class="informativa-sezione-testo">
                Con il consenso associato a questa sezione dichiari di aver preso visione di questo testo e, per quanto
                di competenza, di accettare l’informativa sul trattamento dei dati per le prestazioni cliniche erogate
                in regime di assistenza, fatto salvo quanto già sottoscritto con contratti o documenti
                presso lo studio.
            </div>
        </div>
        <div class="informativa-data">Testo generale — personalizzare con il Titolare del trattamento e la policy dello studio</div>
    </div>
    """
    style = """
    <style>
    * { box-sizing: border-box; }
    body { margin: 0; padding: 16px; background: #fff; -webkit-text-size-adjust: 100%; }
    .informativa-container { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
      font-size: 17px; line-height: 1.65; color: #1a1a1a; max-width: 100%; }
    .informativa-titolo { text-align: center; font-size: 1.25rem; font-weight: 700; margin-bottom: 8px; color: #000; }
    .informativa-sottotitolo { text-align: center; font-size: 1rem; color: #333; margin-bottom: 18px; }
    .informativa-sezione { margin-top: 16px; margin-bottom: 12px; }
    .informativa-sezione-titolo { font-size: 1.05rem; font-weight: 700; margin-bottom: 6px; color: #000; }
    .informativa-sezione-testo { text-align: justify; margin-bottom: 10px; }
    .informativa-data { text-align: right; font-style: italic; margin-top: 18px; font-size: 0.9rem; color: #555; }
    </style>
    """
    return (
        "<!DOCTYPE html><html><head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=5">'
        + style
        + "</head><body>"
        + body
        + "</body></html>"
    )
