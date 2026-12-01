#!/usr/bin/env bash
# Controllo periodico: nel repository offsite non devono essere tracciati file DB in chiaro.
# Copiare sul VPS lo script in /home/ubuntu/scripts/ (il writer .py può restare sotto APP_ROOT/scripts/).
# Schedulare in crontab (es. settimanale).
#
# Variabili opzionali:
#   REPO_DIR=/home/ubuntu/anetomy_backups_repo (default)
#   OFFSITE_REPO_CHECK_LOG=/home/ubuntu/offsite_repo_check.log (default)
#   APP_ROOT=/home/ubuntu/MiniApp/aNETomy — radice deploy app (default tipico VPS)
#   OFFSITE_CHECK_STATUS_JSON — default: $APP_ROOT/data/offsite_repo_check_status.json
#   OFFSITE_STATUS_WRITER — se assente: cerca accanto a questo .sh, poi $APP_ROOT/scripts/offsite_check_status_writer.py
# Email (opzionale, richiede MTA/msmtp): SEND_OFFSITE_ALERT_EMAIL=1 e ALERT_EMAIL=destinatario

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="${APP_ROOT:-/home/ubuntu/MiniApp/aNETomy}"
REPO_DIR="${REPO_DIR:-/home/ubuntu/anetomy_backups_repo}"
LOG="${OFFSITE_REPO_CHECK_LOG:-/home/ubuntu/offsite_repo_check.log}"
OFFSITE_CHECK_STATUS_JSON="${OFFSITE_CHECK_STATUS_JSON:-$APP_ROOT/data/offsite_repo_check_status.json}"

if [[ -n "${OFFSITE_STATUS_WRITER:-}" ]]; then
  WRITER_PY="$OFFSITE_STATUS_WRITER"
elif [[ -f "$SCRIPT_DIR/offsite_check_status_writer.py" ]]; then
  WRITER_PY="$SCRIPT_DIR/offsite_check_status_writer.py"
elif [[ -f "$APP_ROOT/scripts/offsite_check_status_writer.py" ]]; then
  WRITER_PY="$APP_ROOT/scripts/offsite_check_status_writer.py"
else
  WRITER_PY="$SCRIPT_DIR/offsite_check_status_writer.py"
fi
ALERT_EMAIL="${ALERT_EMAIL:-osteodan@gmail.com}"

BADFILE=$(mktemp)
trap 'rm -f "$BADFILE"' EXIT

_send_alert_email() {
  [[ "${SEND_OFFSITE_ALERT_EMAIL:-0}" == "1" ]] || return 0
  local subj="$1"
  local body="$2"
  local to="$ALERT_EMAIL"
  if command -v mail >/dev/null 2>&1; then
    if echo "$body" | mail -s "$subj" "$to" 2>/dev/null; then
      echo "$(date -Iseconds) Email inviata a $to" >> "$LOG"
      return 0
    fi
  fi
  if command -v sendmail >/dev/null 2>&1; then
    if {
      printf '%s\n' "To: $to"
      printf '%s\n' "Subject: $subj"
      printf '%s\n' "Content-Type: text/plain; charset=UTF-8"
      printf '%s\n' ""
      printf '%s\n' "$body"
    } | sendmail -t 2>/dev/null; then
      echo "$(date -Iseconds) Email inviata (sendmail) a $to" >> "$LOG"
      return 0
    fi
  fi
  echo "$(date -Iseconds) WARN: email richiesta (SEND_OFFSITE_ALERT_EMAIL=1) ma invio non riuscito. Vedi docs/BACKUP_CRON_VPS.md." >> "$LOG"
}

