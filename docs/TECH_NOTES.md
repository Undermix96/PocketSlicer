> **About this document (added 2026-11-29):** original technical notes, in Italian, kept unchanged below. Items marked **[da verificare]** are still unverified unless a later document (e.g. `docs/ENGINE.md`, Phase P1) records the measured result. Newer research: [`research/2026-11-29-session-research.md`](research/2026-11-29-session-research.md). Decisions: [`DECISIONS.md`](../DECISIONS.md).

# Note tecniche (ricerche e analisi del repo)

Fonti: clone di `https://github.com/prusa3d/PrusaSlicer`, ramo `master` (commit `a765244d`, 24/11/2026, versione `3.0.0-alpha15`) e tag `version_2.9.7`; ricerche web del 29/11/2026.
I punti marcati **[da verificare]** non sono stati testati.

## 1. Build di PrusaSlicer 2.9.7 (Linux)

Fonte: `doc/How to build - Linux et al.md` nel tag `version_2.9.7`.

- Prusa supporta ufficialmente **solo la build statica** con le dipendenze compilate dal proprio script `deps/`, come per le release binarie. Con le librerie della distro "sei da solo".
- **RAM: almeno 8 GB.** Con 4 GB il linking probabilmente fallisce, a meno di limitare i job paralleli con `-j`. Stima mia, non ufficiale: 1,5–2 GB per processo di compilazione, quindi `-j2`/`-j3` con 8 GB e `-j4`/`-j6` con 16 GB.
- Tempi stimati: da mezz'ora a un'ora e oltre per deps più slicer, a seconda della CPU. **[da verificare]**
- Procedura ufficiale (GUI, da adattare):
  ```bash
  cd deps && mkdir build && cd build
  cmake .. -DDEP_WX_GTK3=ON      # nel doc ufficiale per la GUI; per la console vedi sotto
  make                           # nel doc senza -j; aggiungere -jN in base alla RAM
  cd ../.. && mkdir build && cd build
  cmake .. -DSLIC3R_STATIC=1 -DSLIC3R_GTK=3 -DSLIC3R_PCH=OFF \
           -DCMAKE_PREFIX_PATH=$(pwd)/../deps/build/destdir/usr/local
  make -j4
  ```
- Flag CMake utili (dal doc):
  - `-DSLIC3R_GUI=no` compila la **variante console** di PrusaSlicer (niente wxWidgets, GTK, OpenGL). È quella che ci serve.
  - `-DSLIC3R_STATIC=ON` per la build statica.
  - `-DCMAKE_BUILD_TYPE=Release`.
- Nel `CMakeLists.txt` della 2.9.7: `option(SLIC3R_GUI "Compile PrusaSlicer with GUI components (OpenGL, wxWidgets)" 1)`.
- Script `deps/`: ha `option(${PROJECT_NAME}_SELECT_ALL ... ON)` e un'opzione `${PROJECT_NAME}_SELECT_<pkg>` per ogni pacchetto. Probabilmente si può **escludere wxWidgets** (e le altre dipendenze solo-GUI) compilando solo i pacchetti necessari, così la build è più veloce. **[da verificare: elenco minimo di deps per la console]**
- Avvertenza nel `deps/CMakeLists.txt`: su UNIX wxWidgets scrive il percorso di destdir dentro `wx-config`, quindi l'installazione non si può spostare. Con la build console probabilmente non ci riguarda.
- Prusa **non distribuisce più un AppImage per Linux**: lo dice la descrizione di un container di terze parti, non è verificato su fonte Prusa. Le alternative alla compilazione sono Flathub o il pacchetto `prusa-slicer` di Debian (che arriva in ritardo). Decisione presa: compilare dai sorgenti.
- Docker su Windows (Docker Desktop/WSL2): di default WSL2 usa solo una parte della RAM dell'host. Per la build può servire alzare `memory=` in `%UserProfile%\.wslconfig`. In alternativa si compila l'immagine altrove e la si trasferisce (`docker save`/`load` o un registry).
- Dockerfile consigliato **multi-stage**: lo stadio `builder` (toolchain, deps, slicer) e uno stadio finale minimale con il binario `prusa-slicer`, la cartella `resources/` e le librerie runtime residue.

## 2. CLI di PrusaSlicer (2.9.x)

**[da verificare sulla 2.9.7 con `prusa-slicer --help` e `--help-fff`]**. L'analisi dettagliata del codice è stata fatta su `master` (3.0); la 2.9 ha un CLI simile ma diverso.

