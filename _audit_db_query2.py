import sqlite3
import json
import re
from pathlib import Path

db = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
out_dir = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()

ids = [471, 475, 476, 479, 480, 481]
print("=== ANALISI LINK ===")
for aid in ids:
    r = cur.execute(
        "SELECT id, paziente_id, colloquio_id, data_analisi, modello_utilizzato, "
        "length(analisi_soap) AS soap_len FROM analisi WHERE id=?",
        (aid,),
    ).fetchone()
    if not r:
        print(f"MISSING {aid}")
        continue
    print(dict(r))

print("\n=== COLLOQUI 153/194 ===")
for cid in [153, 194]:
    r = cur.execute(
        "SELECT id, paziente_id, data_colloquio, "
        "length(coalesce(testo_colloquio_grezzo,'')) AS grezzo_len, "
        "length(coalesce(testo_colloquio_pulito,'')) AS pulito_len, "
        "length(coalesce(testo_colloquio,'')) AS testo_len, "
        "length(coalesce(step1_clinical_extract,'')) AS step1_len "
        "FROM colloqui WHERE id=?",
        (cid,),
    ).fetchone()
    print(dict(r) if r else f"MISSING {cid}")

# dump grezzo for 153/194
for cid in [153, 194]:
    r = cur.execute(
        "SELECT testo_colloquio_grezzo, testo_colloquio, testo_colloquio_pulito "
        "FROM colloqui WHERE id=?",
        (cid,),
    ).fetchone()
    grezzo = (r["testo_colloquio_grezzo"] or r["testo_colloquio"] or "") if r else ""
    (out_dir / f"_audit_grezzo_{cid}.txt").write_text(grezzo, encoding="utf-8")
    print(f"wrote grezzo {cid}: {len(grezzo)} chars")

def extract_s(soap_obj):
    """Try common shapes for S fields."""
    if soap_obj is None:
        return {}
    if isinstance(soap_obj, str):
        try:
            soap_obj = json.loads(soap_obj)
        except Exception:
            return {"_raw_prefix": soap_obj[:500]}
    # navigate common nesting
    candidates = [soap_obj]
    for key in ("soap", "SOAP", "analisi", "data", "result"):
        if isinstance(soap_obj, dict) and key in soap_obj:
            candidates.append(soap_obj[key])
    out = {}
    for obj in candidates:
        if not isinstance(obj, dict):
            continue
        s = obj.get("S") or obj.get("s") or obj.get("subjective") or obj.get("SOGGETTIVO")
        if isinstance(s, dict):
            out = s
            break
        # flat keys
        for k in (
            "descrizione_sintomi",
            "storia_clinica",
            "fattori_aggravanti",
            "fattori_allevianti",
            "motivo_consulto",
            "anamnesi_patologica_remota",
            "medicazioni_attuali",
        ):
            if k in obj:
                out[k] = obj[k]
    return out

for aid in ids:
    r = cur.execute("SELECT analisi_soap FROM analisi WHERE id=?", (aid,)).fetchone()
    if not r:
        continue
    raw = r["analisi_soap"] or ""
    try:
        soap = json.loads(raw)
    except Exception:
        soap = raw
    # save top-level keys
    keys = list(soap.keys()) if isinstance(soap, dict) else type(soap).__name__
    print(f"\n=== analisi {aid} top keys: {keys}")
    s = extract_s(soap)
    # also try deeper
    if not s and isinstance(soap, dict):
        # dump nested path hints
        def walk(o, path="", depth=0):
            if depth > 4:
                return
            if isinstance(o, dict):
                for k, v in o.items():
                    p = f"{path}.{k}" if path else k
                    if k.lower() in ("s", "subjective", "soggettivo", "descrizione_sintomi"):
                        print(f"  FOUND {p}: {type(v).__name__}")
                        if isinstance(v, (str, list)):
                            print(f"    preview: {str(v)[:200]}")
                        elif isinstance(v, dict):
                            print(f"    keys: {list(v.keys())[:30]}")
                    walk(v, p, depth + 1)
            elif isinstance(o, list) and o and depth < 3:
                walk(o[0], path + "[0]", depth + 1)
        walk(soap)
    # write S extract
    blob = json.dumps(s, ensure_ascii=False, indent=2) if s else ""
    if not blob and isinstance(soap, dict):
        # fallback: write full soap truncated keys of interest
        for path_keys in [
            ("subjective",),
            ("S",),
            ("soap", "S"),
            ("soap", "subjective"),
            ("dati", "S"),
            ("estrazione", "S"),
        ]:
            cur_o = soap
            ok = True
            for k in path_keys:
                if isinstance(cur_o, dict) and k in cur_o:
                    cur_o = cur_o[k]
                else:
                    ok = False
                    break
            if ok:
                blob = json.dumps(cur_o, ensure_ascii=False, indent=2)
                break
    (out_dir / f"_audit_analisi_{aid}_S.json").write_text(blob or str(soap)[:3000], encoding="utf-8")
    # char counts for S fields
    if isinstance(s, dict) and s:
        ds = str(s.get("descrizione_sintomi") or s.get("sintomatologia") or "")
        sc = str(s.get("storia_clinica") or "")
        print(f"  descrizione_sintomi chars={len(ds)}")
        print(f"  storia_clinica chars={len(sc)}")
        print(f"  descrizione preview:\n{ds[:600]}\n---")
