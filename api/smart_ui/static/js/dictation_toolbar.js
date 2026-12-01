/**
 * Shared dictation toolbar (Sessione / Registra / Pausa) for Smart UI.
 *
 * Plain-append mode (default): text goes into the target textarea as-is.
 * Used by profilo note_operatore (already CLINICO by field — no mic markers).
 *
 * Colloquio keeps its own mic-marker script; this module avoids duplicating
 * the GCP / Web Speech / voice-command engine for other fields.
 */
(function (global) {
  "use strict";

  var SPOKEN_CMDS = [
    [/punto\s+e\s+virgola/gi, ";"],
    [/punto\s+interrogativo/gi, "?"],
    [/punto\s+esclamativo/gi, "!"],
    [/due\s+punti/gi, ":"],
    [/nuova\s+riga/gi, "\n"],
    [/a\s+capo/gi, "\n"],
    [/virgola/gi, ","],
    [/punto/gi, "."],
  ];
  var SENTENCE_CUES =
    "poi|quindi|per[oò]|comunque|allora|inoltre|adesso|ok|okay|infatti|tuttavia";

  function _wbReplace(src, re, repl) {
    var out = "";
    var last = 0;
    var m;
    var flags = re.flags.indexOf("g") >= 0 ? re.flags : re.flags + "g";
    var r = new RegExp(re.source, flags);
    while ((m = r.exec(src)) !== null) {
      var start = m.index;
      var end = start + m[0].length;
      var before = start > 0 ? src.charAt(start - 1) : "";
      var after = end < src.length ? src.charAt(end) : "";
      if (/[\wÀ-ÿ]/i.test(before) || /[\wÀ-ÿ]/i.test(after)) {
        continue;
      }
      out += src.slice(last, start) + repl;
      last = end;
    }
    out += src.slice(last);
    return out;
  }

  function applySpokenPunctuationCommands(text) {
    if (!text) return text || "";
    var out = String(text);
    for (var i = 0; i < SPOKEN_CMDS.length; i++) {
      out = _wbReplace(out, SPOKEN_CMDS[i][0], SPOKEN_CMDS[i][1]);
    }
    out = out.replace(/\s+([.,;:!?])/g, "$1");
    out = out.replace(/([.,;:!?])(?=[^\s\n.,;:!?])/g, "$1 ");
    out = out.replace(/[^\S\n]+/g, " ");
    out = out.replace(/ *\n */g, "\n");
    return out;
  }

  function hasStrongPunct(text) {
    return /[.!?]/.test(text || "");
  }

  function lightItalianPunctuate(text, force) {
    if (!text || !String(text).trim()) return text || "";
    var t = String(text).replace(/\r\n/g, "\n");
    t = applySpokenPunctuationCommands(t);
    var insertPeriods = force || !hasStrongPunct(t);
    if (insertPeriods) {
      var cueRe = new RegExp(
        "([a-zàèéìòù])\\s+(" + SENTENCE_CUES + ")\\b",
        "gi"
      );
      t = t.replace(cueRe, function (_m, prev, cue) {
        return prev + ". " + cue;
      });
    }
    t = t.replace(/([.!?])([A-ZÀÈÉÌÒÙa-zàèéìòù])/g, "$1 $2");
    t = t.replace(/([,;:])([^\s\d\n])/g, "$1 $2");
    t = t.replace(/[^\S\n]{2,}/g, " ");
    t = t.replace(/ +([,.;:!?])/g, "$1");
    t = t.replace(/([.!?]){2,}/g, "$1");
    t = t.replace(/([.!?]\s+)([a-zàèéìòù])/g, function (_m, a, b) {
      return a + b.toUpperCase();
    });
    t = t.replace(/(^|\n)([a-zàèéìòù])/g, function (_m, a, b) {
      return a + b.toUpperCase();
    });
    t = t.trim();
    if (
      t &&
      t.charAt(0).toLowerCase() === t.charAt(0) &&
      /[a-zàèéìòù]/.test(t.charAt(0))
    ) {
      t = t.charAt(0).toUpperCase() + t.slice(1);
    }
    return t;
  }

  function matchVoiceCmd(utterance) {
    var t = String(utterance || "")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
    t = t.replace(/[.!?…,;:]+$/, "").trim();
    if (!t || t.length > 48) return null;
    if (
      t === "registra" ||
      t === "riprendi" ||
      t.indexOf("registra") === 0 ||
      t.indexOf("riprendi") === 0
    ) {
      return "registra";
    }
    if (
      t === "pausa" ||
      t === "stop" ||
      t === "ferma" ||
      t.indexOf("pausa") === 0 ||
      t.indexOf("stop registrazione") === 0 ||
      t.indexOf("ferma registrazione") === 0
    ) {
      return "pausa";
    }
    return null;
  }

  function el(ref) {
    if (!ref) return null;
    if (typeof ref === "string") return document.getElementById(ref);
    return ref;
  }

  function appendPlain(area, t, sep) {
    if (!area || !(t || "").trim()) return;
    var cur = area.value || "";
    var add = String(t).replace(/^\s+/, "").replace(/\s+$/, "");
    if (!add) return;
    if (!cur) {
      area.value = add;
    } else if (sep === "\n") {
      area.value = cur.replace(/\s+$/, "") + "\n" + add;
    } else if (/\s$/.test(cur)) {
      area.value = cur + add;
    } else {
      area.value = cur + " " + add;
    }
    try {
      area.focus();
      area.scrollTop = area.scrollHeight;
    } catch (e) {}
  }

  /**
   * @param {object} opts
   * @param {HTMLTextAreaElement|string} opts.area
   * @param {HTMLElement|string} [opts.btnSession]
   * @param {HTMLElement|string} [opts.btnStart]
   * @param {HTMLElement|string} [opts.btnStop]
   * @param {HTMLElement|string} [opts.btnPunct]
   * @param {HTMLElement|string} [opts.statusEl]
   * @param {HTMLElement|string} [opts.interimEl]
   * @param {HTMLElement|string} [opts.errorEl]
   * @param {boolean} [opts.useGcp]
   * @param {boolean} [opts.useLegacy]
   * @param {string} [opts.sttUrl]
   * @param {number} [opts.chunkMs]
   * @param {string} [opts.sessionLabel] status text after Sessione
   * @param {function} [opts.onCaptureStart] called when mic capture starts
   * @param {function} [opts.onCaptureStop] called when mic capture stops
   * @param {function} [opts.appendFn] custom append(area, text, sep) — mic markers
   */
  function create(opts) {
    opts = opts || {};
    // Evita doppia init sullo stesso toolbar dopo hard refresh / re-exec script
    var toolbarProbe =
      el(opts.toolbar) ||
      (el(opts.btnSession) && el(opts.btnSession).parentElement) ||
      (el(opts.btnStart) && el(opts.btnStart).parentElement) ||
      null;
    if (
      toolbarProbe &&
      typeof toolbarProbe.getAttribute === "function" &&
      toolbarProbe.getAttribute("data-anetomy-dictation") === "1"
    ) {
      return toolbarProbe._anetomyDictationApi || { start: function () {}, stop: function () {}, destroy: function () {} };
    }
    var area = el(opts.area);
    var btnSession = el(opts.btnSession);
    var btnDict = el(opts.btnStart);
    var btnDictStop = el(opts.btnStop);
    var btnPunct = el(opts.btnPunct);
    var dictStatus = el(opts.statusEl);
    var dictInterim = el(opts.interimEl);
    var dictError = el(opts.errorEl);
    var USE_GCP = !!opts.useGcp;
    var USE_LEGACY = !!opts.useLegacy;
    var STT_URL = opts.sttUrl || "";
    var CHUNK_MS = Math.max(1200, Math.min(opts.chunkMs || 2000, 8000));
    var MAX_STT_INFLIGHT = Math.max(1, Math.min(opts.maxSttInflight || 2, 4));
    var onCaptureStart = typeof opts.onCaptureStart === "function" ? opts.onCaptureStart : null;
    var onCaptureStop = typeof opts.onCaptureStop === "function" ? opts.onCaptureStop : null;
    var customAppend = typeof opts.appendFn === "function" ? opts.appendFn : null;
    var sessionLabel =
      opts.sessionLabel ||
      "Sessione attiva. Di’ «registra» / «pausa», oppure usa i pulsanti.";

    var dictWant = false;
    var dictChars = 0;
    var sessionStartLen = 0;
    var sessionStarted = false;
    var dictRec = null;
    var dictRestartTimer = null;
    var dictStarting = false;
    var lastFinalNorm = "";
    var lastInterim = "";
    var mediaStream = null;
    var mediaRecorder = null;
    var chunkRotateTimer = null;
    var chunkRotating = false;
    var chunkStopping = false;
    var chunkIndex = 0;
    var chunkInflight = 0;
    var chunkQueue = [];
    var chunkPending = {};
    var nextAppendIdx = 1;
    var cmdRec = null;
    var cmdWant = false;
    var DICT_FATAL = {
      "not-allowed": 1,
      "service-not-allowed": 1,
      "audio-capture": 1,
    };
    var SR = global.SpeechRecognition || global.webkitSpeechRecognition;

    function setDictStatus(msg) {
      if (dictStatus) dictStatus.textContent = msg || "";
    }
    function setDictError(msg) {
      if (dictError) dictError.textContent = msg || "";
    }
    function setDictInterim(msg) {
      if (dictInterim) dictInterim.textContent = msg || "";
    }
    function listeningLabel(standby) {
      var base = standby ? "In ascolto (standby)" : "In ascolto…";
      return base + (dictChars ? " · " + dictChars + " car." : "");
    }

    function ensureSessionStarted() {
      if (sessionStarted) return;
      sessionStarted = true;
      if (btnSession) {
        btnSession.disabled = true;
        btnSession.textContent = "▶ Attiva";
        btnSession.title = "Sessione attiva";
      }
    }

    function stopDictationUI() {
      dictWant = false;
      if (dictRestartTimer) {
        clearTimeout(dictRestartTimer);
        dictRestartTimer = null;
      }
      dictStarting = false;
      if (btnDict) {
        btnDict.disabled = false;
        btnDict.textContent = "🎤 Registra";
        btnDict.title = "Registra / dettatura";
      }
      if (btnDictStop) btnDictStop.disabled = true;
      setDictInterim("");
    }

    function punctuateSessionSpan() {
      if (!area) return;
      var cur = area.value || "";
      var start = Math.max(0, Math.min(sessionStartLen, cur.length));
      var prefix = cur.slice(0, start);
      var span = cur.slice(start);
      if (!span.trim()) return;
      var cleaned = lightItalianPunctuate(span, false);
      if (cleaned === span) return;
      area.value = prefix + cleaned;
      try {
        area.focus();
        area.scrollTop = area.scrollHeight;
      } catch (e) {}
    }

    function applyPunctuateButton() {
      if (!area) return;
      var start = area.selectionStart;
      var end = area.selectionEnd;
      var cur = area.value || "";
      if (typeof start === "number" && typeof end === "number" && end > start) {
        var mid = cur.slice(start, end);
        var fixed = lightItalianPunctuate(mid, true);
        area.value = cur.slice(0, start) + fixed + cur.slice(end);
        try {
          area.setSelectionRange(start, start + fixed.length);
        } catch (e) {}
        setDictStatus("Punteggiatura applicata alla selezione.");
      } else {
        area.value = lightItalianPunctuate(cur, true);
        setDictStatus("Punteggiatura applicata a tutto il testo.");
      }
    }

    function appendToArea(t, sep) {
      if (customAppend) {
        try {
          customAppend(area, t, sep);
          return;
        } catch (e) {}
      }
      appendPlain(area, t, sep);
    }

    function pickMime() {
      var cands = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/ogg;codecs=opus",
      ];
      if (!global.MediaRecorder) return "";
      for (var i = 0; i < cands.length; i++) {
        try {
          if (MediaRecorder.isTypeSupported(cands[i])) return cands[i];
        } catch (e) {}
      }
      return "";
    }

    function clearChunkRotateTimer() {
      if (chunkRotateTimer) {
        clearTimeout(chunkRotateTimer);
        chunkRotateTimer = null;
      }
    }

    function applyGcpTranscript(t) {
      var mapped = applySpokenPunctuationCommands(t);
      var vcmdGcp = matchVoiceCmd(mapped);
      if (vcmdGcp === "pausa") {
        setDictStatus("Pausa (comando vocale).");
        stopDictation();
        return;
      }
      if (vcmdGcp === "registra") {
        setDictStatus("Registrazione attiva.");
        return;
      }
      appendToArea(mapped, " ");
      dictChars += mapped.replace(/\s+/g, " ").trim().length;
      setDictError("");
    }

    function flushOrderedChunkResults() {
      while (Object.prototype.hasOwnProperty.call(chunkPending, nextAppendIdx)) {
        var t = chunkPending[nextAppendIdx];
        delete chunkPending[nextAppendIdx];
        nextAppendIdx += 1;
        if (t) applyGcpTranscript(t);
      }
      if (dictWant) {
        var backlog = chunkQueue.length + chunkInflight;
        setDictInterim(
          backlog
            ? "Trascrizione… (" + backlog + " in coda)"
            : ""
        );
        setDictStatus(listeningLabel(false));
      } else if (!chunkQueue.length && chunkInflight === 0) {
        setDictInterim("");
      }
    }

    function sendSttChunk(item) {
      chunkInflight += 1;
      var fd = new FormData();
      fd.append("file_audio", item.blob, item.name);
      fd.append("chunk_index", String(item.idx));
      setDictInterim("Trascrizione chunk " + item.idx + "…");
      fetch(STT_URL, { method: "POST", body: fd, credentials: "same-origin" })
        .then(function (r) {
          return r.json().then(function (j) {
            return { okHttp: r.ok, status: r.status, j: j || {} };
          });
        })
        .then(function (res) {
          chunkInflight = Math.max(0, chunkInflight - 1);
          if (!res.okHttp || res.j.ok === false) {
            var err =
              (res.j && res.j.error) || "Errore STT HTTP " + res.status;
            setDictError(err);
            chunkPending[item.idx] = "";
          } else {
            chunkPending[item.idx] = (res.j.text || "").trim();
          }
          flushOrderedChunkResults();
          drainChunkQueue();
          maybeFinishGcpStop();
        })
        .catch(function (e) {
          chunkInflight = Math.max(0, chunkInflight - 1);
          setDictError("Rete STT: " + (e && e.message ? e.message : e));
          chunkPending[item.idx] = "";
          flushOrderedChunkResults();
          drainChunkQueue();
          maybeFinishGcpStop();
        });
    }

    function drainChunkQueue() {
      while (chunkInflight < MAX_STT_INFLIGHT && chunkQueue.length) {
        sendSttChunk(chunkQueue.shift());
      }
    }

    function enqueueBlob(blob) {
      if (!blob || !blob.size) return;
      chunkIndex += 1;
      var ext = (blob.type || "").indexOf("ogg") >= 0 ? "ogg" : "webm";
      chunkQueue.push({
        blob: blob,
        idx: chunkIndex,
        name: "chunk-" + chunkIndex + "." + ext,
      });
      drainChunkQueue();
    }

    function scheduleChunkRotate() {
      clearChunkRotateTimer();
      if (!dictWant || chunkStopping) return;
      chunkRotateTimer = setTimeout(function () {
        chunkRotateTimer = null;
        if (!dictWant || chunkStopping) return;
        if (!mediaRecorder || mediaRecorder.state !== "recording") return;
        chunkRotating = true;
        try {
          mediaRecorder.stop();
        } catch (e) {
          chunkRotating = false;
          scheduleChunkRotate();
        }
      }, CHUNK_MS);
    }

    function startRecorderSegment() {
      if (!dictWant || !mediaStream || chunkStopping) return;
      var mime = pickMime();
      try {
        mediaRecorder = mime
          ? new MediaRecorder(mediaStream, { mimeType: mime })
          : new MediaRecorder(mediaStream);
      } catch (e) {
        mediaRecorder = new MediaRecorder(mediaStream);
      }
      mediaRecorder.ondataavailable = function (ev) {
        if (ev && ev.data) enqueueBlob(ev.data);
      };
      mediaRecorder.onerror = function () {
        setDictError("Errore registrazione microfono.");
        stopGcpDictation();
      };
      mediaRecorder.onstop = function () {
        mediaRecorder = null;
        if (chunkStopping) {
          maybeFinishGcpStop();
          return;
        }
        if (dictWant && chunkRotating) {
          chunkRotating = false;
          startRecorderSegment();
        }
      };
      try {
        // Un blob WebM completo per segmento (timeslice spezza header → STT vuoto).
        mediaRecorder.start();
      } catch (e2) {
        setDictError("Impossibile avviare MediaRecorder.");
        stopGcpDictation();
        return;
      }
      scheduleChunkRotate();
    }

    function stopGcpTracks(keepStream) {
      clearChunkRotateTimer();
      chunkRotating = false;
      if (mediaRecorder) {
        try {
          if (mediaRecorder.state !== "inactive") mediaRecorder.stop();
        } catch (e) {}
        mediaRecorder = null;
      }
      if (!keepStream && mediaStream) {
        try {
          mediaStream.getTracks().forEach(function (t) {
            t.stop();
          });
        } catch (e2) {}
        mediaStream = null;
      }
    }

    function maybeFinishGcpStop() {
      if (!chunkStopping) return;
      if (chunkQueue.length || chunkInflight > 0) return;
      if (mediaRecorder && mediaRecorder.state !== "inactive") return;
      chunkStopping = false;
      stopGcpTracks(false);
      punctuateSessionSpan();
      stopDictationUI();
      setDictStatus(
        dictChars
          ? "Stop. Note aggiornate (" + dictChars + " car.)."
          : "Stop."
      );
      if (onCaptureStop) {
        try {
          onCaptureStop();
        } catch (e) {}
      }
      if (sessionStarted) startVoiceCommandListener();
    }

    function stopGcpDictation() {
      dictWant = false;
      clearChunkRotateTimer();
      chunkRotating = false;
      chunkStopping = true;
      var hadRecorder = !!(mediaRecorder && mediaRecorder.state === "recording");
      if (hadRecorder) {
        try {
          // ondataavailable → onstop → maybeFinishGcpStop (non chiudere prima del blob finale).
          mediaRecorder.stop();
        } catch (e) {
          stopGcpTracks(false);
          maybeFinishGcpStop();
        }
      } else {
        stopGcpTracks(false);
        maybeFinishGcpStop();
      }
      // Safety: non lasciare UI bloccata se STT non risponde.
      setTimeout(function () {
        if (!chunkStopping) return;
        chunkQueue = [];
        chunkInflight = 0;
        chunkPending = {};
        maybeFinishGcpStop();
      }, 12000);
    }

    function startGcpDictation() {
      setDictError("");
      setDictInterim("");
      if (!area) {
        setDictError("Campo note non trovato.");
        return;
      }
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setDictError("Microfono non disponibile in questo browser.");
        return;
      }
      if (!global.MediaRecorder) {
        setDictError("MediaRecorder assente: aggiorna il browser.");
        return;
      }
      if (!STT_URL) {
        setDictError("Endpoint STT non configurato.");
        return;
      }
      dictWant = true;
      chunkStopping = false;
      chunkRotating = false;
      dictChars = 0;
      chunkIndex = 0;
      chunkQueue = [];
      chunkPending = {};
      nextAppendIdx = 1;
      chunkInflight = 0;
      clearChunkRotateTimer();
      sessionStartLen = (area.value || "").length;
      navigator.mediaDevices
        .getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
          },
        })
        .then(function (stream) {
          if (!dictWant) {
            stream.getTracks().forEach(function (t) {
              t.stop();
            });
            return;
          }
          mediaStream = stream;
          startRecorderSegment();
          if (btnDict) {
            btnDict.disabled = true;
            btnDict.textContent = "🎤 On";
          }
          if (btnDictStop) btnDictStop.disabled = false;
          setDictStatus("In ascolto… (cloud APS)");
        })
        .catch(function (e) {
          dictWant = false;
          stopDictationUI();
          setDictError(
            "Permesso microfono negato o non disponibile: " +
              (e && e.message ? e.message : e)
          );
          if (sessionStarted) startVoiceCommandListener();
        });
    }

    function clearDictRestart() {
      if (dictRestartTimer) {
        clearTimeout(dictRestartTimer);
        dictRestartTimer = null;
      }
    }

    function isAlreadyStartedErr(e) {
      if (!e) return false;
      if (e.name === "InvalidStateError") return true;
      var msg = String(e.message || e);
      return /already started|InvalidStateError/i.test(msg);
    }

    function commitPendingInterim() {
      var piece = (lastInterim || "").replace(/\s+/g, " ").trim();
      lastInterim = "";
      if (!piece) return;
      var mapped = applySpokenPunctuationCommands(piece);
      var norm = mapped.replace(/\s+/g, " ").trim().toLowerCase();
      if (norm && norm === lastFinalNorm) return;
      if (norm) lastFinalNorm = norm;
      var vcmd = matchVoiceCmd(mapped);
      if (vcmd === "pausa" || vcmd === "registra") return;
      appendToArea(mapped, " ");
      dictChars += mapped.replace(/\s+/g, " ").trim().length;
    }

    function scheduleDictRestart(fromSilence) {
      clearDictRestart();
      if (!dictWant || !dictRec) return;
      commitPendingInterim();
      if (fromSilence) {
        setDictStatus(listeningLabel(true));
        setDictInterim("");
        setDictError("");
      }
      // Gap minimo: Chrome chiude spesso la sessione; 50ms riduce perdite a bordo.
      dictRestartTimer = setTimeout(function () {
        dictRestartTimer = null;
        if (!dictWant || !dictRec || dictStarting) return;
        dictStarting = true;
        try {
          dictRec.start();
          if (dictWant) setDictStatus(listeningLabel(!!fromSilence));
        } catch (e) {
          if (!isAlreadyStartedErr(e)) {
            dictRestartTimer = setTimeout(function () {
              dictRestartTimer = null;
              if (dictWant) scheduleDictRestart(true);
            }, 120);
          }
        }
        dictStarting = false;
      }, 50);
    }

    function dictErrorMessage(code) {
      var c = String(code || "");
      if (c === "not-allowed" || c === "service-not-allowed") {
        return "Permesso microfono negato. Consenti il microfono per questo sito e riprova.";
      }
      if (c === "network") {
        return "Errore di rete del servizio di riconoscimento. Riprovo…";
      }
      if (c === "no-speech" || c === "aborted") return "";
      if (c === "audio-capture") return "Microfono non disponibile o già in uso.";
      return c ? "Errore dettatura: " + c : "Errore dettatura.";
    }

    function stopLegacyDictation() {
      dictWant = false;
      clearDictRestart();
      commitPendingInterim();
      if (dictRec) {
        try {
          dictRec.onend = null;
          dictRec.stop();
        } catch (e) {}
        try {
          dictRec.abort();
        } catch (e2) {}
      }
      punctuateSessionSpan();
      stopDictationUI();
      setDictStatus(
        dictChars
          ? "Stop. Note aggiornate (" + dictChars + " car.)."
          : "Stop."
      );
    }

    function startLegacyDictation() {
      setDictError("");
      setDictInterim("");
      if (!area) {
        setDictError("Campo note non trovato nella pagina.");
        return;
      }
      if (!SR) {
        setDictError(
          "Dettatura legacy non supportata. Usa Chrome oppure digita/incolla."
        );
        setDictStatus("Non supportata — prova Chrome");
        // Non disabilitare Registra in modo permanente: utente può riprovare / cambiare browser.
        return;
      }
      clearDictRestart();
      dictWant = true;
      dictChars = 0;
      lastFinalNorm = "";
      lastInterim = "";
      sessionStartLen = (area.value || "").length;
      if (!dictRec) {
        dictRec = new SR();
        dictRec.lang = "it-IT";
        dictRec.continuous = true;
        dictRec.interimResults = true;
        dictRec.maxAlternatives = 1;
        dictRec.onresult = function (ev) {
          var interim = "";
          for (var i = ev.resultIndex; i < ev.results.length; i++) {
            var r = ev.results[i];
            var piece = r[0] && r[0].transcript ? r[0].transcript : "";
            if (!piece) continue;
            if (r.isFinal) {
              lastInterim = "";
              var mapped = applySpokenPunctuationCommands(piece);
              var norm = mapped.replace(/\s+/g, " ").trim().toLowerCase();
              if (norm && norm === lastFinalNorm) continue;
              if (norm) lastFinalNorm = norm;
              var vcmd = matchVoiceCmd(mapped);
              if (vcmd === "pausa") {
                setDictStatus("Pausa (comando vocale).");
                stopDictation();
                continue;
              }
              if (vcmd === "registra") {
                setDictStatus("Registrazione attiva.");
                continue;
              }
              appendToArea(mapped, " ");
              dictChars += mapped.replace(/\s+/g, " ").trim().length;
              setDictError("");
            } else {
              interim += piece;
              lastInterim = piece;
              var icmd = matchVoiceCmd(piece);
              if (icmd === "pausa" && dictWant) {
                setDictStatus("Pausa…");
              }
            }
          }
          setDictInterim(interim ? "… " + interim : "");
          if (dictWant) setDictStatus(listeningLabel(false));
        };
        dictRec.onerror = function (ev) {
          var code = (ev && ev.error) || "";
          if (DICT_FATAL[code]) {
            var msgF = dictErrorMessage(code);
            if (msgF) setDictError(msgF);
            dictWant = false;
            clearDictRestart();
            stopDictationUI();
            setDictStatus("Dettatura interrotta");
            return;
          }
          if (code === "no-speech" || code === "aborted") {
            if (dictWant && code === "no-speech") {
              setDictStatus(listeningLabel(true));
              setDictError("");
            }
            return;
          }
          var msg = dictErrorMessage(code);
          if (msg) setDictError(msg);
          if (dictWant) setDictStatus(listeningLabel(true));
        };
        dictRec.onend = function () {
          if (dictWant) {
            scheduleDictRestart(true);
            return;
          }
          punctuateSessionSpan();
          stopDictationUI();
          setDictStatus(
            dictChars
              ? "Terminata. Controlla le note (" + dictChars + " car.)."
              : "Terminata."
          );
        };
      }
      dictStarting = true;
      try {
        dictRec.start();
      } catch (e) {
        dictStarting = false;
        if (!(isAlreadyStartedErr(e) && dictWant)) {
          dictWant = false;
          stopDictationUI();
          setDictError(
            "Impossibile avviare la dettatura: " +
              (e && e.message ? e.message : e)
          );
          return;
        }
      }
      dictStarting = false;
      if (btnDict) {
        btnDict.disabled = true;
        btnDict.textContent = "🎤 On";
      }
      if (btnDictStop) btnDictStop.disabled = false;
      setDictStatus("In ascolto… (legacy Web Speech)");
    }

    function startDictation() {
      ensureSessionStarted();
      // Un solo SpeechRecognition alla volta: ferma il canale comandi prima del mic.
      stopVoiceCommandListener();
      if (onCaptureStart) {
        try {
          onCaptureStart();
        } catch (e) {}
      }
      if (USE_GCP) return startGcpDictation();
      if (USE_LEGACY) {
        startLegacyDictation();
        // Se legacy non è partito (no SR / errore), ripristina ascolto comandi.
        if (!dictWant && sessionStarted) {
          if (onCaptureStop) {
            try {
              onCaptureStop();
            } catch (e2) {}
          }
          startVoiceCommandListener();
        }
        return;
      }
      setDictError(
        "Dettatura non attiva. Usa Chrome su http://localhost (o HTTPS), oppure Preferenze → Dettatura cloud."
      );
      setDictStatus("Mic non disponibile");
      if (onCaptureStop) {
        try {
          onCaptureStop();
        } catch (e3) {}
      }
      if (sessionStarted) startVoiceCommandListener();
    }

    function stopDictation() {
      if (USE_GCP) {
        // Stop async: flush ultimo segmento + coda STT; callback in maybeFinishGcpStop.
        stopGcpDictation();
        return;
      }
      stopLegacyDictation();
      if (onCaptureStop) {
        try {
          onCaptureStop();
        } catch (e) {}
      }
      if (sessionStarted) startVoiceCommandListener();
    }

    function startVoiceCommandListener() {
      // Comandi «registra»/«pausa» via Web Speech anche in modalità GCP (standby).
      if (!SR || cmdWant || dictWant) return;
      cmdWant = true;
      if (!cmdRec) {
        cmdRec = new SR();
        cmdRec.lang = "it-IT";
        cmdRec.continuous = true;
        cmdRec.interimResults = true;
        cmdRec.maxAlternatives = 1;
        cmdRec.onresult = function (ev) {
          if (dictWant) return;
          for (var i = ev.resultIndex; i < ev.results.length; i++) {
            var r = ev.results[i];
            if (!r.isFinal) continue;
            var piece = r[0] && r[0].transcript ? r[0].transcript : "";
            var cmd = matchVoiceCmd(piece);
            if (cmd === "registra") {
              setDictStatus("Comando «registra» → avvio cattura.");
              startDictation();
              return;
            }
            if (cmd === "pausa") {
              setDictStatus("Già in pausa. Di’ «registra» per riprendere.");
            }
          }
        };
        cmdRec.onerror = function () {};
        cmdRec.onend = function () {
          if (cmdWant && sessionStarted && !dictWant) {
            try {
              cmdRec.start();
            } catch (e) {}
          }
        };
      }
      try {
        cmdRec.start();
      } catch (e) {}
    }

    function stopVoiceCommandListener() {
      cmdWant = false;
      if (cmdRec) {
        try {
          cmdRec.onend = null;
          cmdRec.stop();
        } catch (e) {}
        try {
          cmdRec.abort();
        } catch (e2) {}
      }
    }

    function onToolbarClick(ev) {
      var t = ev && ev.target;
      if (!t) return;
      // click su testo/icona dentro il button
      if (t.closest) t = t.closest("button") || t;
      var id = t.id || "";
      if (
        id !== (btnSession && btnSession.id) &&
        id !== (btnDict && btnDict.id) &&
        id !== (btnDictStop && btnDictStop.id) &&
        id !== (btnPunct && btnPunct.id)
      ) {
        return;
      }
      if (ev && ev.preventDefault) ev.preventDefault();
      if (ev && ev.stopPropagation) ev.stopPropagation();
      if (btnSession && id === btnSession.id) {
        ensureSessionStarted();
        setDictStatus(sessionLabel);
        setDictError("");
        try {
          startVoiceCommandListener();
        } catch (e) {
          setDictError(
            "Comandi vocali non avviati: " + (e && e.message ? e.message : e)
          );
        }
        if (!SR) {
          setDictError(
            "Web Speech assente in questo browser. I pulsanti Registra/Pausa restano usabili" +
              (USE_GCP ? " (cloud)." : " su Chrome/Edge.")
          );
        }
        return;
      }
      if (btnDict && id === btnDict.id) {
        startDictation();
        return;
      }
      if (btnDictStop && id === btnDictStop.id) {
        stopDictation();
        return;
      }
      if (btnPunct && id === btnPunct.id) {
        applyPunctuateButton();
      }
    }

    // Un solo binding (delega sul toolbar): evita doppio fire e cattura click su icone.
    var toolbar =
      el(opts.toolbar) ||
      (btnSession && btnSession.parentElement) ||
      (btnDict && btnDict.parentElement) ||
      null;

    if (toolbar && toolbar.addEventListener) {
      toolbar.addEventListener("click", onToolbarClick);
      toolbar.setAttribute("data-anetomy-dictation", "1");
    } else {
      function bindClick(node, fn) {
        if (!node || !node.addEventListener) return;
        node.addEventListener("click", function (ev) {
          if (ev && ev.preventDefault) ev.preventDefault();
          if (ev && ev.stopPropagation) ev.stopPropagation();
          fn(ev);
        });
      }
      bindClick(btnSession, function () {
        onToolbarClick({
          target: btnSession,
          preventDefault: function () {},
          stopPropagation: function () {},
        });
      });
      bindClick(btnDict, startDictation);
      bindClick(btnDictStop, stopDictation);
      bindClick(btnPunct, applyPunctuateButton);
      if (btnDict && btnDict.parentElement) {
        btnDict.parentElement.setAttribute("data-anetomy-dictation", "1");
      }
    }

    // Stato iniziale UI: pulsanti cliccabili (Pausa resta disabled finché non registra).
    // Dopo hard refresh: mai lasciare Registra permanentemente disabled.
    if (btnDict) {
      btnDict.disabled = false;
      if (typeof btnDict.removeAttribute === "function") {
        btnDict.removeAttribute("disabled");
      }
    }
    if (btnDictStop) btnDictStop.disabled = true;
    if (btnSession) {
      btnSession.disabled = false;
      if (typeof btnSession.removeAttribute === "function") {
        btnSession.removeAttribute("disabled");
      }
    }
    if (!USE_GCP && !USE_LEGACY) {
      setDictError(
        "Nessun motore dettatura attivo. Ricarica la pagina o apri Preferenze."
      );
    } else if (!USE_GCP && USE_LEGACY && !SR) {
      setDictStatus("Web Speech non supportato — usa Chrome/Edge o digita.");
      // Pulsanti restano cliccabili: retry / messaggio errore a click.
    }

    var api = {
      start: startDictation,
      stop: stopDictation,
      destroy: function () {
        stopDictation();
        stopVoiceCommandListener();
        if (toolbar) {
          try {
            toolbar.removeAttribute("data-anetomy-dictation");
            toolbar._anetomyDictationApi = null;
          } catch (e) {}
        }
      },
    };
    if (toolbar) toolbar._anetomyDictationApi = api;
    return api;
  }

  var root =
    global ||
    (typeof globalThis !== "undefined" ? globalThis : null) ||
    (typeof window !== "undefined" ? window : null);
  if (root) {
    root.AnetomyDictation = {
      create: create,
      applySpokenPunctuationCommands: applySpokenPunctuationCommands,
      lightItalianPunctuate: lightItalianPunctuate,
      matchVoiceCmd: matchVoiceCmd,
      appendPlain: appendPlain,
    };
  }
})(
  typeof globalThis !== "undefined"
    ? globalThis
    : typeof window !== "undefined"
      ? window
      : this
);
