> **About this document (added 2026-11-29):** original project handoff, in Italian, kept unchanged below. Decisions taken since then are in [`DECISIONS.md`](../DECISIONS.md) and win over this file where they differ. Work state (roadmap, next step) and the open questions listed at the end now live in the Heph project `pocketslicer`. Research done on 2026-11-29 is in [`research/2026-11-29-session-research.md`](research/2026-11-29-session-research.md).

# Handoff: web slicer self-hosted basato su PrusaSlicer

Documento di passaggio per la sessione di sviluppo. Le note tecniche dettagliate (analisi del repo PrusaSlicer, CLI, build, Moonraker) sono in `TECH_NOTES.md`.

## Obiettivo

Fare slicing dal telefono usando il motore di PrusaSlicer, self-hosted, **senza** soluzioni "desktop + connessione remota" (niente RDP, noVNC, Selkies o container che streamano la GUI desktop).

Situazione attuale dell'utente:
- PrusaSlicer installato su un server Windows 11 headless, usato via RDP (scomodo).
- Stampante **DIY con Klipper**. I file vengono inviati con "Carica e stampa" di PrusaSlicer (verso Moonraker).
- **Mainsail** è già hostato nel server Docker dell'utente.

## Alternative valutate e scartate

| Opzione | Perché scartata |
|---|---|
| Container con GUI desktop nel browser (junkerderprovinz/prusaslicer con Selkies, mikeah/prusaslicer-novnc, julianneswinoga/prusaslicer-web, ecc.) | L'utente non vuole streaming di desktop remoto. Sul telefono è comunque scomodo |
| Prusa EasyPrint | Cloud e non self-hosted. Supporta solo modelli di stampante predefiniti: dalla documentazione non risulta il caricamento di profili custom `.ini` né l'aggiunta di stampanti DIY |
| SimplyPrint cloud slicer | Importa profili `.ini` (solo "Export Config", non i bundle), ma è cloud e non self-hosted |
| Trident Studio (OrcaSlicer headless + web UI) | Non è PrusaSlicer. Possibile ripiego, non approfondito |
| Fork di PrusaSlicer con webui nativa al posto della GUI | Vorrebbe dire riscrivere centinaia di migliaia di righe di UI: non fattibile |
| Port WASM di PrusaSlicer 3.0 (target Emscripten in master) | Ci vorrebbero mesi. Alla fine resterebbe la UI desktop (ImGui) dentro il browser, cioè non mobile-friendly |

## Soluzione scelta (strada "A")

**Container Docker con PrusaSlicer in versione console (CLI) e una webapp mobile che lo pilota.**
La webapp carica i modelli, sceglie i profili, avvia lo slicing via CLI e invia il G-code a Klipper tramite l'API di Moonraker.

## Decisioni prese

1. **PrusaSlicer compilato dai sorgenti**, dal tag **`version_2.9.7`** (verificato: il tag esiste).
2. **Versione fissata.** Gli aggiornamenti li decide l'utente a mano, per non dover ricompilare spesso. Attenzione: la 3.0 cambierà formato dei profili e CLI (vedi TECH_NOTES, §4).
3. Build **console** (`-DSLIC3R_GUI=no`), statica con le dipendenze del loro script `deps`, in un **Dockerfile multi-stage** (l'immagine finale contiene solo binario e risorse).
4. **Gli strumenti interattivi della GUI non servono** (pittura di supporti e seam, modificatori, taglio avanzato, altezza layer variabile, ecc.) e restano fuori.
5. **Posizionamento manuale degli oggetti: rimandato.** Nei primi prototipi si usa la disposizione automatica del CLI.
6. **Frontend sostituibile:** backend e frontend comunicano solo tramite un'API REST. Il frontend è una cartella di file statici.
7. Invio a Klipper via **Moonraker** (stessa API usata da "Carica e stampa" di PrusaSlicer). Il caricamento manuale del G-code resta un ripiego accettabile.

## Piano a prototipi

### Prototipo 1: "funziona?" (estremamente basico)
- Dockerfile multi-stage: build di PrusaSlicer 2.9.7 console, più un backend Python (FastAPI, suggerito).
- I profili `.ini` vengono importati già pronti: esportati da PrusaSlicer desktop con *File → Export → Export Config* (file singolo con stampante + filamento + processo) e messi in una cartella montata come volume.
- Pagina HTML/JS spartana, senza build step: scelta del profilo, upload STL/3MF, pulsanti **Carica** e **Carica e stampa**.
- **Nessuna** modifica dei parametri, **nessuna** anteprima.
- Disposizione automatica di più file sul piano (comportamento predefinito del CLI).
- Slicing come job in background: il frontend controlla lo stato periodicamente.
- Facoltativo, suggerito perché costa pochissimo: tempo stimato e filamento letti dai commenti del G-code.

Bozza dell'API (da raffinare):
- `GET  /api/profiles`: elenco dei profili disponibili
- `POST /api/jobs`: upload dei file e profilo scelto, avvia lo slicing, restituisce l'id del job
- `GET  /api/jobs/{id}`: stato (queued / slicing / done / error), log, info G-code
- `POST /api/jobs/{id}/send` con body `{ "print": true|false }`: invio a Moonraker
- `GET  /api/jobs/{id}/gcode`: download del G-code

Configurazione tramite variabili d'ambiente: URL di Moonraker (ed eventuale API key), cartelle di profili, upload e output, numero di thread di slicing.

### Prototipo 2: parametri più comuni
- Scelta separata di profilo stampante, filamento e processo (il CLI 2.9 accetta più `--load`: l'ultimo sovrascrive i precedenti). Da verificare.
- Override su una lista ristretta di parametri: altezza layer, infill (% e pattern), perimetri, supporti, brim, temperature. La lista sta in un file di configurazione (whitelist), così è facile allungarla.

### Prototipo 3: anteprime ottimizzate per il browser
- Prima dello slicing: viewer three.js dei pezzi sul piano.
- Dopo lo slicing: viewer G-code leggero. Linee semplici per gli strati inferiori e dettaglio maggiore solo vicino allo strato selezionato, con uno slider per scegliere lo strato. Requisito dell'utente: l'anteprima della GUI desktop è troppo pesante per la GPU.
- Nota: Mainsail ha già un visualizzatore G-code integrato, che si può usare come ripiego nel frattempo.

### Prototipo 4: UI curata
- Interfaccia vera, mobile-first, tema scuro, PWA (icona sulla home del telefono).

### Dopo
Posizionamento manuale (three.js, poi 3MF con trasformazioni, poi CLI con `--dont-arrange`), storico dei job, gestione dei profili dall'interfaccia, autenticazione, eventuali funzioni semplici per oggetto (infill per oggetto, cambio colore a un layer) scritte nel 3MF.

## Domande aperte (da chiedere all'utente all'inizio della nuova sessione)

1. Docker gira su **Linux** o su **Windows con Docker Desktop (WSL2)**? Quanta **RAM** e quanti **core** ha il server? Questo decide il `-j` della build e, con WSL2, il limite di memoria in `.wslconfig`.
2. **Indirizzo e porta di Moonraker** (quelli configurati oggi in PrusaSlicer per "Carica e stampa"). Serve un'API key?
3. Dove va il codice: **repo GitHub** (nuovo o esistente) o archivio locale?
4. Sicurezza: per ora solo LAN o dietro VPN (es. Tailscale/WireGuard). Nessuna autenticazione nei primi prototipi: va confermato con l'utente.
