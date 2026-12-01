"""
Generatore PDF legali usando ReportLab direttamente (senza xhtml2pdf)
"""
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
import io
from datetime import datetime
from typing import Optional, Dict, Any
from core.pdf_template_helper import PDFTemplateHelper
from core.pdf_branding import (
    aps_contratto_nda_canvas_branding,
    is_admin_role,
    resolve_branding_for_canvas,
)

class PDFGeneratorReportLab:
    """Genera PDF legali usando ReportLab direttamente"""
    
    def __init__(self):
        self.helper = PDFTemplateHelper()
    
    def genera_informativa_paziente(
        self,
        user_data,
        paziente: Optional[Dict[str, Any]] = None,
        branding_utente: Optional[Dict[str, Any]] = None,
        ruolo_generatore: Optional[str] = None,
        codice_paziente_scheda: Optional[str] = None,
    ):
        """Genera PDF Informativa Privacy unificata (Art. 13): ricerca + TS/FSE + assistenza clinica. Opzionale blocco dati paziente.
        `codice_paziente_scheda`: ignorato per l'intestazione paziente (non si stampa il codice scheda)."""
        from xml.sax.saxutils import escape as xml_esc
        from core.informativa_paziente import (
            get_informativa_sezioni_unificate_per_pdf,
            formato_intestazione_paziente_pdf_lines,
            VERSIONE_INFORMATIVA_UNIFICATA,
        )

        _ = ruolo_generatore  # riservato a estensioni branding logo
        ud = dict(user_data or {})
        if branding_utente:
            for k, v in branding_utente.items():
                if v is not None and k != "logo_personalizzato":
                    ud[k] = v

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=2 * cm,
            rightMargin=2 * cm,
            topMargin=2 * cm,
            bottomMargin=2.2 * cm,
        )

        styles = getSampleStyleSheet()
        story = []

        sezione_titolo_style = ParagraphStyle(
            "InformativaSezioneTitolo",
            parent=styles["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            keepWithNext=1,
            spaceAfter=4,
            spaceBefore=2,
        )
        body_style = ParagraphStyle(
            "InformativaBody",
            parent=styles["Normal"],
            alignment=TA_JUSTIFY,
        )

        titolare = self.helper.prepare_titolare_context(ud)
        data_gen = self.helper.get_data_generazione()

        title_style = ParagraphStyle(
            "Title",
            parent=styles["Heading1"],
            fontSize=18,
            textColor=colors.HexColor("#1f2937"),
            spaceAfter=20,
            alignment=TA_CENTER,
            fontName="Helvetica-Bold",
        )
        story.append(Paragraph("INFORMATIVA PRIVACY UNIFICATA", title_style))
        story.append(Paragraph("per i Pazienti di aNETomy Clinic AI (Art. 13 GDPR)", styles["Normal"]))
        story.append(Spacer(1, 12))

        plines = formato_intestazione_paziente_pdf_lines(
            paziente, codice_scheda_fallback=codice_paziente_scheda
        )
        if plines:
            story.append(Paragraph("<b>Dati del paziente</b>", styles["Heading3"]))
            for ln in plines:
                story.append(Paragraph(ln, styles["Normal"]))
            story.append(Spacer(1, 14))

        story.append(Paragraph("<b>Contatti operativi del professionista / studio</b>", styles["Heading3"]))
        story.append(Paragraph(xml_esc(titolare["nome_completo"]), styles["Normal"]))
        if titolare["indirizzo"]:
            story.append(Paragraph(xml_esc(titolare["indirizzo"]), styles["Normal"]))
        if titolare["partita_iva"]:
            story.append(Paragraph(f"P.IVA: {xml_esc(titolare['partita_iva'])}", styles["Normal"]))
        if titolare["codice_fiscale"]:
            story.append(Paragraph(f"Codice Fiscale: {xml_esc(titolare['codice_fiscale'])}", styles["Normal"]))
        if titolare["telefono"]:
            story.append(Paragraph(f"Telefono: {xml_esc(titolare['telefono'])}", styles["Normal"]))
        if titolare["email"]:
            story.append(Paragraph(f"Email: {xml_esc(titolare['email'])}", styles["Normal"]))
        if titolare["pec"]:
            story.append(Paragraph(f"PEC: {xml_esc(titolare['pec'])}", styles["Normal"]))
        if titolare.get("codice_destinatario"):
            story.append(
                Paragraph(f"Codice Destinatario: {xml_esc(titolare['codice_destinatario'])}", styles["Normal"])
            )
        story.append(Spacer(1, 16))

        for titolo_sez, testo_sez in get_informativa_sezioni_unificate_per_pdf():
            story.append(Paragraph(f"<b>{xml_esc(titolo_sez)}</b>", sezione_titolo_style))
            story.append(Paragraph(xml_esc(testo_sez), body_style))
            story.append(Spacer(1, 10))

        story.append(Spacer(1, 16))
        story.append(
            Paragraph(
                f"<i>Documento informativa privacy unificata – Versione {xml_esc(VERSIONE_INFORMATIVA_UNIFICATA)} – generato il {xml_esc(data_gen)}</i>",
                styles["Normal"],
            )
        )

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()
    
    def genera_informativa_estesa_art13(self, user_data):
        """Genera PDF Informativa Estesa Art. 13 GDPR per Partecipanti alla Ricerca
        NOTA: Usa dati APS come Titolare (Scenario B: APS = Titolare Unico)
        """
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
        
        styles = getSampleStyleSheet()
        story = []
        
        # Prepara dati - Scenario B: APS è il Titolare
        titolare = self.helper.prepare_titolare_aps_context()
        data_gen = self.helper.get_data_generazione()
        
        # Titolo
        title_style = ParagraphStyle(
            'Title',
            parent=styles['Heading1'],
            fontSize=18,
            textColor=colors.HexColor('#1f2937'),
            spaceAfter=20,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        )
        story.append(Paragraph("INFORMATIVA PER PARTECIPANTI ALLA RICERCA", title_style))
        story.append(Paragraph("ai sensi dell'Art. 13 del Regolamento UE 2016/679 (GDPR)", styles['Normal']))
        story.append(Paragraph("Progetto di Ricerca Scientifica 'aNETomy Clinic AI'", styles['Normal']))
        story.append(Paragraph("Trattamento Dati Sanitari mediante Intelligenza Artificiale per Finalità di Ricerca", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # 1. Titolare
        story.append(Paragraph("<b>1. Titolare del Trattamento</b>", styles['Heading3']))
        story.append(Paragraph(titolare['nome_completo'], styles['Normal']))
        if titolare['indirizzo']:
            story.append(Paragraph(titolare['indirizzo'], styles['Normal']))
        if titolare['partita_iva']:
            story.append(Paragraph(f"P.IVA: {titolare['partita_iva']}", styles['Normal']))
        if titolare['codice_fiscale']:
            story.append(Paragraph(f"Codice Fiscale: {titolare['codice_fiscale']}", styles['Normal']))
        if titolare['telefono']:
            story.append(Paragraph(f"Telefono: {titolare['telefono']}", styles['Normal']))
        if titolare['email']:
            story.append(Paragraph(f"Email: {titolare['email']}", styles['Normal']))
        if titolare['pec']:
            story.append(Paragraph(f"PEC: {titolare['pec']}", styles['Normal']))
        if titolare.get('codice_destinatario'):
            story.append(Paragraph(f"Codice Destinatario: {titolare['codice_destinatario']}", styles['Normal']))
        story.append(Spacer(1, 15))
        
        # Altre sezioni
        content = [
            ("<b>2. Finalità del Trattamento - RICERCA SCIENTIFICA</b>",
             "<b>IMPORTANTE:</b> I dati vengono trattati ESCLUSIVAMENTE per finalità di ricerca scientifica. Il progetto NON ha finalità di assistenza sanitaria clinica o commerciale. Finalità: sviluppo e validazione sistema AI per analisi SOAP, validazione accuratezza codici ICD-11 (obiettivo O2), validazione algoritmo anonimizzazione local-first (obiettivo O1), studio efficacia validazione umana obbligatoria, creazione dataset anonimizzato ≥ 500 valutazioni SOAP (obiettivo O5)."),
            ("<b>3. Base Giuridica - RICERCA SCIENTIFICA</b>",
             "Art. 6(1)(e) GDPR (interesse pubblico - ricerca scientifica), Art. 9(2)(i) GDPR (interessi pubblici nel settore della sanità pubblica - ricerca scientifica), Art. 9(2)(a) GDPR (consenso esplicito per finalità di ricerca scientifica)."),
            ("<b>4. Dati Trattati</b>",
             "Dati anagrafici, dati sanitari e clinici (anamnesi, esame obiettivo, diagnosi, prescrizioni), dati antropometrici."),
            ("<b>5. Anonimizzazione Local-First</b>",
             "<b>IMPORTANTE:</b> I dati sanitari vengono anonimizzati <b>localmente sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</b> mediante software proprietario di anonimizzazione gestito da The Anatomical Network APS (Titolare del Trattamento) prima di essere inviati a servizi AI esterni. Questo significa che: (1) I dati identificativi (nomi, indirizzi, telefoni, email, codice fiscale) vengono rimossi automaticamente; (2) Le date vengono convertite in riferimenti relativi (es: '33 anni fa'); (3) Solo dati anonimizzati vengono inviati a Google Gemini API; (4) I dati identificativi NON vengono mai condivisi con servizi esterni. <b>Il software di anonimizzazione locale è un asset tecnologico fondamentale gestito dal Titolare del Trattamento (The Anatomical Network APS) come parte della propria infrastruttura tecnica.</b>"),
            ("<b>6. Conservazione - RICERCA SCIENTIFICA</b>",
             "Dati identificativi: durata progetto di ricerca + 5 anni (max) per eventuali analisi post-hoc. Dati anonimizzati: possono essere conservati indefinitamente per finalità di ricerca scientifica futura, purché completamente anonimizzati e non re-identificabili."),
            ("<b>7. Diritti del Partecipante alla Ricerca</b>",
             "Il partecipante alla ricerca ha diritto di accesso (Art. 15), rettifica (Art. 16), cancellazione (Art. 17 - con limitazioni per ricerca), limitazione (Art. 18), portabilità (Art. 20), e ritiro dalla ricerca in qualsiasi momento. Il diritto di opposizione (Art. 21) non è applicabile se il trattamento è necessario per finalità di ricerca scientifica (Art. 21(6) GDPR)."),
            ("<b>8. Trasferimenti Dati e Modello BYOK (Bring Your Own Key)</b>",
             "<b>Flusso Elaborazione IA (Intelligenza Artificiale):</b> (1) Raccolta dati dalla valutazione SOAP; (2) <b>Anonimizzazione locale automatica sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</b> mediante software proprietario gestito da The Anatomical Network APS (Titolare del Trattamento) - rimozione PII prima dell'invio (asset tecnologico fondamentale per il brevetto); (3) Invio dati anonimizzati a Google Gemini API tramite API Key personale del Ricercatore/Fisioterapista (modello BYOK); (4) Elaborazione IA (Intelligenza Artificiale) per analisi SOAP e codifica ICD-11; (5) Restituzione risultati anonimizzati; (6) Audit log senza conservazione contenuti."),
            ("<b>8.1 Modello BYOK (Bring Your Own Key)</b>",
             "Il sistema utilizza un modello 'Bring Your Own Key' (BYOK), dove il ricercatore/fisioterapista utilizza la propria API Key di Google Cloud Vertex AI. <b>L'account Google Cloud è di proprietà e sotto la responsabilità del Ricercatore</b>, non dell'APS (The Anatomical Network APS). Il Ricercatore è responsabile di configurare correttamente il proprio account Google Cloud per garantire che i dati vengano elaborati esclusivamente nella regione EU (europe-west3 o europe-west4) seguendo la 'Guida Configurazione Google Cloud GDPR' fornita dall'APS. L'APS fornisce il software di anonimizzazione locale sulla VPS OVH situata a Roubaix, Francia (Unione Europea) e istruzioni tecniche, ma non può configurare direttamente l'account Google Cloud del Ricercatore (limitazione tecnica Google)."),
            ("<b>8.2 Trasferimento Dati</b>",
             "I dati anonimizzati vengono inviati <b>all'account Google Cloud personale del Titolare</b> tramite API Key dedicata. <b>Il calcolo IA avviene nel progetto Google Cloud personale del professionista sanitario</b>. L'elaborazione avviene nella regione UE configurata dal Titolare stesso. I dati identificativi non vengono mai trasferiti. Google conserva i dati anonimizzati per 55 giorni per monitoraggio abusi, secondo policy Google."),
            ("<b>8.3 Separazione Responsabilità</b>",
             "L'anonimizzazione dei dati è opera di The Anatomical Network APS (Titolare del Trattamento) mediante software proprietario gestito sulla VPS - punto chiave per il brevetto. Il 'motore' del calcolo IA (progetto Google Cloud e API Key) è invece di <b>proprietà del ricercatore/fisioterapista</b> che partecipa al progetto come Incaricato del Trattamento (Art. 29 GDPR)."),
            ("<b>8.4 Validazione dati estratti (Human-in-the-Loop)</b>",
             "Ai sensi dell'Art. 22 GDPR, il sistema include validazione obbligatoria sui <b>dati estratti</b> (output strutturato dell'ETL cognitivo Gemini/BYOK): dopo l'ETL la proposta è salvata in <b>analisi</b>; dalla <b>dashboard paziente</b> il professionista verifica l'estrazione e DEVE spuntare: <b>'Valido i dati estratti (ETL cognitivo) — Ho preso visione, verificato e approvo quanto sopra prima dell'uso clinico e degli algoritmi statistici interni'</b>. Il modello <b>non</b> è il decisore clinico. Il sistema registra nel database chi ha validato e quando (audit trail completo)."),
            ("<b>8.5 Zero-Persistence e Separazione Dati</b>",
             "API Key usata solo per chiamata, non salvata con risultati. Dati identificativi e chiave API conservati separatamente. L'API Key del medico viene usata esclusivamente per la chiamata API e NON viene mai salvata insieme ai risultati (Zero-Persistence Policy). I dati identificativi e la chiave API sono conservati in tabelle database separate (`utenti` vs `analisi`)."),
            ("<b>9. Contatti</b>",
             f"Per esercitare i propri diritti o per richiedere informazioni, contattare:<br/>{titolare['nome_completo']}<br/>{titolare['indirizzo'] or ''}<br/>" + 
             (f"Telefono: {titolare['telefono']}<br/>" if titolare['telefono'] else '') +
             (f"PEC: {titolare['pec']}" if titolare['pec'] else '')),
        ]
        
        for title, text in content:
            story.append(Spacer(1, 15))
            story.append(Paragraph(title, styles['Heading3']))
            story.append(Paragraph(text, styles['Normal']))
        
        story.append(Spacer(1, 30))
        story.append(Paragraph(f"<i>Documento generato il {data_gen}</i>", styles['Normal']))
        
        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()
    
    def genera_modulo_consenso_ai(self, user_data, paziente: Optional[Dict[str, Any]] = None):
        """Genera PDF Modulo Consenso AI per Partecipanti alla Ricerca
        NOTA: Usa dati APS come Titolare (Scenario B: APS = Titolare Unico).
        Se `paziente` è valorizzato, compila nome, data di nascita e codice fiscale.
        """
        from xml.sax.saxutils import escape as xml_esc
        from core.informativa_paziente import campi_testuali_paziente_modulo_pdf

        _ = user_data  # mantenuto per compatibilità chiamate esistenti
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
        
        styles = getSampleStyleSheet()
        story = []
        
        # Prepara dati - Scenario B: APS è il Titolare
        titolare = self.helper.prepare_titolare_aps_context()
        data_gen = self.helper.get_data_generazione()
        campi = campi_testuali_paziente_modulo_pdf(paziente)
        
        # Titolo
        title_style = ParagraphStyle(
            'Title',
            parent=styles['Heading1'],
            fontSize=18,
            textColor=colors.HexColor('#1f2937'),
            spaceAfter=20,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        )
        story.append(Paragraph("MODULO DI CONSENSO", title_style))
        story.append(Paragraph("al Trattamento dei Dati Sanitari mediante Intelligenza Artificiale", styles['Normal']))
        story.append(Paragraph("(Art. 9 GDPR - Dati Sanitari)", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Dati Paziente (autocompilati se anagrafica disponibile)
        story.append(Paragraph("<b>Dati del Paziente</b>", styles['Heading3']))
        story.append(
            Paragraph(
                f"Nome e Cognome: {xml_esc(campi['nome_cognome'])}",
                styles['Normal'],
            )
        )
        story.append(
            Paragraph(
                f"Data di Nascita: {xml_esc(campi['data_nascita'])}",
                styles['Normal'],
            )
        )
        story.append(
            Paragraph(
                f"Codice Fiscale: {xml_esc(campi['codice_fiscale'])}",
                styles['Normal'],
            )
        )
        story.append(Spacer(1, 20))
        
        # Consenso
        story.append(Paragraph("<b>Consenso Informato</b>", styles['Heading3']))
        story.append(Paragraph(
            "Il/La sottoscritto/a, presa visione dell'informativa privacy, consente al trattamento dei propri dati sanitari mediante "
            "<b>Google Gemini (BYOK)</b> nella funzione di <b>motore di estrazione (ETL cognitivo)</b>: parsing del linguaggio naturale verso "
            "<b>dati strutturati</b> (non decisore clinico). I moduli statistici deterministici in piattaforma operano sui dati dopo estrazione e validazione. Finalità consentite:",
            styles['Normal'],
        ))
        story.append(Paragraph("• Estrazione e strutturazione assistita dei colloqui clinici de-identificati", styles['Normal']))
        story.append(Paragraph("• Proposta di codici diagnostici (ICD-11/ICF) e campi clinici strutturati", styles['Normal']))
        story.append(Paragraph("• Supporto a disfunzioni somatiche e red flag (sempre sottoposti a revisione umana)", styles['Normal']))
        story.append(Spacer(1, 10))
        
        important_style = ParagraphStyle(
            'Important',
            parent=styles['Normal'],
            textColor=colors.HexColor('#dc2626'),
            fontName='Helvetica-Bold',
            spaceAfter=15
        )
        story.append(Paragraph("<b>IMPORTANTE:</b> I dati vengono anonimizzati <b>localmente sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</b> mediante software proprietario di anonimizzazione gestito da The Anatomical Network APS (Titolare del Trattamento) prima dell'invio all'AI - asset tecnologico fondamentale per il brevetto. Nessun dato identificativo viene condiviso con servizi esterni. <b>L'elaborazione AI avviene nell'infrastruttura cloud privata del ricercatore/fisioterapista</b> (che partecipa come Incaricato del Trattamento), garantendo che la potenza di calcolo IA sia vincolata alla regione UE scelta dal ricercatore. Il calcolo IA avviene nel progetto Google Cloud personale del ricercatore/fisioterapista.", important_style))
        story.append(Spacer(1, 10))
        
        byok_style = ParagraphStyle(
            'BYOK',
            parent=styles['Normal'],
            textColor=colors.HexColor('#92400e'),
            fontName='Helvetica-Bold',
            spaceAfter=15,
            backColor=colors.HexColor('#fef3c7'),
            leftIndent=10,
            rightIndent=10
        )
        story.append(Paragraph("<b>Modello BYOK (Bring Your Own Key):</b> Il ricercatore/fisioterapista utilizza la propria API Key di Google Cloud Vertex AI. L'account Google Cloud è di <b>proprietà e sotto la responsabilità del Ricercatore</b>, non dell'APS. Il Ricercatore è responsabile di configurare correttamente il proprio account Google Cloud per garantire che i dati vengano elaborati esclusivamente nella regione EU (europe-west3 o europe-west4) seguendo la 'Guida Configurazione Google Cloud GDPR' fornita dall'APS.", byok_style))
        story.append(Spacer(1, 15))
        
        # Validazione Obbligatoria Human-in-the-Loop
        human_loop_style = ParagraphStyle(
            'HumanLoop',
            parent=styles['Normal'],
            textColor=colors.HexColor('#1e40af'),
            fontName='Helvetica-Bold',
            spaceAfter=15,
            backColor=colors.HexColor('#dbeafe'),
            leftIndent=10,
            rightIndent=10
        )
        story.append(Paragraph("<b>Validazione dati estratti (Human-in-the-Loop):</b>", styles['Heading3']))
        story.append(Paragraph(
            "Fase obbligatoria di <b>validazione dei dati estratti</b> ai sensi dell'Art. 22 GDPR: dopo l'ETL la proposta è salvata in <b>analisi</b>; dalla <b>dashboard paziente</b> il professionista verifica che l'ETL cognitivo abbia letto correttamente il colloquio de-identificato e completa la convalida prima che i dati alimentino in modo esteso gli algoritmi statistici interni. "
            "Il medico DEVE spuntare in dashboard: <b>'Valido i dati estratti (ETL cognitivo) — Ho preso visione, verificato e approvo quanto sopra prima dell'uso clinico e degli algoritmi statistici interni'</b>.",
            human_loop_style,
        ))
        story.append(Spacer(1, 10))
        
        # Zero-Persistence
        zero_persist_style = ParagraphStyle(
            'ZeroPersist',
            parent=styles['Normal'],
            textColor=colors.HexColor('#065f46'),
            fontName='Helvetica-Bold',
            spaceAfter=15,
            backColor=colors.HexColor('#d1fae5'),
            leftIndent=10,
            rightIndent=10
        )
        story.append(Paragraph("<b>Zero-Persistence e Separazione Dati:</b>", styles['Heading3']))
        story.append(Paragraph("L'API Key del ricercatore viene usata solo per la chiamata API e NON viene mai salvata insieme ai risultati (Zero-Persistence Policy). I dati identificativi e la chiave API sono conservati in tabelle database separate.", zero_persist_style))
        story.append(Spacer(1, 15))
        
        # Base Giuridica Aggiornata - RICERCA SCIENTIFICA
        story.append(Paragraph("<b>Base Giuridica - RICERCA SCIENTIFICA</b>", styles['Heading3']))
        story.append(Paragraph("• Art. 6(1)(e) GDPR: Interesse pubblico (ricerca scientifica)<br/>• Art. 9(2)(i) GDPR: Interessi pubblici nel settore della sanità pubblica (ricerca scientifica)<br/>• Art. 9(2)(a) GDPR: Consenso esplicito per finalità di ricerca scientifica<br/>• <b>Art. 22 GDPR: Garanzia intervento umano</b> (validazione obbligatoria ricercatore)", styles['Normal']))
        story.append(Spacer(1, 15))
        
        story.append(Paragraph("<b>Natura del Progetto</b>", styles['Heading3']))
        story.append(Paragraph("Questo è un progetto di ricerca scientifica pura. NON è un prodotto commerciale. I dati sono trattati ESCLUSIVAMENTE per finalità di ricerca e pubblicazione scientifica (dati anonimizzati).", styles['Normal']))
        story.append(Spacer(1, 15))
        
        story.append(Paragraph("<b>Diritto di Ritiro dalla Ricerca</b>", styles['Heading3']))
        story.append(Paragraph("Il partecipante può ritirarsi dalla ricerca in qualsiasi momento, senza pregiudicare la liceità del trattamento basato sul consenso prestato prima del ritiro. I dati già anonimizzati possono essere conservati se necessari per la ricerca.", styles['Normal']))
        story.append(Spacer(1, 20))
        
        story.append(Paragraph("Data: _________________________", styles['Normal']))
        story.append(Spacer(1, 15))
        story.append(Paragraph("Firma del Partecipante alla Ricerca: _________________________", styles['Normal']))
        story.append(Spacer(1, 15))
        story.append(Paragraph("Firma del Responsabile Scientifico / Ricercatore: _________________________", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Dati Professionista
        story.append(Paragraph("<b>Dati Professionista</b>", styles['Heading3']))
        story.append(Paragraph(xml_esc(titolare['nome_completo']), styles['Normal']))
        if titolare['indirizzo']:
            story.append(Paragraph(xml_esc(titolare['indirizzo']), styles['Normal']))
        if titolare['partita_iva']:
            story.append(Paragraph(f"P.IVA: {xml_esc(titolare['partita_iva'])}", styles['Normal']))
        if titolare['codice_fiscale']:
            story.append(Paragraph(f"CF: {xml_esc(titolare['codice_fiscale'])}", styles['Normal']))
        
        story.append(Spacer(1, 20))
        story.append(Paragraph(f"<i>Modulo generato il {data_gen}</i>", styles['Normal']))
        
        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()
    
    def genera_nomina_incaricato(
        self, user_data, firma_incaricato_png=None, data_firma_iso=None, firma_testuale=None
    ):
        """Genera PDF Nomina come Incaricato del Trattamento (Art. 29 GDPR) - Scenario B: APS = Titolare Unico.

        Se `firma_incaricato_png` è valorizzato (bytes PNG), la firma dell'incaricato è incorporata nel PDF
        (stesso schema dei contratti con firma su schermo).
        """
        from reportlab.platypus import Image
        import os
        
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
        
        # Logo aNETomy piccolo per footer
        logo_anetomy_path = "logo_anetomy_W.png"
        logo_anetomy_img = None
        if os.path.exists(logo_anetomy_path):
            try:
                logo_anetomy_img = Image(logo_anetomy_path, width=1.2*cm, height=0.6*cm)
            except Exception as e:
                print(f"⚠️ Errore caricamento logo aNETomy: {e}")
        
        styles = getSampleStyleSheet()
        story = []
        
        # Prepara dati - Scenario B: APS è il Titolare
        titolare = self.helper.prepare_titolare_aps_context()
        incaricato = self.helper.prepare_titolare_context(user_data)  # Dati del ricercatore
        data_gen = self.helper.get_data_generazione()
        
        # Titolo
        title_style = ParagraphStyle(
            'Title',
            parent=styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#1f2937'),
            spaceAfter=10,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        )
        story.append(Paragraph("NOMINA COME INCARICATO DEL TRATTAMENTO", title_style))
        story.append(Paragraph("ai sensi dell'Art. 29 GDPR", styles['Normal']))
        story.append(Paragraph("Progetto di Ricerca Scientifica 'aNETomy Clinic AI'", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Titolare (APS)
        story.append(Paragraph("<b>IL TITOLARE DEL TRATTAMENTO</b>", styles['Heading3']))
        story.append(Paragraph(titolare['nome_completo'], styles['Normal']))
        story.append(Paragraph(f"Responsabile Scientifico: {titolare.get('responsabile_scientifico', 'Daniele Della Posta')}", styles['Normal']))
        if titolare['indirizzo']:
            story.append(Paragraph(titolare['indirizzo'], styles['Normal']))
        if titolare['partita_iva']:
            story.append(Paragraph(f"P.IVA: {titolare['partita_iva']}", styles['Normal']))
        if titolare['codice_fiscale']:
            story.append(Paragraph(f"Codice Fiscale: {titolare['codice_fiscale']}", styles['Normal']))
        if titolare['pec']:
            story.append(Paragraph(f"PEC: {titolare['pec']}", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Incaricato (Ricercatore)
        story.append(Paragraph("<b>NOMINA COME INCARICATO DEL TRATTAMENTO</b>", styles['Heading3']))
        story.append(Paragraph(f"<b>Nome e Cognome:</b> {incaricato['nome_completo']}", styles['Normal']))
        if incaricato.get('email'):
            story.append(Paragraph(f"<b>Email:</b> {incaricato['email']}", styles['Normal']))
        if incaricato.get('telefono'):
            story.append(Paragraph(f"<b>Telefono:</b> {incaricato['telefono']}", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Contenuto
        content = [
            ("<b>OGGETTO DELLA NOMINA</b>",
             "Il/La sottoscritto/a è nominato/a come <b>Incaricato del Trattamento</b> ai sensi dell'Art. 29 GDPR per le seguenti attività nell'ambito del progetto di ricerca scientifica 'aNETomy Clinic AI': (1) Utilizzo della piattaforma aNETomy Clinic AI per la raccolta dati di partecipanti alla ricerca; (2) Inserimento valutazioni SOAP (Soggettivo, Oggettivo, Analisi, Piano) nel sistema; (3) Validazione obbligatoria (human-in-the-loop, SOP-003) dei risultati AI dalla <b>dashboard paziente</b> dopo persistenza dell'analisi; (4) Raccolta feedback per metriche di usabilità e accuratezza (O2, O3, O4); (5) Partecipazione allo studio di validazione clinica (Fase 2)."),
            ("<b>Finalità ESCLUSIVAMENTE di Ricerca Scientifica:</b>",
             "Tutte le attività devono essere svolte ESCLUSIVAMENTE per finalità di ricerca scientifica, nel rispetto del protocollo di studio approvato dal Comitato Etico. NON è consentito l'utilizzo per finalità commerciali o di assistenza sanitaria clinica."),
            ("<b>OBBLIGHI DELL'INCARICATO</b>",
             "L'Incaricato si impegna a: (1) Rispettare il Protocollo di Studio; (2) Validazione Obbligatoria: completare SOP-003 in dashboard su ogni analisi AI (human-in-the-loop obbligatorio, post-persistenza); (3) Consenso Informato: Ottenere consenso informato da ogni partecipante prima della raccolta dati; (4) Anonimizzazione: Verificare che l'anonimizzazione local-first sia sempre attiva; (5) Configurazione Google Cloud: Configurare correttamente il proprio account Google Cloud per Data Residency EU; (6) Riservatezza: Mantenere la massima riservatezza su tutti i dati trattati; (7) Non Divulgazione: Non divulgare dati, algoritmi o informazioni del progetto a terzi non autorizzati; (8) Notifica Incidenti: Notificare immediatamente al Responsabile Scientifico eventuali violazioni dati; (9) Formazione: Partecipare alla formazione su procedure GDPR e protocollo di ricerca."),
            ("<b>LIMITAZIONI E DIVIETI</b>",
             "<b>DIVIETI ASSOLUTI:</b> Utilizzare i dati per finalità diverse dalla ricerca scientifica; Condividere dati identificativi con terzi non autorizzati; Utilizzare AI esterne con codice/algoritmi proprietari aNETomy; Bypassare la validazione obbligatoria dei risultati AI; Modificare il protocollo di studio senza approvazione Comitato Etico."),
            ("<b>DURATA</b>",
             "La presente nomina ha durata pari alla durata del progetto di ricerca (18 mesi) o fino a revoca da parte del Titolare con preavviso di 30 giorni. La nomina è subordinata al rispetto del protocollo di studio approvato dal Comitato Etico. Eventuali violazioni del protocollo comportano la revoca immediata della nomina."),
        ]
        
        for title, text in content:
            story.append(Spacer(1, 12))
            story.append(Paragraph(title, styles['Heading3']))
            story.append(Paragraph(text, styles['Normal']))
        
        story.append(Spacer(1, 30))
        story.append(Paragraph("<b>Firma Titolare (Responsabile Scientifico):</b> _________________________ <b>Data:</b> ____", styles['Normal']))
        story.append(Spacer(1, 15))
        if firma_incaricato_png:
            story.append(Paragraph("<b>Firma Incaricato</b> (sottoscritta su schermo):", styles['Normal']))
            story.append(Spacer(1, 8))
            _ft_n = (firma_testuale or "").strip()
            if _ft_n:
                from xml.sax.saxutils import escape

                story.append(
                    Paragraph(
                        f"<b>Firmatario (nome e cognome, leggibile):</b> {escape(_ft_n)}",
                        styles["Normal"],
                    )
                )
                story.append(Spacer(1, 6))
            try:
                _sig_buf = io.BytesIO(firma_incaricato_png)
                _sig_buf.seek(0)
                sig_flow = Image(
                    _sig_buf,
                    width=6 * cm,
                    height=2.5 * cm,
                    kind="proportional",
                )
                story.append(sig_flow)
            except Exception as ex:
                story.append(
                    Paragraph(
                        f"<i>Impossibile incorporare l'immagine firma: {ex}</i>",
                        styles["Normal"],
                    )
                )
            if data_firma_iso:
                story.append(Spacer(1, 8))
                story.append(
                    Paragraph(
                        f"<i>Data/ora registrazione firma: {data_firma_iso}</i>",
                        styles["Normal"],
                    )
                )
        else:
            story.append(Paragraph("<b>Firma Incaricato:</b> _________________________ <b>Data:</b> ____", styles['Normal']))
        
        # Footer con logo
        def make_header_footer(logo_img):
            def header_footer(canvas, doc):
                canvas.saveState()
                page_width = A4[0]
                page_height = A4[1]
                right_margin = 2*cm
                bottom_margin = 2*cm
                
                if logo_img:
                    try:
                        logo_width = 1.2*cm
                        logo_height = 0.6*cm
                        today = datetime.now().strftime("%d/%m/%Y %H:%M")
                        canvas.setFont('Helvetica-Oblique', 8)
                        canvas.setFillColor(colors.HexColor('#6b7280'))
                        text_width = canvas.stringWidth(today, 'Helvetica-Oblique', 8)
                        x_text = page_width - right_margin - text_width - logo_width - 0.2*cm
                        y_bottom = bottom_margin - 0.3*cm
                        y_text = y_bottom + (logo_height / 2) - 0.1*cm
                        canvas.drawString(x_text, y_text, today)
                        logo_img.drawOn(canvas, x_text + text_width + 0.2*cm, y_bottom)
                    except Exception as e:
                        print(f"⚠️ Errore disegno logo aNETomy: {e}")
                
                canvas.restoreState()
            return header_footer
        
        header_footer_func = make_header_footer(logo_anetomy_img)
        doc.onFirstPage = header_footer_func
        doc.onLaterPages = header_footer_func
        
        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()
    
    def genera_nomina_responsabile(self, user_data):
        """DEPRECATO - Usare genera_nomina_incaricato() invece. Mantenuto per retrocompatibilità."""
        # Reindirizza alla nuova funzione
        return self.genera_nomina_incaricato(user_data)
        from reportlab.platypus import Image
        import os
        
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
        
        # Logo aNETomy piccolo per footer (in basso a sinistra)
        logo_anetomy_path = "logo_anetomy_W.png"
        logo_anetomy_img = None
        if os.path.exists(logo_anetomy_path):
            try:
                logo_anetomy_img = Image(logo_anetomy_path, width=1.2*cm, height=0.6*cm)
            except Exception as e:
                print(f"⚠️ Errore caricamento logo aNETomy: {e}")
        
        styles = getSampleStyleSheet()
        story = []
        
        # Prepara dati
        cliente = self.helper.prepare_titolare_context(user_data)
        responsabile = self.helper.prepare_responsabile_context()
        data_gen = self.helper.get_data_generazione()
        
        # Titolo
        title_style = ParagraphStyle(
            'Title',
            parent=styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#1f2937'),
            spaceAfter=10,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        )
        story.append(Paragraph("CONTRATTO DI SERVIZIO SAAS PER PROGETTO DI RICERCA", title_style))
        story.append(Paragraph("Licenza d'uso piattaforma 'aNETomy Clinic AI'", styles['Normal']))
        story.append(Paragraph("Progetto di Ricerca Scientifica 'aNETomy Clinic AI'", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Parti
        story.append(Paragraph("<b>LE PARTI</b>", styles['Heading3']))
        story.append(Paragraph("<b>FORNITORE (Licenziante):</b>", styles['Normal']))
        story.append(Paragraph("The Anatomical Network APS", styles['Normal']))
        story.append(Paragraph("Via Fermo 2c • 00182 Roma", styles['Normal']))
        story.append(Paragraph("P.IVA: 08832150588", styles['Normal']))
        story.append(Paragraph("Codice Fiscale: 97944890587", styles['Normal']))
        story.append(Paragraph("PEC: theanatomicalnetwork@pec.aruba.it", styles['Normal']))
        story.append(Paragraph("Telefono: +39 0670307188", styles['Normal']))
        story.append(Paragraph("Responsabile Scientifico: Daniele Della Posta", styles['Normal']))
        story.append(Spacer(1, 10))
        
        story.append(Paragraph("<b>CLIENTE (Licenziatario / Ricercatore):</b>", styles['Normal']))
        story.append(Paragraph(cliente['nome_completo'], styles['Normal']))
        if cliente['indirizzo']:
            story.append(Paragraph(cliente['indirizzo'], styles['Normal']))
        if cliente['partita_iva']:
            story.append(Paragraph(f"P.IVA: {cliente['partita_iva']}", styles['Normal']))
        if cliente['codice_fiscale']:
            story.append(Paragraph(f"Codice Fiscale: {cliente['codice_fiscale']}", styles['Normal']))
        if cliente['telefono']:
            story.append(Paragraph(f"Telefono: {cliente['telefono']}", styles['Normal']))
        if cliente['pec']:
            story.append(Paragraph(f"PEC: {cliente['pec']}", styles['Normal']))
        story.append(Spacer(1, 20))
        
        # Contenuto principale
        content = [
            ("<b>OGGETTO DEL CONTRATTO</b>",
             "Progetto di Ricerca: 'Sviluppo e validazione di un sistema di intelligenza artificiale per l'analisi standardizzata della valutazione medico/fisioterapica basata sul metodo SOAP e sulla codifica ICD-11, con anonimizzazione local-first dei dati sensibili'"),
            ("<b>NATURA DEL PROGETTO</b>",
             "Questo è un progetto di ricerca scientifica pura (Fase 2: Studio di Validazione Clinica). NON è un prodotto commerciale pronto per l'immissione sul mercato. Il sistema è ESCLUSIVAMENTE per finalità di ricerca scientifica."),
            ("<b>Servizi Forniti dal Fornitore (The Anatomical Network APS):</b>",
             "(1) Fornitura in licenza della piattaforma software 'aNETomy Clinic AI' (hosting VPS OVH, Roubaix, Francia - UE); (2) Software di anonimizzazione local-first (PrivacyAnonymizer) installato e gestito sulla VPS OVH; (3) Istruzioni tecniche complete per la configurazione Google Cloud con Data Residency UE; (4) Supporto tecnico limitato alla piattaforma SaaS (configurazione VPS, risoluzione problemi software, utilizzo dell'interfaccia) per le finalità di ricerca. Non include la configurazione, gestione o risoluzione di problemi relativi all'account Google Cloud personale del Cliente, che rimane di sua esclusiva responsabilità; (5) Garanzie tecniche: anonimizzazione locale automatica, sicurezza VPS, conformità GDPR per hosting."),
            ("<b>⚠️ IMPORTANTE - Ruolo del Fornitore:</b>",
             "Il Fornitore fornisce ESCLUSIVAMENTE l'infrastruttura (VPS) e il software di anonimizzazione. Il Fornitore NON tratta dati sanitari dei partecipanti alla ricerca. Il Fornitore NON è responsabile dell'elaborazione AI (che avviene su Google Cloud tramite API Key del Cliente - modello BYOK)."),
            ("<b>RUOLO E RESPONSABILITÀ DEL CLIENTE (RICERCATORE)</b>",
             "Il Cliente è l'unico Titolare del Trattamento dei dati dei partecipanti alla ricerca ai sensi del GDPR. Responsabilità: (1) Trattamento dati: Il Cliente è l'unico responsabile del trattamento dei dati sanitari dei partecipanti alla ricerca; (2) Consenso informato: Il Cliente deve ottenere il consenso informato dei partecipanti prima di registrare dati (rispetto protocollo Comitato Etico); (3) Configurazione Google Cloud (BYOK): Il Cliente utilizza la propria API Key di Google Cloud Vertex AI (modello BYOK); (4) Data Residency UE: Il Cliente DEVE configurare correttamente il proprio account Google Cloud per garantire che i dati vengano elaborati ESCLUSIVAMENTE nella regione EU (europe-west3 o europe-west4); (5) Validazione obbligatoria (Human-in-the-Loop): Il Cliente DEVE completare SOP-003 in dashboard sui risultati AI (post-persistenza in analisi); (6) Rispetto protocollo: Il Cliente deve utilizzare la piattaforma ESCLUSIVAMENTE per finalità di ricerca scientifica, nel rispetto del protocollo approvato dal Comitato Etico; (7) Proprietà account Google Cloud: L'account Google Cloud è di proprietà e sotto responsabilità ESCLUSIVA del Cliente, non del Fornitore."),
            ("<b>Separazione Responsabilità:</b>",
             "Il Fornitore è responsabile del <b>software di anonimizzazione locale sulla VPS</b> (asset tecnologico fondamentale per il brevetto). Il Cliente (Ricercatore) è responsabile della <b>propria API Key e della scelta dei server UE</b> sulla propria console Google Cloud. Il Fornitore fornisce istruzioni tecniche complete e reminder automatici, ma <b>non può configurare direttamente</b> l'account Google Cloud del Cliente (limitazione tecnica Google). Il Fornitore <b>è sollevato da ogni responsabilità</b> derivante da configurazioni errate della regione di elaborazione da parte del Cliente."),
            ("<b>LIMITAZIONE DI RESPONSABILITÀ</b>",
             "Il Fornitore fornisce ESCLUSIVAMENTE uno strumento software per la ricerca. Il Cliente è responsabile dell'uso corretto della piattaforma e della configurazione BYOK. Il Fornitore NON è responsabile di: elaborazione AI (che avviene su Google Cloud tramite API Key del Cliente), configurazione account Google Cloud del Cliente, scelta della regione di elaborazione Google Cloud, validazione dei risultati AI, gestione consensi informati dei partecipanti, conformità al protocollo di ricerca, uso della piattaforma per finalità diverse dalla ricerca (proibito)."),
            ("<b>⚠️ DIVIETO ASSOLUTO:</b>",
             "È VIETATO utilizzare la piattaforma per finalità commerciali o di assistenza sanitaria clinica. La piattaforma è ESCLUSIVAMENTE per finalità di ricerca scientifica nel rispetto del protocollo approvato dal Comitato Etico."),
            ("<b>PROPRIETÀ INTELLETTUALE</b>",
             "La piattaforma software 'aNETomy Clinic AI', inclusi algoritmi, architetture software, metodologie cliniche e modelli di dati, è di proprietà esclusiva del Fornitore (The Anatomical Network APS) e costituisce patrimonio di know-how di rilevante valore tecnico, scientifico e brevettabile. Il software di anonimizzazione local-first (PrivacyAnonymizer) è un asset tecnologico fondamentale e punto chiave per protezione brevettuale. Il Cliente non acquisisce alcun diritto di proprietà sulla piattaforma. La licenza è limitata all'uso per finalità di ricerca durante la durata del contratto."),
            ("<b>DURATA E RINNOVO</b>",
             "Il presente contratto ha durata pari alla durata del progetto di ricerca (18 mesi) o fino a revoca da parte di una delle parti con preavviso di 30 giorni. Il contratto è subordinato al rispetto del protocollo di studio approvato dal Comitato Etico. Eventuali modifiche al protocollo richiedono aggiornamento del presente contratto."),
            ("<b>CONFORMITÀ GDPR E RICERCA</b>",
             "Base Giuridica: Art. 6(1)(e) GDPR (interesse pubblico - ricerca scientifica), Art. 9(2)(i) GDPR (interessi pubblici nel settore della sanità pubblica - ricerca scientifica), Art. 9(2)(a) GDPR (consenso esplicito per finalità di ricerca). Esenzione AI Act: Il progetto è esente dall'AI Act ai sensi dell'Art. 2(5) - Ricerca Scientifica. Titolare del Trattamento: Il Cliente (Ricercatore) è l'unico Titolare del Trattamento dei dati dei partecipanti alla ricerca. Il Fornitore fornisce solo l'infrastruttura e il software di anonimizzazione."),
        ]
        
        for title, text in content:
            story.append(Spacer(1, 12))
            story.append(Paragraph(title, styles['Heading3']))
            story.append(Paragraph(text, styles['Normal']))
        
        story.append(Spacer(1, 30))
        story.append(Paragraph("<b>Firma Fornitore (The Anatomical Network APS):</b> _________________________ <b>Data:</b> ____", styles['Normal']))
        story.append(Spacer(1, 15))
        story.append(Paragraph("<b>Firma Cliente (Ricercatore):</b> _________________________ <b>Data:</b> ____", styles['Normal']))
        
        # Funzione per header e footer con logo aNETomy in basso a destra
        # Usa una closure per catturare logo_anetomy_img dallo scope esterno
        def make_header_footer(logo_img):
            def header_footer(canvas, doc):
                canvas.saveState()
                page_width = A4[0]
                page_height = A4[1]
                right_margin = 2*cm
                bottom_margin = 2*cm
                
                # FOOTER: Logo aNETomy piccolo in basso a destra con data e orario
                if logo_img:
                    try:
                        logo_width = 1.2*cm
                        logo_height = 0.6*cm
                        
                        # Data e orario di stampa
                        today = datetime.now().strftime("%d/%m/%Y %H:%M")
                        canvas.setFont('Helvetica-Oblique', 8)
                        canvas.setFillColor(colors.HexColor('#6b7280'))
                        text_width = canvas.stringWidth(today, 'Helvetica-Oblique', 8)
                        
                        # Posiziona data a destra, poi logo accanto
                        x_text = page_width - right_margin - text_width - logo_width - 0.2*cm
                        y_bottom = bottom_margin - 0.3*cm
                        y_text = y_bottom + (logo_height / 2) - 0.1*cm
                        
                        # Disegna prima la data, poi il logo
                        canvas.drawString(x_text, y_text, today)
                        logo_img.drawOn(canvas, x_text + text_width + 0.2*cm, y_bottom)
                    except Exception as e:
                        print(f"⚠️ Errore disegno logo aNETomy: {e}")
                
                canvas.restoreState()
            return header_footer
        
        header_footer_func = make_header_footer(logo_anetomy_img)
        doc.onFirstPage = header_footer_func
        doc.onLaterPages = header_footer_func
        
        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

    def genera_copia_consensi_firmati_paziente(
        self,
        paziente: dict,
        ultima_firma: dict,
        logo_professionista_path: Optional[str] = None,
        dati_professionista: Optional[Dict[str, Any]] = None,
        ruolo_generatore: Optional[str] = None,
        codice_paziente_scheda: Optional[str] = None,
    ) -> bytes:
        """Genera PDF 'Copia consensi firmati' con informativa, consensi e firma. Testata: logo professionista. Footer: a sinistra dati professionista, a destra data + logo aNETomy.
        `codice_paziente_scheda`: ignorato per l'intestazione paziente (non si stampa il codice scheda)."""
        import base64
        import os
        from reportlab.platypus import Image as RLImage

        dati_eff = resolve_branding_for_canvas(dati_professionista, ruolo_generatore)

        buffer = io.BytesIO()
        top_margin = 3.5 * cm
        # La cornice del testo deve finire SOPRA la banda footer (linea ~3.5 cm dal basso + logo/data)
        bottom_margin = 4.4 * cm
        doc = SimpleDocTemplate(
            buffer, pagesize=A4,
            leftMargin=2*cm, rightMargin=2*cm,
            topMargin=top_margin, bottomMargin=bottom_margin
        )
        styles = getSampleStyleSheet()
        story = []

        # Logo professionista in testata (se admin: logo istituzionale APS); logo aNETomy + data in footer
        logo_pro_path = (logo_professionista_path or "").strip() if logo_professionista_path else None
        if is_admin_role(ruolo_generatore):
            logo_pro_path = None
            aps_br = aps_contratto_nda_canvas_branding()
            inst = (aps_br.get("logo_personalizzato") or "").strip()
            if inst and os.path.exists(inst):
                logo_pro_path = inst
        elif not logo_pro_path or not os.path.exists(logo_pro_path):
            logo_pro_path = None
            try:
                from ui.components import UIComponents
                logo_pro_path = UIComponents._load_logo_partner() or UIComponents._resolve_asset(
                    "logo_professionista.png"
                )
            except Exception:
                for fallback in ("Loghi_partner.png", "logo_professionista.png"):
                    if os.path.exists(fallback):
                        logo_pro_path = fallback
                        break
        try:
            from ui.components import UIComponents
            logo_anetomy_path = UIComponents._load_logo_anetomy()
        except Exception:
            logo_anetomy_path = "logo_anetomy_W.png" if os.path.exists("logo_anetomy_W.png") else None

        # Flowable Image per header/footer (come nei report terapeutici) così la trasparenza PNG è rispettata
        logo_pro_img = None
        logo_pro_w = logo_pro_h = 0
        if logo_pro_path:
            try:
                from reportlab.lib.utils import ImageReader
                img_reader = ImageReader(logo_pro_path)
                iw, ih = img_reader.getSize()
                max_h = 1.8 * cm
                scale = min(1, max_h / ih) if ih else 1
                logo_pro_w, logo_pro_h = iw * scale, ih * scale
                logo_pro_img = RLImage(logo_pro_path, width=logo_pro_w, height=logo_pro_h)
            except Exception:
                logo_pro_img = None
        logo_anetomy_img = None
        if logo_anetomy_path:
            try:
                logo_anetomy_img = RLImage(logo_anetomy_path, width=1.2 * cm, height=0.6 * cm)
            except Exception:
                logo_anetomy_img = None

        # Righe per il footer sinistro (dati professionista o APS se admin)
        footer_left_lines = []
        if dati_eff:
            footer_report = (dati_eff.get("footer_report") or "").strip()
            if footer_report:
                footer_left_lines = [ln.strip() for ln in footer_report.split("\n") if ln.strip()]
            else:
                nome = (dati_eff.get("nome") or "").strip()
                cognome = (dati_eff.get("cognome") or "").strip()
                nome_completo = f"{nome} {cognome}".strip()
                if nome_completo:
                    footer_left_lines.append(f"Dr. {nome_completo}")
                struttura = (dati_eff.get("struttura") or "").strip()
                if struttura:
                    footer_left_lines.append(struttura)

        def _make_header_footer(logo_pro_flowable, logo_pro_w, logo_pro_h, logo_anetomy_flowable, footer_left):
            def _draw(canvas, doc):
                canvas.saveState()
                page_w = A4[0]
                page_h = A4[1]
                left_m = 2 * cm
                right_m = 2 * cm
                # Testata: logo professionista centrato in alto (drawOn preserva trasparenza PNG)
                if logo_pro_flowable:
                    try:
                        x = (page_w - logo_pro_w) / 2
                        y = page_h - top_margin + 0.3 * cm
                        logo_pro_flowable.drawOn(canvas, x, y)
                    except Exception:
                        pass
                # Footer: linea separatrice
                y_line_footer = 3.5 * cm
                canvas.setStrokeColor(colors.black)
                canvas.setLineWidth(0.5)
                canvas.line(left_m, y_line_footer, page_w - right_m, y_line_footer)
                # Footer sinistro: dati professionista
                footer_font_size = 9
                canvas.setFillColor(colors.HexColor("#1f2937"))
                y_footer_start = y_line_footer - 0.8 * cm
                for i, line in enumerate(footer_left):
                    y_pos = y_footer_start - (i * 0.4 * cm)
                    if i == 0:
                        canvas.setFont("Helvetica-Bold", footer_font_size)
                    else:
                        canvas.setFont("Helvetica", footer_font_size)
                    canvas.drawString(left_m, y_pos, line)
                # Footer destro: data stampa + logo aNETomy
                data_stampa = datetime.now().strftime("%d/%m/%Y %H:%M")
                canvas.setFont("Helvetica-Oblique", 8)
                canvas.setFillColor(colors.HexColor("#6b7280"))
                text_w = canvas.stringWidth(data_stampa, "Helvetica-Oblique", 8)
                bottom_m = bottom_margin - 0.3 * cm
                x_date = page_w - right_m - text_w
                lw, lh = 1.2 * cm, 0.6 * cm
                if logo_anetomy_flowable:
                    try:
                        x_logo = x_date - lw - 0.2 * cm
                        logo_anetomy_flowable.drawOn(canvas, x_logo, bottom_m)
                        canvas.drawString(x_date, bottom_m + (lh / 2) - 0.1 * cm, data_stampa)
                    except Exception:
                        canvas.drawString(x_date, bottom_m, data_stampa)
                else:
                    canvas.drawString(x_date, bottom_m, data_stampa)
                canvas.restoreState()
            return _draw

        doc.onFirstPage = _make_header_footer(logo_pro_img, logo_pro_w, logo_pro_h, logo_anetomy_img, footer_left_lines)
        doc.onLaterPages = _make_header_footer(logo_pro_img, logo_pro_w, logo_pro_h, logo_anetomy_img, footer_left_lines)

        # ---------- 1. INFORMATIVA PRIVACY (completa) ----------
        title_style = ParagraphStyle(
            "TitleInfo", parent=styles["Heading1"], fontSize=14, textColor=colors.HexColor("#1f2937"),
            spaceAfter=6, alignment=TA_CENTER, fontName="Helvetica-Bold",
        )
        from xml.sax.saxutils import escape as xml_esc
        from core.informativa_paziente import (
            get_informativa_sezioni_unificate_per_pdf,
            formato_intestazione_paziente_pdf_lines,
            VERSIONE_INFORMATIVA_UNIFICATA,
        )

        sezione_titolo_style = ParagraphStyle(
            "CopiaConsensiSezioneTitolo",
            parent=styles["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            keepWithNext=1,
            spaceAfter=4,
            spaceBefore=2,
        )
        body_justify = ParagraphStyle(
            "CopiaConsensiBody",
            parent=styles["Normal"],
            alignment=TA_JUSTIFY,
        )

        story.append(Paragraph("INFORMATIVA PRIVACY UNIFICATA", title_style))
        story.append(Paragraph("per i Pazienti di aNETomy Clinic AI (Art. 13 GDPR)", styles["Normal"]))
        story.append(Spacer(1, 12))

        plines = formato_intestazione_paziente_pdf_lines(paziente)
        if plines:
            story.append(Paragraph("<b>Dati del paziente</b>", styles["Heading3"]))
            for ln in plines:
                story.append(Paragraph(ln, styles["Normal"]))
            story.append(Spacer(1, 10))

        for titolo, testo in get_informativa_sezioni_unificate_per_pdf():
            story.append(Paragraph(f"<b>{xml_esc(titolo)}</b>", sezione_titolo_style))
            story.append(Paragraph(xml_esc(testo), body_justify))
            story.append(Spacer(1, 8))
        story.append(
            Paragraph(
                f"<i>Documento informativa privacy unificata – Versione {xml_esc(VERSIONE_INFORMATIVA_UNIFICATA)}</i>",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 20))

        # ---------- 2. RIEPILOGO CONSENSI E FIRMA (subito sotto paragrafo 8, senza PageBreak: non invade lo spazio della normativa) ----------
        data_firma = ultima_firma.get("data_firma") or ""
        if data_firma:
            try:
                data_firma_str = str(data_firma)[:19].replace("T", " ")
            except Exception:
                data_firma_str = str(data_firma)
        else:
            data_firma_str = "—"

        story.append(Paragraph("Copia consensi firmati", title_style))
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>Data e ora della firma digitale (portale):</b> " + data_firma_str, styles["Normal"]))
        story.append(Spacer(1, 6))
        story.append(Paragraph("<b>Riepilogo consensi:</b>", styles["Heading3"]))
        c1 = paziente.get("consenso_trattamento_dati")
        d1 = (paziente.get("data_consenso_trattamento") or "—")
        story.append(Paragraph(f"• Trattamento dati (GDPR): <b>{'Sì' if c1 else 'No'}</b> — {d1}", styles["Normal"]))
        c2 = paziente.get("consenso_marketing")
        d2 = (paziente.get("data_consenso_marketing") or "—")
        story.append(Paragraph(f"• Marketing: <b>{'Sì' if c2 else 'No'}</b> — {d2}", styles["Normal"]))
        c3 = paziente.get("consenso_ricerca_ai")
        d3 = (paziente.get("data_consenso_ricerca_ai") or "—")
        story.append(Paragraph(f"• Ricerca/AI: <b>{'Sì' if c3 else 'No'}</b> — {d3}", styles["Normal"]))
        c4 = paziente.get("consenso_fatturazione_ts_fse")
        d4 = (paziente.get("data_consenso_fatturazione_ts_fse") or "—")
        story.append(
            Paragraph(
                f"• Fatturazione, TS e FSE: <b>{'Sì' if c4 else 'No'}</b> — {d4}",
                styles["Normal"],
            )
        )
        c5 = paziente.get("consenso_prestazioni_cliniche_pagante")
        d5 = (paziente.get("data_consenso_prestazioni_cliniche_pagante") or "—")
        story.append(
            Paragraph(
                f"• Assistenza clinica e prestazioni: <b>{'Sì' if c5 else 'No'}</b> — {d5}",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 6))
        story.append(Paragraph("Il paziente ha ricevuto l'informativa sopra e ha apposto la firma digitale dal portale.", styles["Normal"]))
        story.append(Spacer(1, 4))
        firma_b64 = ultima_firma.get("firma_base64") if isinstance(ultima_firma.get("firma_base64"), str) else None
        if firma_b64 and firma_b64.strip():
            try:
                img_bytes = base64.b64decode(firma_b64)
                img_stream = io.BytesIO(img_bytes)
                pl_img = RLImage(img_stream, width=10*cm, height=2.8*cm)
                story.append(Paragraph("<b>Firma del paziente:</b>", styles["Normal"]))
                story.append(pl_img)
            except Exception:
                story.append(Paragraph("(Firma registrata; immagine non disponibile in questo PDF)", styles["Normal"]))
        else:
            story.append(Paragraph("(Firma registrata)", styles["Normal"]))

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