Comando tipico per il prototipo 1:
```bash
prusa-slicer --export-gcode --load /profiles/mio_profilo.ini \
  --output /out/job123.gcode /in/pezzo1.stl /in/pezzo2.stl
```
Opzioni rilevanti:
- `--export-gcode` / `--gcode` / `-g`: slicing ed esportazione del G-code.
- `--load FILE`: carica la configurazione. Nella 2.9 accetta `.ini` e si può ripetere: i file successivi sovrascrivono i precedenti (utile nel prototipo 2 per stampante, filamento e processo separati). **[da verificare]**
- `--output` / `-o`: file di output.
- **Disposizione:** di default il CLI **dispone automaticamente** più modelli sul piano.
  - `--merge` / `-m`: dispone i modelli e li unisce in un unico modello/job.
  - `--dont-arrange`: mantiene le coordinate XY originali (servirà per il posizionamento manuale tramite 3MF).
  - `--center X,Y`, `--align-xy X,Y`, `--ensure-on-bed` (attivo di default).
  - `--duplicate N`, `--duplicate-grid X,Y`.
- Trasformazioni globali, applicate a tutto e non al singolo oggetto: `--scale`, `--scale-to-fit`, `--rotate`, `--rotate-x`, `--rotate-y`, `--cut Z`, `--split`.
- Altri: `--export-3mf`, `--export-stl`, `--info`, `--threads N`, `--datadir`, `--loglevel`, `--save FILE` (salva la configurazione effettiva).
- **Override dei parametri:** ogni chiave di configurazione è un'opzione CLI (`--layer-height 0.2`, `--fill-density 20%`, `--perimeters 3`, `--support-material`, `--brim-width 5`, `--temperature 215`, ...). `--help-fff` elenca tutte le opzioni FFF. Sul master 3.0 è confermato dal codice: in `ReadCLI.cpp` le opzioni vengono generate automaticamente da ogni voce della definizione della configurazione. Sulla 2.9 vale lo stesso principio (PrintConfigDef). Quindi **tutti i parametri dei profili si possono modificare dal CLI**.
- Il G-code generato da PrusaSlicer contiene nei commenti finali il tempo stimato (`; estimated printing time (normal mode) = ...`) e il filamento usato (`; filament used [mm] = ...`, `[g]`, ecc.), da leggere per mostrare le statistiche. **[da verificare: chiavi esatte sulla 2.9.7]**