_write_status_ui() {
  # $1 = ok: 1 o 0  $2 = exit_code  $3 = messaggio errore (repo non valido) oppure ""
  local ok_flag="$1"
  local exit_c="$2"
  local err_txt="${3:-}"
  if [[ ! -f "$WRITER_PY" ]]; then
    echo "$(date -Iseconds) WARN: offsite_check_status_writer.py non trovato ($WRITER_PY). Mettilo in $SCRIPT_DIR/ o in $APP_ROOT/scripts/ (o imposta OFFSITE_STATUS_WRITER)." >> "$LOG"
    return 0
  fi
  local cmd=(python3 "$WRITER_PY" "$OFFSITE_CHECK_STATUS_JSON" --exit-code "$exit_c" --repo "$REPO_DIR")
  [[ -n "$err_txt" ]] && cmd+=(--error "$err_txt")
  [[ "$ok_flag" == "1" ]] && cmd+=(--ok)
  [[ -s "$BADFILE" ]] && cmd+=(--bad-files-file "$BADFILE")
  if err_out="$("${cmd[@]}" 2>&1)"; then
    echo "$(date -Iseconds) Stato UI aggiornato: $OFFSITE_CHECK_STATUS_JSON" >> "$LOG"
  else
    echo "$(date -Iseconds) WARN: scrittura stato UI fallita (permessi o path). Dettaglio:" >> "$LOG"
    printf '%s\n' "$err_out" >> "$LOG"
  fi
}

_fail_body() {
  local bad_list="$1"
  cat <<EOF
[aNETomy VPS] Il controllo ha trovato file .db / .sql ancora TRACCIATI da git nel repository offsite.

Repository locale: $REPO_DIR
File intercettati (indice git):
$bad_list

--- Cosa fare sulla VPS (SSH come utente ubuntu) ---

1) Entra nel clone del repo backup:
   cd $REPO_DIR

2) Verifica cosa è tracciato:
   git ls-files '*.db'
   git status

3) Rimuovi dall'INDICE (non basta cancellare il file a mano se resta tracciato):
   git ls-files -z '*.db' | xargs -0 -r git rm --cached
   (ripeti per *.sql se necessario)

4) Assicurati che .gitignore escluda i plaintext:
   echo '*.db' >> .gitignore
   echo '*.sql' >> .gitignore
   git add .gitignore

5) Commit e push:
   git commit -m "Rimossi .db/sql dall indice backup offsite"
   git push origin main

6) Riesegui il controllo:
   bash /home/ubuntu/scripts/check_offsite_backup_repo_plaintext.sh
   tail -n 20 $LOG

Nota: rimuovere i file dall'indice non cancella i dati dalla CRONOLOGIA Git già pushata su GitHub; per quello serve una procedura separata (filter-repo / nuovo repo).

Log completo: $LOG
EOF
}

_error_repo_body() {
  cat <<EOF
[aNETomy VPS] ERRORE: la directory non è un repository git valido.

Atteso: $REPO_DIR/.git

Verifica che il clone esista e che REPO_DIR sia corretto (variabile d'ambiente se serve).

Log: $LOG
EOF
}

if [[ ! -d "$REPO_DIR/.git" ]]; then
  msg="$(date -Iseconds) ERROR: not a git repo: $REPO_DIR"
  echo "$msg" | tee -a "$LOG"
  : > "$BADFILE"
  _write_status_ui 0 2 "Directory non è un repository git valido: $REPO_DIR"
  _send_alert_email "[aNETomy] FAIL check offsite repo — directory non valida" "$(_error_repo_body)"
  exit 2
fi

cd "$REPO_DIR"

BAD=$(git ls-files | grep -E '\.(db|sql)(\.gz)?$' || true)
if [[ -n "$BAD" ]]; then
  printf '%s\n' "$BAD" > "$BADFILE"
else
  : > "$BADFILE"
fi

{
  echo "=================================================="
  echo "$(date -Iseconds) CHECK start repo=$REPO_DIR"
  if [[ -n "$BAD" ]]; then
    echo "ALERT: file potenzialmente sensibili tracciati da git:"
    echo "$BAD"
    echo "Esito: FAIL"
  else
    echo "OK: nessun .db / .sql (né .gz) tracciato nell'indice git."
    echo "Esito: OK"
  fi
  echo "$(date -Iseconds) CHECK end"
} >> "$LOG"

if [[ -n "$BAD" ]]; then
  _write_status_ui 0 1 ""
  _send_alert_email "[aNETomy] FAIL check offsite — .db/.sql tracciati in git" "$(_fail_body "$BAD")"
  exit 1
fi

_write_status_ui 1 0 ""
exit 0