### Cosa il CLI NON fa (strumenti interattivi della GUI, esclusi per scelta)
- Posizionamento, rotazione e scala per singolo oggetto (si farà via 3MF più `--dont-arrange`).
- Impostazioni per oggetto o per parte, modificatori, volumi negativi, blocker ed enforcer di supporto.
- Pittura: supporti, seam, fuzzy skin, multimateriale.
- Altezza layer variabile e impostazioni per intervalli di altezza.
- Cambio colore o pausa a un layer (nella GUI dallo slider dell'anteprima).
- Taglio avanzato con connettori (il CLI ha solo `--cut Z`).
- Testo/emboss, misura, "appoggia su faccia", semplificazione della mesh.
- Ordine manuale nella stampa sequenziale.
- **Scorciatoia:** queste cose sono salvate nel **3MF di progetto**. Un 3MF preparato nella GUI desktop e poi affettato da CLI dovrebbe mantenerle. **[da verificare]**

### Export dei profili dalla GUI desktop
- *File → Export → Export Config* (Ctrl+E) produce un `.ini` singolo con la configurazione attiva (stampante + filamento + processo). È il formato che useremo.
- *Export Config Bundle* produce un bundle con più profili, in un formato diverso, da **non** usare con `--load`.

## 3. Moonraker (Klipper)

- "Carica e stampa" di PrusaSlicer verso Klipper passa da Moonraker (che espone anche un'API compatibile con OctoPrint).
- Upload nativo:
  ```bash
  curl -F "file=@job123.gcode" -F "root=gcodes" -F "print=true" \
       http://MOONRAKER_HOST:7125/server/files/upload
  ```
  - `print=true` avvia la stampa subito dopo l'upload; senza, il file viene solo caricato e compare in Mainsail.
  - Parametro opzionale `path` per una sottocartella.
  - Se Moonraker richiede autenticazione: header `X-Api-Key: <key>`.
- Porta tipica di Moonraker: `7125`, ma dipende dall'installazione. Mainsail spesso fa da proxy su `/server/...` alla porta 80. **[da chiedere all'utente]**
- Endpoint utili in seguito: `GET /printer/objects/query?print_stats` (stato della stampa) e `GET /server/files/list`.

## 4. PrusaSlicer 3.0 (master, alpha): cosa cambierà

Rilevante per il futuro aggiornamento manuale.

- **Il CLI è stato riscritto** con CLI11 (`src/slic3r-app-launcher/src/Slic3r/App/Launcher/ReadCLI.cpp`, logica in `src/slic3r-app-cli/`).
- **`--load` accetta solo JSON:** "Load configuration from the specified single JSON file in the format produced by --save (identical to the configuration stored inside 3MF files)". Il vecchio formato `.ini` finisce in `src/slic3r-shared/src/Slic3r/Biz/Config/Legacy/`.
  - Al passaggio alla 3.0 bisognerà convertire i profili (probabilmente caricandoli e risalvandoli con `--save`) e adattare il backend. **[da verificare]**
- Nuove opzioni del CLI 3.0: `--printer-profile`, `--print-profile`, `--material-profile`, `--tool-print-profile`, `--query-printer-models`, `--preset-update*`, `--export-config-schema`, `--generate-preset-cache`.
- **Per ora la 3.0 non si può compilare senza GUI**: in `src/CMakeLists.txt` c'è `message(FATAL_ERROR "Non-GUI build is not supported yet.")`. Anche il CLI dipende da `slic3r-shared`.
- Architettura della 3.0:
  - la UI è stata quasi tutta spostata in ImGui dentro `src/slic3r-shared` (circa 313k righe, nessun include `wx/`);
  - wxWidgets è ridotto a un guscio sottile, `src/slic3r-platform-wx` (circa 1,3k righe: render canvas, main-thread dispatcher, DPI);
  - in mezzo c'è un livello astratto, `src/slic3r-platform` (`AbstractRenderCanvas`, `MouseEvent`, `KeyboardEvent`, ...);
  - il motore di slicing resta in `src/libslic3r`.
- **Target Emscripten (WASM) in preparazione:** nel `CMakeLists.txt` radice, con `EMSCRIPTEN` vengono forzati `SLIC3R_GUI=ON` e `SLIC3R_OPENGL_ES=ON` ed esclusi STEP, WebKit, test e i target wx; le risorse si caricano da `/resources`. Nel repo pubblico però non c'è un eseguibile web e `__EMSCRIPTEN__` compare solo 7 volte: è un'impalcatura, non un port funzionante.
- Conclusione: restare sulla 2.9.7 console finché la 3.0 non è stabile e non supporta di nuovo la build senza GUI.

## 5. Panorama delle alternative (riferimenti)

- `junkerderprovinz/prusaslicer`: PrusaSlicer su Selkies (WebRTC), amd64 e arm64, HTTPS sulla porta 3001. Usa il pacchetto `prusa-slicer` di Debian trixie. Scartato (desktop remoto).
- `mikeah/prusaslicer-novnc`, `Sodium-Hydrogen/slicers-novnc`, `julianneswinoga/prusaslicer-web`, `dansharpy/kasm-prusaslicer`: noVNC o Kasm. Scartati.
- Prusa EasyPrint: front-end web closed source, slicing nel cloud di Prusa, limite di 60 s di slicing per piatto, stampanti offline solo tra i modelli predefiniti. Scartato.
- SimplyPrint: cloud slicer con motore PrusaSlicer, importa `.ini`/`.json`/`.zip` (non i bundle di PrusaSlicer). Non self-hosted.
- Trident Studio (mugenoesis): OrcaSlicer headless in Docker con web UI mobile. Possibile ispirazione o ripiego.

## 6. Idee di implementazione (non decise)

- Backend: Python + FastAPI, `asyncio.create_subprocess_exec` per il CLI, coda dei job in memoria (un worker alla volta) e cartelle `/data/uploads`, `/data/output`, `/profiles` come volumi.
- Frontend del prototipo 1: HTML e JS vanilla in `frontend/`, serviti dal backend come file statici.
- Prototipo 3:
  - pezzi: three.js con `STLLoader`, più `3MFLoader` per i 3MF;
  - G-code: parser in un Web Worker e rendering per layer con `LineSegments`/buffer instanziati. Valutare la libreria npm `gcode-preview` prima di scriverlo da zero.
- Il container si affianca a Mainsail e Moonraker nella stessa rete Docker dell'utente, in un `docker-compose.yml`.
