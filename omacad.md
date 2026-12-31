# Omacad: guide för AI-agenter

Läs den här filen först. Dagboken över de senaste ändringarna ligger längst ned; allt äldre finns i `SOLUTIONS_LOG.md` (sök i den med grep, läs inte hela). Lägg nya avsnitt överst i dagboken, och flytta äldre avsnitt till arkivet när den växer.

## Arbetsrepo: omacad-hybrid (regel, Björn 2026-11-01)

All utveckling sker i **`/home/kindstrom/Work/omacad-hybrid`**, inte i `~/Work/omacad`. Rättningar,
requests, problemrapporter (`.state/data/feedback/`), tester och commits görs här. Original-Omacad
(`~/Work/omacad`) rörs inte om Björn inte uttryckligen ber om det. Request-kanbanen
(`~/.config/omacad-requests/config.json`, `repo_checkout`) pekar hit.

## Hybrid-gaffeln
Hybrid väljer Rust-BVH (`--backend rust`, PyO3 i `native/`, bygg om med `./tools/build_native.sh`; NumPy finns kvar som reserv). `tools/install_launcher.py` gör en egen `omacad-hybrid.desktop`. All state ligger i `.state/` (`omacad/hybrid_paths.py`). Experimentguide: `docs/HYBRID.md`.

## Panelregel: kompakt men aldrig avklippt (Björn 2026-11-08)

Verktygspaneler ska gruppera värden så de tar lite plats, men aldrig klippa text. Gäller automatiskt: `side_panel.dock_tool`
kör `dialogs.base.auto_pair_rows(dlg)` före sliders: grannrader i varje `QFormLayout` paras två och två om fälten är
korta (spinbox/combo/radtext ≤ `PAIR_FIELD_WIDTH`) och etiketten ryms över en halv kolumn (≤ `PAIR_LABEL_WIDTH`).
Bara lika slag paras (siffra+siffra får slider, annars sneda rader); kryssrutor och breda fält får egen rad.
Ryms inte bredaste etikett + fältets minsta bredd (`PANEL_CONTENT_WIDTH`, minus `GROUP_BOX_INSET` per ram) blir
formuläret `WrapAllRows` (etiketter ovanför); Qt:s `WrapLongRows` räcker inte, det klämde ändå. `pair_form_rows`
hoppar över par med för bred etikett, men en dialog parad i `__init__` saknar panelens typsnitt (mätningen ger för
lite), så `_unpair_cut_labels` delar sådana par vid dockning. Ny dialog: rader i `QFormLayout`, inte egna
`QHBoxLayout`-rader (regeln når dem inte, jfr `thread_dlg` som gjordes om); `auto_pair = False` stänger av.
Kontroll: `tests/test_panel_rule.py` (ingen synlig etikett/combo/kryssruta smalare än sin `minimumSizeHint`).

## Vad Omacad är
Ett native parametriskt 3D-CAD för Omarchy Linux (Python 3.14, PySide6/Qt6 + OpenGL, `manifold3d` för solider, `shapely` för 2D, SolveSpace för skissvillkor). Mål: bete sig som Fusion 360 där det går, och dessutom vara **smartast och snabbast**, inte störst (se `PLAN.md`). Användaren pratar svenska; kod, commit-meddelanden och `CHANGELOG.md` är på engelska, `README.md` på svenska.

**Principer (bryt dem inte):**
1. Inget får gå sönder och användaren ska alltid kunna backa. Allt som ändrar dokumentet är ett ångra-steg. Arbete får aldrig försvinna.
2. Lean, clean, unbreakable: små moduler, inga dubbletter, inga tysta `except: pass` som döljer fel, varje fel har ett test.
3. Efterlikna Fusion 360 (kolla dess hjälpsidor innan du bygger en funktion) och lägg gärna till en smart genväg som Fusion saknar.
4. Pusha, bygg eller publicera aldrig utan att användaren ber om det.

## Köra, testa, släppa
```bash
./run.sh                                   # kör appen (.venv/bin/python app.py)
.venv/bin/python -m pytest tests/test_<feature>.py -q --tb=short  # under arbetet: testet du skriver
.venv/bin/python tools/pick_tests.py       # före commit: 3-4 utvalda testfiler för ändringen (sekunder, inte minuter)
```
- **Helsviten parallellt:** `pytest tests -q -n auto --dist loadfile` (~2,5 min med pytest-xdist, seriellt ~25 min). **Kör den inte i onödan.** `tools/pick_tests.py` tar ändrade testfiler + de tester som nämner ändrade funktioner/moduler (`--list` visar bara valet, `<commit>` testar en commit). Helsviten körs av CI vid push; kör den lokalt bara om användaren ber om det.
- Kör GUI-tester en i taget; överlappande testfönster kan ge falska renderingsfel (hämta testets egen dialog med `w.window() is win`, inte första i `app.allWidgets()`). Upprepa inte gröna kontroller utan ny ändring eller kvarstående osäkerhet.
- Version: `omacad/__init__.py`. **Supersmå steg:** varje ändring, rättning som funktion, höjer bara sista siffran; sedan 0.9.9.80 med en femte del (0.9.9.80 → 0.9.9.80.1 → 0.9.9.80.2 …, Björns beslut 2026-10-23). Hoppa aldrig till 0.9.10, 0.10 eller **1.0**; det beslutar bara användaren ("ok"). Skriv i `CHANGELOG.md` och uppdatera `README.md`/`ROADMAP.md`/`PLAN.md`.
- Push till `main` kör CI: testjobb (`tests/`), sedan Windows-EXE och en release `v<version>` (+ `latest`). Push med `git -c credential.helper= -c credential.helper='!gh auth git-credential' push`.
- Sajtsidan `/omacad/` ligger i `~/Work/kindstrom-site` (databas + `Publicera`), uppdateras per minor-version.
- Commit-meddelanden slutar med de attribueringsrader som sessionen anger.

## Problemrapporter från appen
Användaren trycker **F10 / "Report problem"** (F9 hör till Omarchy) i appen. `omacad/feedback.py` skriver en mapp i `.state/data/feedback/<tid>/` med skärmbilder, `document.omacad` + `document.json`, `report.json`, `log.txt` och `PROMPT.md`, och startar den valda AI-agenten (`omacad/ai_agents.py`; Omarchys standardagent som förval, ingen agent i exe:n). Gör så: titta på bilderna, reproducera från dokumentet, hitta rotorsaken, rätta, lägg ett regressionstest i `tests/`, kör testerna, skriv i lösningsloggen, commita.

## Omstart på ny version
`omacad/session.py` + `MainWindow.start_restart_watch/restart_app/restore_session` (startas i `app.py`, inte i byggda versioner): appen jämför var 3:e sekund git-hashen för `omacad/` och `app.py` i HEAD; ändrad appkod => sparar dokument, öppen skiss och kamera i `.state/data/session.json`, startar `app.py --resume` och stänger sig. Dagboks- och testcommits startar inte om. Väntar medan ett verktyg eller en dialog är öppen. **Commita först när testerna är gröna**. Inställningen `auto_restart` stänger av det.

## Kodkarta
| Modul | Ansvar |
|---|---|
| `omacad/model/document.py` | `Document`: bodies, sketches, timeline, parametrar, plan, snitt, canvases, **ångra/gör om** (`snapshot`/`restore`, `@undoable`), alla `add_*`/`edit_*` |
| `omacad/model/box_row.py`, `star_brackets.py`, `script_group.py` | `Document`-mixins för objektgrupperna Box in a Row, Star Brackets och skript (skapa, läsa och ändra värden) |
| `omacad/model/undo.py` | `@undoable` (ett ångrasteg per `Document`-metod) |
| `omacad/model/timeline.py` | `Feature`-klasser (Box, Extrude, Revolve, Fillet, Pattern, Shell, Hole, Move, Split, DeleteBody, ImportMesh ...) och `Timeline.recompute` som bygger om allt från början |
| `omacad/model/kernel.py` | `CadKernel`: bool-operationer, fillet/chamfer-verktyg (`edge_round_tool`, `circle_round_tool`, `loop_round_tool`), render-mesh |
| `omacad/model/curved_wall_round.py` | Fillet/chamfer på en utåtgående kant intill en krökt vägg |
| `omacad/model/faces.py` | Kompatibilitetsfasad för yt-/kantanalys, referensmatchning och träfftester |
| `omacad/model/faces_topology.py`, `faces_surfaces.py`, `faces_edges.py`, `faces_refs.py`, `faces_hit_tests.py`, `faces_types.py` | Topologiklassning, ytanalys, kant-/slingdetektion, kantreferenser, träfftester och geometriobjekt |
| `omacad/model/sketch.py` | `Sketch`, profiler, constraint-/dimensionsdata och kompatibla exports för skiss-API:t |
| `omacad/model/sketch_entities.py` | Skissplan, geometri-entiteter (linje, cirkel, båge, slot, text) och entitetsoperationer |
| `omacad/model/sketch_offset.py`, `sketch_trim.py`, `sketch_snap.py`, `sketch_solver.py` | Offset av linje/båge-kedjor, Trim, snäpp, SolveSpace-villkor |
| `omacad/model/expr.py` | Formler/parametrar i alla fält |
| `omacad/io/exporter.py` | `.omacad` (JSON), `document_to_dict`/`apply_dict`, STL/OBJ/STEP/3MF |
| `omacad/ui/viewport/viewport.py` | `Viewport3D`: OpenGL-vy och stabil publik widget; rendering, pickning och skissverktyg |
| `omacad/ui/viewport/events_mixin.py` | Tangentbordsflöde, zoomhjul och dubbelklick i viewporten; blandas in i `Viewport3D` |
| `omacad/ui/viewport/measure_mixin.py` | Mätverktygets val, avståndsberäkning, kommando och overlay |
| `omacad/ui/viewport/sketch_operation_mixin.py`, `dimension_overlay_mixin.py` | Trim/mirror/fillet-interaktion samt dimensionsritning och inmatning |
| `omacad/ui/viewport/context_menu_mixin.py` | Högerklicksmenyer för skisser, profiler, kanter, ytor och plan |
| `omacad/ui/viewport/sketch_tools_mixin.py` | Skissentiteters pickning/redigering, dynamiska mått och Smart Circle |
| `omacad/ui/viewport/pointer_mixin.py` | Mustryck och pekarrörelse för skiss-, plocknings- och kameraflöden |
| `omacad/ui/viewport/profile_mixin.py`, `sketch_move_mixin.py`, `sketch_dimensions_mixin.py` | Profilförhandsvisning, skissflytt och constraints/måttsättning |
| `omacad/ui/main_window.py`, `ribbon.py`, `browser.py`, `timeline_bar.py`, `side_panel.py`, `dialogs.py` | Fönster, band, träd, tidslinje, verktygspaneler |
| `omacad/ui/controllers/tool_prompts.py` | Kompatibilitetsfasad som samlar grupperade prompt mixins för MainWindow |
| `omacad/ui/controllers/*_prompts.py` | Separata promptflöden för skiss/plan, solider, primitiver, kroppar, mönster/round och canvas |
| `omacad/ui/controllers/file_session.py`, `menu_setup.py` | Fil-/sessionsflöden och uppbyggnad av huvudmenyn |
| `omacad/ui/theme.py`, `theme_icons.py`, `theme_styles.py` | Tema-state och Qt-styling, ikonrendering respektive återanvändbara QSS-strängar |
| `omacad/scripting/groups.py`, `omacad/ui/script_groups.py` | Skriptpanelens inställningsknappar: layout (skriptets `GROUPS` + användarens) och redigeraren |
| `omacad/model/print_check.py`, `omacad/slicers.py`, `omacad/ui/print_tools.py`, `omacad/io/dxf.py` | Utskriftskontroll, öppna i slicer, DXF av skiss |
| `omacad/ui/media_export.py`, `omacad/ui/timeline_video.py` | Bild, roterande video och video av tidslinjen |
| `omacad/feedback.py`, `applog.py` | Problemrapporter och loggen som följer med dem |
| `tests/` | pytest: exakta volymer, ångra, offset, rapporter |

## Mönster att följa
- **En ny solid-funktion** = en `Feature`-klass i `timeline.py` med `execute(doc)` och `to_dict()`, en rad i `FEATURE_CLASSES` (`features/registry.py`; `Feature.from_dict` läser konstruktorns argument + `PARAMS`, äldre filers avvikande standardvärden i `LOAD_DEFAULTS`), en `Document.add_*` med `@undoable("Namn")`, en post i `Document.EDITABLE` om den ska gå att redigera, en ikon i `timeline_bar.py`, en dialog (`dialogs.py`) och en `prompt_*` i `main_window.py` som visar live-förhandsvisning via `viewport.set_preview`.
- **Ett nytt skissverktyg**: `set_sketch_tool(NAMN)` i viewporten, ett press-block i `mousePressEvent` (före fillet-blocket), hovring i `mouseMoveEvent`, tangent i `keyPressEvent`, ribbonknapp i `ribbon.py` och synk i `main_window.sync_sketch_tool_from_viewport`.
- **Ångra**: allt som ändrar dokumentet går genom en `Document`-metod med `@undoable`. Redigeringar inne i en skiss använder `before = sketch.to_dict(); ...; doc.record_sketch_change(sketch, before)`.
- **Historiken är sanningen**: kroppar byggs om av `Timeline.recompute`; efter varje ändring byts `Body`-objekten ut, hämta dem på nytt. Kanter lagras som koordinatreferenser och hittas igen med `edge_from_ref`/`fuzzy_edge_from_ref`.
- Ytor och profiler: en yta är "kurvig" först när den har minst två grunda grannar (en mild knyck mellan två väggar är fortfarande plan).
- Nya funktioner ska ha ett test med **exakt** förväntat värde (volym mot formel eller shapely), inte bara "ser rätt ut".

## Hjälp i appen (Help > Help & Commands, F1)
Bildguiderna är borttagna (Björns beslut). Hjälpen är `ui/help_dialog.py` (`HelpWindow`, `MainWindow.show_help`): alla funktioner grupperade som bandet, hjälptext, genväg och var den finns, sök på nyckelord (början av ord: "hole" hittar hål, inte "whole"), Enter/Run kör vald funktion. Innehållet byggs i `ui/help_topics.py`: kommandona kommer från `ui/commands.py` (ett nytt kommando hamnar i hjälpen automatiskt; `test_help_window.py` kräver hjälp för varje bandkommando), `MORE` ger längre text och sökord per kommando, `EXTRA` det som inte är bandkommandon (fil, vy, tidslinje, constraints, arbetssätt). Lägg till i `MORE`/`EXTRA` när en funktion behöver förklaras. Menyerna Create/Modify/Inspect visar kommandots tips när man håller musen över en post.

## Testa GUI-saker
Kör aldrig tester på den riktiga skärmen (Björns regel, `~/.claude/CLAUDE.md`): `QT_QPA_PLATFORM=offscreen` för tester utan GL, annars `xvfb-run -a env -u WAYLAND_DISPLAY QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 .venv/bin/python -m pytest …`; skärmbilder via `viewport.grabFramebuffer()` med `QT_XCB_GL_INTEGRATION=xcb_egl PYOPENGL_PLATFORM=egl` (eller `glx`). Sätt `QSurfaceFormat` (3.3 Core, depth 24) före `QApplication`, rikta vyn med `align_to_plane` före musklick och anropa `mouseMoveEvent` direkt i stället för `QTest.mouseMove`. Ändra aldrig det riktiga temat i tester (peka `theme.COLORS_FILE` på en tema-fil). Modal dialog som blockerar: ersätt `prompt_dimension_value` med en lambda. Isolerad profil: `OMACAD_HYBRID_STATE_DIR`. Användarskript provas med `app.py --check-script <fil>` (skriver `<fil>.check.txt`).

# Dagbok (senaste först)

## Skjutlock: låset från prov 6 — 2026-12-31 (0.9.9.80.370, Björn)
- Björn skrev ut de sex proven (`las_prov.py`) och valde **nummer 6**. Måtten är införda i `solids.py` och `sliding_lid_box.py`: `TONGUE` 19, `BROAD` 5,2, `BITE` 0,8, `STEEP` 62°, `STOUT` 1,8 mm tjockare vägg de första 15 mm. Formen vid låset är jämförd med provbiten: ingen skillnad.
- `solids.bite(wide)`: korta lock får grundare grepp, ned till 0,6 mm, annars töjs de korta tungorna för mycket. Lådor under ca 25 mm (i lockets riktning) har därför kvar ungefär det gamla låset. `STOUT` begränsas till vägg + 0,2 mm, så att innehållet går fritt vid tunna väggar.
- Beräknat ca 3,3 gånger greppet i .369, töjning 3,0 %. **Både låda och lock måste skrivas ut på nytt.** Nytt lock passar i gammal låda (med den lådans grepp); gammalt lock i ny låda tar i 0,05 mm.
- Provbitarna är utskrivna, en hel låda i full storlek är det inte. Box in a Row har ett eget lås (`lid_lock.py`) och är oförändrad.

## Låsprov för skjutlock: sex provbitar att skriva ut — 2026-12-31 (rapport 20261231-003842)
- Nytt användarskript `~/.config/omacad/scripts/las_prov.py`, ingen appkod. Björn vill ha hårdare lås och mer gods i lådan, och välja efter att ha känt på proven. **Appens lås ändras först när han har sagt vilket nummer som är bäst.**
- Sex små lådor (30 × 26 × 9 mm) med lock, ca 22 g ihop. Prov 1 är dagens lås (jämfört med `_slide_shell`/`_slide_lid`: samma form). `TESTS` i skriptet har måtten: grepp, branthet, tungans bredd och längd, mer gods.
- **Brantare knöl** (62° i stället för 55°) ger ca 1,7 gånger greppet utan mer töjning. Tungor på 5,2 × 18 mm ger ca 1,8 gånger. Ihop ca 3 gånger, töjning 2,6 %.
- **Mer gods**: väggen är 1,8 mm tjockare på insidan de första 15 mm, strax under locket, med 45° undertill. Det ryms i luften som redan finns mellan vägg och innehåll (1,85 mm vid vägg 1,6 i `sliding_lid_box.py`; inte kontrollerat i Game Insert).
- När ett prov valts: ändra i `solids.py` (`TONGUE`, `BROAD`, `bump`, urtaget i `_slide_lid`) och i `sliding_lid_box.py`. En brantare knöl sitter i lådan, så då måste även lådorna skrivas om.
- Krafterna är balkformler. Låga provlådor är styvare än höga lådor. Inte provutskrivet.

## Skript som guide, och omvandling av äldre skript — 2026-12-30 (0.9.9.80.369, Björn)
- **Formatet**: `GUIDE` i skriptet är en lista med steg (`loader.parse_guide`, beskrivet i `scripting/GUIDE.md`). `scripting/guide.py` avgör vilka steg som gäller (`steps_of`, `applies`). Skript utan `GUIDE` men med `GROUPS` kan öppnas som guide från panelen (*Step by step…*).
- **Fönstret**: `ui/script_guide.py`. Första och sista steget gör Omacad själv. Utkast och sparade inställningar ligger i `.state/data/script_setups/`. `run_user_script(mode="")` öppnar guiden om den finns, `"Easy"`/`"Advanced"` ger panelen.
- **Ändra på plats**: `Document.edit_script_group` gör om en hel skriptgrupp med alla värden som ett ångrasteg.
- **`ui/turn_view.py`**: 3D-vyn som bara går att vrida, utbruten ur `BoxView`. `ScriptView` ritar måtten ovanpå den (syns i `grabFramebuffer()`, inte i `grab()`).
- **Omvandling**: `guide.add_guide` lägger in enkla steg direkt efter `PARAMS` och sparar originalet som `<fil>.py.bak-guide-<tid>`. AI:n får sedan `prompt.build_convert_prompt`, som kräver samma volymer före och efter. Provat på kopior av Björns 42 skript: alla gick att läsa efteråt. AI-delen är bara testad med en låtsasagent.
- AI-instruktionen ligger i `prompt.STYLE` (nytt skript och omvandling) och i `feedback.PROMPT` (F10).
- Test: `tests/test_script_guide.py`.

## Skjutlock: ännu hårdare grepp — 2026-12-30 (0.9.9.80.368, Björn)
- `TONGUE` 16 och `BROAD` 3,7 mm (var 15 och 3,0), i `solids.py` och `sliding_lid_box.py`. Balkformeln: ca 1,5 gånger kraften i .367, 2,6 gånger den före; töjning ca 2,4 %. Bara locket.
- Töjningen är nu nära den som var före .367. Ska locket hålla ännu hårdare måste knölen i lådan ändras. Inte provutskrivet.

## Skjutlock: bredare tungor med rund slits, bara i locket — 2026-12-30 (0.9.9.80.367, Björns skärmbild)
- `solids.tongue(wide, deep)`: 15 × 3,0 mm (var 13 × 1,95). Korta lock och smala lådor får smalare tungor, ned till det gamla måttet. Slitsen slutar i en cirkel med radie 1.
- Balkformel med verkligt tvärsnitt: ca 1,8 gånger kraften, töjning ca 2,3 % (var 2,4). Knölen i lådan är orörd, så nya lock passar gamla lådor. Samma värden i `sliding_lid_box.py`, ändra i båda.
- **Känt**: lock kortare än ca 25 mm har för korta tungor och kan spricka. Det var så förut också. Inte provutskrivet.

## Tokenfoto: utskriven vinkelhake med punkter, och fotoguide — 2026-12-30 (0.9.9.80.366, Björn)
- `photo_square.py`: vinkeln (`solids`, `save`), sökningen (`find`) och den rättade bilden (`flatten`). Elva prickar, fem per arm plus hörnet. Alla måste synas, annars behandlas fotot som förut.
- **Sökningen**: runda fläckar på 14 ljusnivåer, sedan en kedja med jämna steg åt två håll från samma hörn. Bara numpy. 0,26 s på 1600 × 1200.
- Bilden beskärs till platsen innanför armarna. Två mätlinjer på 60 mm håller skalan, så *Width* och *Height* är låsta tills de tas bort.
- `Canvas.upright` = `"square"`: bilden vrids men rätas aldrig, så en konisk token förblir konisk även när den spåras om.
- **Tjockleken**: prickarna ligger 2,4 mm upp. En token vars ovansida ligger högre ser större ut, ca 0,3 % per mm på 30 cm håll.
- Mätt på simulerade foton (0–35° snett, brus, ojämnt ljus): högst 0,15 mm fel på tokenens plats. Inte provat med riktiga foton eller utskriven vinkel. Linsens krökning rättas inte.
- Test: `tests/test_game_insert_photo_square.py`.

## Game Insert: en låda i taget, utfyllnad och fler kortlådor — 2026-12-30 (0.9.9.80.363–365, Björn)
- **Guiden**: `start_page.py` (*Go on with*, ny insats) och `trays_page.py` (lista + redigerare för en låda). `AllKindsPage` samlar kort, tokens och figurer. Byter man insats sparas den gamla (`planner._keep`). Hela spel sparas med `recipes.Games`.
- **Utfyllnad**: `fill.py`. `plan["fill"]` är valen per låda (namn, lock, fack), `None` = av. Lådorna görs om av `pack.arrange` och känns igen på `tray["fill"]`. Golvet fylls först; ovanpå bara där minst 97 % har stöd, och de som ändå skulle glida tas bort.
- **Kort**: `cardfile.py`. `cell["way"]` = `lean`, `box` eller `two` (saknas = platt eller på kant). `lean` och `box` är samma geometri, `box` med 0° lutning. Lutningen räknas ur höjden, så att en högre låda alltid blir kortare. Avdelarna är egna delar med `pose`, på samma plattor som etiketterna.
- Lutande kort på 63 × 88 i fickor behöver ca 57 mm låda utan lock när de står på långsidan.
- **Fälla**: ett nytt fält i `build_cards` måste också fyllas i `fill_cards`, annars skriver nästa ändring över värdet med noll.
- Inte provutskrivet: spåren (0,5 mm spel), avdelarna och den sluttande botten. Test: `test_game_insert_go_on.py`, `_fill.py`, `_cardfile.py`.

## Genomgång av alla lock: hållfasthet och grepp — 2026-12-30 (0.9.9.80.362, Björn)
- `tests/test_lid_locks.py` provar varje sorts lock: fritt på plats, tar emot när det dras, går att få på. Lägg nya lock där.
- **Box in a Row** hade ingen spärr (den gamla pipen i tröskeln togs bort i #162). Ny: `features/lid_lock.py`, en bula i varje skena och slitsar som gör lockets bakhörn till tungor. `bite` räknas så att tungan töjs högst 2 %; lådor under ca 30 mm får ingen spärr. `lid_lock` är på i panelen och skriptet, men av i `BoxFeature` och `add_box_row`, så sparade filer är oförändrade. Skriptet har en egen kopia, ändra i båda. Lådan får nu även lockets `clearance` och `lid_top`.
- **Burkskriptet**: lockets spår tonade ut före mynningen (samma fel som i `burk_med_remsa.py`), upp till 44 mm³ överlapp på vägen ned. `way_out=2` varv i full höjd; `fade_turns` 0,3 (0,75). Den inbyggda burken var rätt.
- **Make a lid**: förval hullingar 0,4 mm. `SKIN` 0,3 mm vägg måste finnas kvar bakom spåret, men det kontrolleras bara i panelen (`checked`), så gamla filer byggs.
- **Skjutlock**: `tongue` var 0,4 × bredden, alltså 10 mm på en 26 mm låda (nästan 5 % töjning). Nu minst bredden − 10. Skriptets vägg är 1,6. `rest` räknade fel vid tjock vägg och stor fas (0,75 mm för lågt).
- **Presslock**: `RIB` 0,15 och 2 mm breda ribbor (var 0,05 och 6 mm).
- Utan ändring: *Lip joint*, *Burk med textremsa* och den vikbara lådan. Töjning och kraft är balkformler. Inte provutskrivet.

## Tokenformen: spara formen med ett namn — 2026-12-30 (0.9.9.80.361, Björn)
- *Save shape* och *Saved shapes* i formfönstret. `recipes.Kept` är gemensam för sparade lådor (`Recipes`) och former (`Shapes`): en JSON-fil var, här i `.state/data/game_insert_shapes/`. Samma namn skriver över, och då står det *Replace*.
- Sparat: kontur, punkter, bredd och luft. Inte fotot, måttlinjerna, höjden eller antalet. En token får en kopia, så en borttagen eller ändrad form rör inte tokens som redan har den.
- Ångra efter *Open* ger även tillbaka bredd, luft och vridning (`OutlineDialog._before`); canvasens egen historik har bara konturen.
- Enter i namnfältet sparar formen och stänger inte fönstret. Test: `tests/test_token_shapes.py`.

## Show 1:1: kortet och token går att flytta — 2026-12-30 (0.9.9.80.360, Björn)
- **Orsak**: skärmens ram dolde bildens yttersta kant, så kortet i hörnet blev klippt.
- Att dra flyttar nu (`SizeView.inward`, avståndet in från hörnet); bredden dras i det orange handtaget. Platsen sparas i mm per skärm (`screen_places`), så token hamnar där kortet låg. Dubbelklick lägger tillbaka den i hörnet. Test: `test_the_card_is_moved_out_from_under_the_frame`.

## Show 1:1: token i verklig storlek på skärmen — 2026-12-30 (0.9.9.80.359, Björn)
- *Show 1:1…* bredvid *Test print…*, på tokensidan och i formfönstret (`ui/insert_planner/true_size.py`). Helskärm med token i skärmens nedre hörn, så att den vilar mot ramen på två sidor och hela felet syns på de andra två.
- **Skalan**: skärmen anger sin storlek i hela cm (här 340 × 190 mm). Därför mäts den en gång med ett bankkort (85,60 mm). `screen_diagonals` sparar diagonalen i mm per skärm; den tål vridning och ändrad skalning i Hyprland, vilket pixlar per mm inte gör.
- Den gröna ytan ritas utan kantlinje, annars blir den för stor. Linjen runt om är hålet, från samma `tokens.hold` som lådan.
- Kommer bredden från mått på fotot (`Canvas.measures`) visas storleken bara (`fixed`).
- Helskärm är bara provad offscreen och i Xvfb, inte i Hyprland. Fyller fönstret inte skärmen säger texten det. Test: `tests/test_true_size.py`.

## Game Insert: olika sorters tokens i samma hög — 2026-12-30 (0.9.9.80.358, rapport 20261230-135210)
- **Önskemål**: kunna lägga en sort ovanpå en annan och välja vilken som ligger underst. *On top of* och *Put at the bottom* på tokensidan.
- **Data**: den understa sorten är cellen i `tray["cells"]`, de övriga ligger i dess `cell["over"]`, nedifrån och upp. Packning, delningsträd och nest ser därför ett enda fack. Allt som gäller facket (`tokens.COMPARTMENT`: id, piles, reach, mark …) följer med när en annan sort hamnar underst. Ändra ordningen bara genom `put_on`, `put_lowest`, `put_down` och `take_off`.
- **Fälla**: `tray["cells"]` är inte längre alla sorter. `P.contents(tray)` ger alla, `P.layers(cell)` en högs sorter och `P.bare(cell)` en sort utan dem ovanpå. `content_size` och `play_of` gäller hela högen.
- **Hålet**: `tokens.holes` ger ett hål per sort, och varje hål rymmer även dem under, för de ska upp samma väg. `solids._steps` bygger en vägg runt det smalare hålet som de större vilar på. Små ovanpå stora kan alltså glida; `P.slack` säger det från 3 mm.
- Fingerurtaget följer den smalaste sorten. Högar med flera sorter står aldrig på högkant och lyfts inte upp på hyllor.
- Rapportens låda: 122 × 123 × 27 → 64 × 122 × 31 mm, ca 94 → 70 g. Inte provutskrivet. Test: `tests/test_game_insert_on_top.py`.

## Tokens: sneda foton rättas efter mått, provutskrift av hålet och sparade lådor — 2026-12-30 (0.9.9.80.357, Björn)
- **Mått på fotot**: *Measure* i formfönstret. Dra en linje mellan två punkter och skriv hur långt det är på den riktiga token. `trace.correct` räknar ut matrisen: ett mått ger skalan, två förhållandet mellan bredd och höjd, fler tar även bort kamerans lutning. Det som inte är mätt ändras så lite som möjligt. Fotot, punkterna och linjerna flyttas i ett ångrasteg (`OutlineDialog._move`, som även *Straighten* använder).
- Linjerna ligger i `Canvas.measures`, i fotots pixlar. Finns det linjer kommer *Width* och *Height* från dem, och fälten är låsta. Annars går det att skriva *Height* direkt. Mått som inte går ihop sägs i texten; orimliga (`MOST` 0,4) ändrar ingenting. Linjerna sparas inte med token.
- **Provutskrift** (*Test print…*): bara en låg ring med tokenens hål, inte en låda (Björns önskemål). `fit_test.ring` använder samma `tokens.hold` och spel som lådan, 2,4 mm hög med 1,6 mm vägg. De första 0,4 mm är hålet 0,3 mm vidare, för där trycks plasten ut mot plattan. Öppnas i slicern eller sparas som 3MF. Björns bricka: 2,5 g, hela lådan 157 g.
- **Sparade lådor**: `recipes.Recipes`, en JSON-fil per låda i `.state/data/game_insert_trays/`. Sparas på sista sidan (*Just one tray*), öppnas och tas bort på första. Samma namn skriver över, och då står det *Replace* på knappen. De läses genom `P.renew` som utkasten.
- `new_cell` tar inte `play` eller `outline`; de läggs till efteråt.
- Inte provutskrivet. Test: `tests/test_game_insert_measured.py`.

## Tokenformen: rak bild, symmetri och mjuka kurvor — 2026-12-30 (0.9.9.80.356, Björn)
- **Rak bild**: `trace.straighten` ger en 3 × 3-matris. Först vridning (`lean`, eller 45° därifrån om formen är lika symmetrisk där och får fler raka sidor), sedan minsta kvadrat på linjer som nästan är vågräta eller lodräta. Lutningen rättas bara när de är minst `MOSTLY` 35 % av omkretsen. `warp` flyttar fotot och låter kanten fortsätta utanför, så att nästa spårning inte ser ett hål.
- **Begränsning**: en token som verkligen är svagt konisk (under ca 8°) rätas också upp. Ångra ger fotot som det togs, och då rörs det inte förrän man trycker *Straighten* (`Canvas.upright` = `False`).
- **Kurvor**: `curves.bend` drar en Bézier mellan punkterna. `corners[i]` = `True` hörn, `False` mjuk, `None` avgörs av formen. `trace._fitted` tar bort punkter så länge kurvan håller sig nära kanten, som `_finer` lägger mellan pixlarna. En båge svänger dubbelt så mycket på dubbla sträckan, ett hörn lika mycket; så skiljs de åt.
- **Symmetri**: `curves.Mirror`. `Canvas.points` är då bara den ritade delen, från linje till linje; `spots()` ger allt runt om och `source` är hela formen som delen skars ur, så att linjen kan flyttas fram och tillbaka.
- Lådan läser fortfarande bara `cell["outline"]`. `cell["handles"]` är punkterna att fortsätta med; saknas de blir alla punkter hörn, så gamla former ser ut som förut.
- Provat på Björns foto (två brickor, beskuret till den ena). Inte provutskrivet. Test: `tests/test_game_insert_outline.py`.

## Skjutlock: tjockare lock och hårdare snäpp, även mot foten — 2026-12-30 (0.9.9.80.355, rapport 20261230-125145)
- **Orsak**: locket var 1,0 mm. Tungans raka sida var bara 0,5 mm hög, så knölen tog i en smal remsa. I lockets ändar var greppet om foten 0,25 mm, ungefär lika mycket som utskriftens fel.
- **Locket**: `P.LID_PLATE` 1,6 och `SLIDE_NEST` 1,6; `SEAT` är summan. Rälsen, knölen och tungan räknas från plattans ovansida (`over`), så de följer med om tjockleken ändras.
- **Tungorna**: griper 0,6 mm (0,5) över 1,1 mm höjd. `TONGUE` 13, så töjningen är kvar på ca 2,2 %. Knölen är 45° på vägen in och 55° på vägen ut. Beräknad kraft för att dra ut locket: ca 1,9 gånger.
- **Foten**: griper 0,45 mm, med 45° undersida. `_spring` ger fjäderns och knölens halva längd: knölen blir kortare på små lådor så att `BEND` 7 mm fjäder finns kvar på var sida (annars över 5 % töjning). Långa fjädrar är kortade till 12 mm, för de var för veka. `SLIDE_FOOT` 1,55 och `SLIDE_FLOOR` 1,4 ger plats för den djupare skåran.
- Beräknad kraft för att lossa foten: ca 3,5 gånger på 45 mm djupa lådor och ca 10 på dem från 52 mm, men bara ca 1,1 gånger på rapportens (39,8 mm), där fjädern redan var kort och styv. Där är vinsten det djupare greppet.
- Priset: 1,2 mm mer höjd per låda och mer plast (El Dorado med små lådor 206 → 236 g). Handplacerade lådor kan bli "too small" när de öppnas i guiden. Nya lock passar inte gamla lådor. Samma mått i `sliding_lid_box.py`, ändra i båda.
- Krafterna är balkformler, inte mätta. Inte provutskrivet. Test: `test_lids_are_thick_and_bite_in_both_joints`, `test_the_springs_in_a_lid_are_long_enough_not_to_break`.

## Game Insert: bara en låda, exakta mått och läsbar text — 2026-12-30 (0.9.9.80.354, Björn)
- **Bara en låda**: första sidan frågar *A whole game* eller *Just one tray*. `P.single_plan()` har `plan["single"]`: `box` är då största tillåtna mått, inte en spellåda. `pack._by_itself` tar formen med minst plast plus `AREA` för bottenytan (annars blev 50 kort två låga högar), utan ramar. `checks` hoppar över det som handlar om lådan runt om.
- `guide.SinglePage` ärver korten, tokens och figurerna, så ett nytt fält där syns även här. Allt nytt läggs i samma låda (`settle`).
- Eget utkast bredvid spelets: `game_insert_draft_tray.json` (`_draft_of`). Det tas bort när lådan lagts i modellen, för där ändras den.
- **Exakta mått**: luften läggs redan till av appen (0,5 mm per sida för kort och tokens, 1 mm över, 1 mm runt figurer, 15 % för lösa högar, 1 mm mot spellådan). `Page.air` säger det på varje sida, med värdena ur `P`.
- **Text**: `fit_text.draw` vrider, krymper (minst 9 px) eller kortar namnet och lägger en platta bakom. Används på kartan och i *Design the trays*. Mätbildernas etiketter blir minst 12 px även när bilden krymper.
- Test: `tests/test_game_insert_single.py`. Inte provutskrivet.

## Game Insert: enklare guide, avancerat bakom en knapp — 2026-12-30 (0.9.9.80.353, Björn)
- `InsertPlanner.advanced` (inställningen `insert_advanced`, av från början) styr hela fönstret. En ny avancerad inställning registreras med `Page.extra(changed, widgetar, form=, when=)`: den visas i avancerat läge, och alltid när `changed()` säger att den är ändrad. Annars skulle ett dolt värde påverka lådorna utan att synas.
- `Page.tune()` visar och döljer. Medan man skriver (`_store`) döljs inget, annars försvinner fältet under markören.
- *Design the trays* är ett avancerat steg. `steps()` ger sidorna man går igenom; `go()` tar fortfarande sidans nummer i `pages`. Steget finns kvar om något är ändrat där (`DesignPage.is_changed`).
- Runt lådan döljs *Boards*, *Only this tray*, *Build plate*, lager, vridning och yttermått. *Arrange by itself* syns när den är av.
- Innehållssidornas formulär ligger i `forms[slag]` i stället för en `QStackedWidget`, som tog plats för det högsta även när det inte syntes.
- Test: de tre sista i `tests/test_game_insert_ui.py`.

## Game Insert: väggar på 1,6 mm — 2026-12-30 (0.9.9.80.352, Björn)
- `P.WALL` 1,6 (fyra linjer), golvet kvar på 0,8. `P.BEFORE` har standardmåtten per planversion: ändras standarden igen, lägg till en rad och höj `VERSION`. `rescue` föreslår 1,2 och 0,8.
- **Rundningen i en lös hög försvann**: med tjockare vägg är fotens egen lutning större än 8 mm rundning. `P.SLOPE` är nu 9, och hålrum görs först över 4 mm (`slope_void`), så att den kanten är massiv som förut. Vid väggar över ca 1,9 mm försvinner rundningen igen.
- **"Too small" på en låda som Omacad själv placerat**: `pack._shapes` avrundade 23,107 till 23,1 mm. Måtten avrundas nu alltid uppåt.
- Rapportens insats: 93 g (0,8), 118 g (1,2), 142 g (1,6). I testet med tolv påhittade spel får sex inte plats i tredjedelar (ett vid 0,8). Inte provutskrivet.

## Game Insert: tjockare väggar och lock som låser hårdare — 2026-12-30 (0.9.9.80.351, rapport 20261230-111450)
- **Orsak**: slitsen bakom lockets tungor var 15 mm lång, så hävarmen från knölen till fästet var 11 mm. Knölen tar 0,5 mm, och så långt böjde sig tungan nästan utan kraft. Väggarna var två linjer (0,8 mm).
- **Låset**: `solids.TONGUE` 12 och `SLIT` 1,0 mm (var 15 och 1,2). Hävarmen blir 8 mm, alltså ca 2,6 gånger kraften enligt balkformeln (kub på längden). Töjningen är då ca 2,3 %, nära gränsen för PLA: korta inte mer utan provutskrift. Samma värden i skriptet `sliding_lid_box.py`, ändra i båda.
- **Väggar**: `P.WALL` 1,2 (tre linjer) och `P.FLOOR` 0,8. `P.renew` ger planer med `version` 1 och de gamla standardmåtten de nya, men bara när Omacad placerar lådorna själv. Modellen ändras först när den öppnas i guiden och läggs in igen.
- Tätt packade spel kan sluta få plats, särskilt i tredjedelar. `rescue` föreslår då 0,8 mm väggar. El Dorado med fyllda lådor går från under 180 till 230 g.
- Inte provutskrivet. Test: `test_the_tongues_that_lock_a_lid_are_short_and_stiff`, `test_plans_with_the_old_thin_walls_get_thicker_ones`.

## Game Insert: hål i golvet även bredvid tokens — 2026-12-30 (0.9.9.80.350, rapport 20261230-103925)
- **Orsak**: golvhålen gjordes bara inne i tokenens form. Hörnen utanför (rund, sexkant, egen form) är tomma men hade helt golv, 1,2 mm med fot.
- `solids._spare_floor` öppnar dem sist i `_tray`, ur snitt av den färdiga lådan. `LEDGE` 2,5 mm golv blir kvar vid väggar, fingerurtag och andra hål, och hål smalare än 4 mm utelämnas. `open`, `hole`/`light` och `closed` (smådelar i lådan under) gäller som för de andra hålen.
- Rapportens låda: 39,5 → 37,5 cm³ (ca 2,5 g), tolv nya hål. `weight.plastic` är oförändrad: skillnaden är mindre än dess fel. Inte provutskrivet.
- **Fälla**: att skära en kontur med en exakt kopia av sig själv kan lämna en flisa utan volym, som `decompose()` räknar som en del.
- Test: `tests/test_game_insert_spare_floor.py`.

## Game Insert: brickor som fyller 1/2 eller 1/3 av höjden — 2026-12-30 (0.9.9.80.349, rapport 20261230-102825)
- **Önskemål**: *Fill the box* ger full höjd, men ibland vet man att fler lådor ska ovanpå. Nya val i *Trays*: `plan["share"]` = 1, 2 eller 3 (saknas = 1, gäller inte när `compact`). Det är höjden som delas; ytan blir så liten som möjligt, som förut.
- `P.steps_up` ger de tillåtna höjderna. `pack.rooms` provar dem nedifrån, så en bricka tar en del till bara när innehållet inte ryms (höjd eller golvyta). `pack._grown` ger lagrens höjd och används av både kostnaden och placeringen. `tokens._arranged` lägger ut facken för samma höjd.
- Delarna räknas utan att lådorna går ner i varandra, så en full stapel slutar någon mm under brädena.
- `rescue` föreslår full höjd när delarna inte räcker. Test: `tests/test_game_insert_share.py`.

## Game Insert: bottenkanten där locket öppnas, och bild av valet — 2026-12-30 (0.9.9.80.348, Björn)
- **Orsak**: `design.reach` valde alltid framsidan för en lös hög. Där hänger lockets kanal över kanten. Med skjutlock provas nu högra gaveln (där locket dras ut), sedan vänstra, och framsidan bara när facket inte når någon gavel. Presslock är som förut. `reach` valt för hand gäller alltid.
- **Bilden**: `pictures.draw_edge` ritar lådan i genomskärning när en kant väljs (`edge_chosen`). `InsertPlanner._turn_to_edge` vrider vyn, och *Contents* stängs av, för högen täcker kanten. Rutan får tillbaka sitt läge när man lämnar tokensidan.
- **CI**: bygget av .346 föll för att `dialogs.base.SIDE_HOST` pekade på ett raderat huvudfönster från en tidigare testfil. `conftest.close_windows_of_the_file` nollställer den nu.
- Test: `test_the_edge_is_where_no_rail_of_the_lid_hangs_over_it`, `test_choosing_the_bottom_shows_where_the_edge_is`.

## Game Insert: lös hög som blandade tokens, snabbare förhandsvisning — 2026-12-30 (0.9.9.80.347, Björn)
- `ui/insert_planner/heap_picture.py`: två lager tokens ovanpå en enkel kärna, fast frö, minns svaret per storlek. Högst ca `MANY` 120 per hög; en stor hög får större tokens i stället för fler. Bara bild, tokens i högen har ingen koppling till de verkliga måtten.
- **Orsak till långsam omritning**: varje kropp gick genom `set_body_color` (ett ångrasteg med yt- och kantanalys), och alla nät räknades om vid varje ändring. `BoxView` sätter nu färgen direkt, och `_reuse_mesh` återanvänder nätet när trianglarna är desamma.
- Mätt med programvaru-GL, en hög: 88 ms som block förut, 177 med tokens utan återanvändning, 23 med. Sex högar: 303, 957 och 92 ms. Att vrida vyn kostar mer än förut (8 → 18 ms, sex högar 24 → 84 ms), mest i programvaruritningen; inte mätt på riktig GPU.
- Test: `tests/test_game_insert_heap_picture.py`.

## Game Insert: fingeröppningar och tokens på högkant — 2026-12-30 (0.9.9.80.346, Björn)
- **Orsak**: öppningen var halva tokenens bredd, så en token på 20 mm fick 10 mm. Någon standard för insatser finns inte på nätet. Måtten följer fingerbredd: pekfinger 20 mm och tumme 21 mm vid 95:e percentilen.
- `P.opening` = högst `NOTCH` 22 och lämnar `LIP` 2 mm vägg på var sida. `FINGER` 20 är minsta bredd. Alla (geometri, text i botten, ritytan, kontrollen) frågar där eller i `design.opening_at`.
- **Riktning**: `P._facing` vrider avlånga tokens mot öppningen i lådor utan delningsträd, och `_Sizes._in_reach` gör det i träd. Gaveln duger bara när sorten har en enda hög. `nest` räknar varje sort som om den låg inne i raden (`inmost`).
- **På högkant**: `cell["standing"]` på `stack` (saknas = Omacad väljer, `P.on_edge`). Under 24 mm åt båda hållen ställs de i rader på högst `ROLL` 90 mm. Öppningen börjar vid 45 % av tokenens höjd, så väggen håller dem.
- **Ihåliga bottenkanter**: `P.slope_void` är triangeln bakom skinnet (`SKIN` 1,2 mm). Hålrummet är slutet och blir en del med negativ volym i `decompose()`.
- Sparade modeller från .345 och tidigare kan få nya mått när de öppnas i guiden. Inte provutskrivet. Test: `tests/test_game_insert_fingers.py`.

## Game Insert: kanten i botten på en lös hög — 2026-12-30 (0.9.9.80.345, Björn)
- **Orsak till hyllan**: rundningen började vid fackets kant (`well.y`, 1,85 mm), men ytterväggens insida står vid 0,8 mm ovanför foten. Kvar blev en 1 mm bred hylla. `heaps.slopes` räknar nu från väggens insida.
- En kant som är mindre än fotens egen lutning (`P.slant_top`) ritas inte, för då blir det bara en knyck. I låga lådor syns därför bara fotens 45°.
- **Val per hög**: `cell["bottom"]` = `round`/`chamfer`/`plain` (saknas = Omacad väljer), `slope` i mm, `around` = alla sidor. `P.along` räknar minsta längd med det som kanterna tar, och `weight.plastic` tar med deras vikt. Omacads egen rundning räknas inte av, som förut.
- Kanterna är massiva i modellen. Gramvikten räknar dem som helt fyllda, men slicern fyller dem glest. Inte provutskrivet. Test: `tests/test_game_insert_heaps.py`.

## Skrivarens namn på byggplattan — 2026-12-30 (0.9.9.80.344, Björn)
- `label_triangles` i `build_plate_mixin.py` ritar namnet i plattans främre vänstra hörn, som fyllda trianglar i samma genomgång som skuggningen. Versalerna är 3 % av plattans kortaste sida. Gäller även Game Insert, som ärver `render_build_plate`.
- **Namnet sparas nu**: `print_check["printer"]` bredvid `bed`, för A1 mini och Prusa MINI är lika stora. Namnet gäller bara om måtten stämmer (`build_plate.printers_of`). Finns bara ett mått sparat står alla skrivare med det måttet på plattan.

## Game Insert: väntar medan man skriver — 2026-12-30 (0.9.9.80.343, Björn)
- `InsertPlanner._soon`: 0,25 s efter siffror och val, men 1,5 s (`WRITING`) när fokus ligger i ett textfält som ändrats. Enter eller att lämna fältet ritar direkt. Gäller alla `QLineEdit` i fönstret, även nya, utan egen koppling. Texten sparas i planen för varje tecken; bara packning och ritning väntar.
- Ångra räknar först in det som väntar.

## Game Insert: luft i ml, lättare lådor och hela figurer — 2026-12-30 (0.9.9.80.342, Björn)
- **Figurer**: `figures.py` räknar ut hur alla ligger, i rader och lager och vid behov i två grupper vridna åt olika håll. Både facket (`P.piece_rooms`) och bilden (`meeples.lay`) frågar där, så att alla som räknas också ryms och syns. Upp till `LAID` 12 läggs på plats; fler hälls i och får dessutom 1,4 gånger sin volym som förut.
- Sparade modeller från .341 och tidigare kan ha för små fack för figurer. Öppnas de i guiden med *Arrange by itself* av visas "too small for its contents"; slå på den.
- **Vikt**: `weight.plastic` uppskattar plasten ur mått och väggar, anpassad mot 350 byggda lådor (typiskt fel 9 %, som mest 30 %). `tokens._best` och `pack._cost` väljer efter den när `plan["compact"]`. Läget som fyller spellådan väljer som förut.
- **Orsaken till luften**: en mm lägre packning var värd ca 2,2 g plast, så lådorna blev låga och breda. Nu ca 0,3 g (`HEIGHT`). `narrow` håller fortfarande emot långa lådor. `P.full_heights` ger höjder där en hög precis fyller facket.
- Uppmätt (g): två högar + tre sorter 107 → 50, stor hög + två sorter 103 → 58, platt hög + lös hög 53 → 31, sex sorter + två högar 113 → 113, El Dorado 134 → 133.
- **Luften**: `tokens.air` = fackets rum minus högens egen plats (spelet inräknat), bara i lådor där högar delar plats med något löst. Inte provutskrivet.

## Game Insert: spelarnas färger — 2026-12-30 (0.9.9.80.341, Björn)
- `P.PLAYER_COLORS` i ordning: röd, blå, grön, gul, svart, vit, lila, orange, sedan fyra att byta till. Någon statistik fanns inte på nätet; ordningen följer BGG-trådar (de fyra första i nästan alla spel, resten vid fler spelare).
- `plan["player_colors"]` är alla namn i spelarnas ordning och saknas tills något ändrats. En upptagen färg byter plats (`set_player_color`), så två spelare får aldrig samma.
- `meeples.colors`: i en låda per spelare får pjäserna spelarens färg, i en gemensam delas de lika på spelarna. Bara bilden; lådornas plast har kvar sin färg.
- **Känt, inte rättat**: `design._Sizes.poured` räknar pjäsernas fack på volym (`heap_volume`, 1,4 gånger) och bara att EN pjäs ryms. Hela pjäser går inte alltid i: 3 st 15 × 15 × 30 får 28 × 60 × 18 mm. I 30 av 60 provade fall ritar `meeples.lay` färre än antalet, och då kan en spelares färg saknas i bilden.

## Game Insert: pjäser ser ut som meeples — 2026-12-29 (0.9.9.80.340, Björn)
- `model/game_insert/meeples.py`: konturen (1 × 1) sträcks till bredd × höjd och får djupet som tjocklek. Bara bilder; lådornas mått räknas som förut i `plan`/`design`. `lay` lägger pjäserna i facket, helst liggande, annars åt det håll där flest får plats. En stor hög ryms inte alltid i raka rader, och då ritas färre (27 av 40 i testet). Ritytan använder `flat=True` och kan visa färre, för en stående meeple är bara en rektangel uppifrån.
- Allt av slaget `pieces` ritas så, även tärningar och broar.

## Game Insert: sorter rygg mot rygg, text per hög, mindre text — 2026-12-29 (0.9.9.80.339, Björn)
- **Rygg mot rygg**: `model/game_insert/nest.py`. Lådan är en rad av kolumner: en sort, eller upp till fyra med några framför och andra bakom. Varje sorts minsta bredd räknas en gång för alla höjder och djup (numpy), och den smalaste uppsättningen kolumner hittas exakt över delmängder (nio sorter i taget). Allt rör fram- eller baksidan och går därför att nå. `tray["deep"]` är djupet där kolumnerna är fulla. De gamla raderna provas också, och billigast vinner (`cost_of`). `tokens._arranged` minns svaret; namn och texter ingår inte i nyckeln.
- **Packaren** valde förut gärna en lång och låg låda. `pack.LONG`: en låda med flera sorters tokens som är längre än 1,6 × bredden kostar extra. Uppmätt: sex runda sorter 215 × 70 → 160 × 71 mm (108 → 94 g), åtta blandade 241 × 76 → 172 × 75 (90 → 77 g).
- **`_Sizes.steps`**: för bara högar provas de storlekar som finns i stället för blind halvering. Det var för långsamt i nästlade träd.
- **Text per hög**: `cell["marks"]` = lista, räknad bakifrån från vänster sett uppifrån (`marks.order`); tomt = `cell["mark"]` eller namnet. Fälten är `ui/insert_planner/mark_fields.py`.
- **Minsta text**: 2,8 mm versalhöjd, 2,4 om allt är versaler. Provat genom att slica i Bambu Studio (P1S 0,4, 0,20 Standard) och rita översta lagret ur G-koden: vid 2,4 fylls e och a igen, vid 2,0 flyter bokstäverna ihop. Inte provutskrivet.

## Tokenformen: lupp, zoom och beskärning — 2026-12-29 (0.9.9.80.338, Björn)
- `outline_dialog.Canvas`: `zoom`/`moved` ligger ovanpå inpassningen i `_view`, så punkterna är alltid i fotots pixlar. Luppen ritar samma `_paint` med större skala. `crop` flyttar med punkterna. Konturen spåras om bara när den inte är ändrad för hand (`_found`), och allt är ett ångrasteg.

## Game Insert: namn i botten, egen tokenform från foto, skrivarens platta — 2026-12-29 (0.9.9.80.337, Björn)
- **Namn i botten**: `model/game_insert/marks.py`. `plan["marks"]` = alla fack, `cell["mark"]` = egen text (`-` = ingen). 0,4 mm djupt; golvet blir minst 1,0 mm (`P.slab`), och golvhålet lämnar ett band under texten. Versaler under 4 mm utelämnas. Får inget av sortens fack plats med namnet blir det en not.
- **Skrivaren**: `plan["bed"]` och `plan["split"]` sätts av `InsertPlanner.use_printer` ur inställningarna (`print_check["bed"]`, `split_to_printer`). Packaren håller lådor inom plattan (`P.fits_bed`, 6 mm marginal). Bara innehåll som självt är för långt (`P.too_long`), eller en storlek vald för hand, ger en delad låda. `pieces.py` delar lådan och locket med laxstjärt, helst där golvet är helt. `on_plates` klarar plattor som inte är kvadratiska.
- **Egen form**: `trace.py` (bara numpy och shapely) hittar konturen: ytan runt om anpassas som ett lutande plan per färg, Otsu, största delen. `lean` rätar upp efter spegelsymmetri, annars efter minsta rutan. `cell["outline"]` har bredden 1 och y uppåt. `tokens.form_of` ger det som `outline`/`hold` ritar av. `hold` lägger spelet jämnt runt om och tar bort gods tunnare än 3 mm som sticker in i hålet. Fönstret är `outline_dialog.py`.
- **Spel**: `P.play_of(cell)` är totalt, `cell["play"]` per sida. Standard 0,5 per sida, 0,7 för egen form.
- **Fälla**: när urtaget sitter till vänster eller höger byter `_pile` x och y. En form som inte är spegelsymmetrisk måste då speglas in, annars blir hålet spegelvänt.
- Tester: `test_game_insert_printer.py`, `test_game_insert_outline.py`. Inte provutskrivet; foton är bara provade med ritade bilder.

## Skjutlock: snäppen bara med fot, och bredvid fingerurtaget — 2026-12-29 (0.9.9.80.336, Björn)
- Fjädrarna i lockets ändar håller bara foten på lådan ovanför. Med fas utelämnas de, i skriptet och i Game Insert (`_slide_lid(clicks=)`). Tungorna som låser locket är kvar.
- **Skriptet**: `hold` väljer var en ände håller foten: en knöl i mitten, eller två kortare på var sida om ett urtag som går genom foten. `holds` ger det för båda ändarna, och skårorna i foten och knölarna i locket läser samma värden. Ryms inget blir änden slät.
- I Game Insert går lockets håll inte att välja, så där sitter snäppen kvar i mitten. Inte provutskrivet.

## Game Insert: tokens i olika former, en låda för alla eller en per sort — 2026-12-29 (0.9.9.80.335, rapport 20261229-224624)
- **Former**: `cell["shape"]` = `round`/`hex`/`square`/`rect` (saknas = `rect`). Bara rektangeln använder `h`; `content_size` räknar ut resten. Sexkanten mäts mellan två raka sidor. `solids._cradle` bygger hålet: tunn vägg i tokens form, band till väggarna, små hörn fylls. En upphöjd hög ligger på en 45°-hylla runt om.
- **`model/game_insert/tokens.py`**: `plan["tokens"]` = `one` (nya planer), `each`, `own` (saknas nyckeln). `lay_out` lägger sorterna i en eller två rader och körs vid varje `refresh`; trädet ligger i både `layout` och `made`. Skiljer de sig åt har användaren ändrat för hand, och då rörs lådan inte. Lådor med kort eller figurer lämnas i fred.
- **Rutan**: `token_pictures.py` ritar mätbilderna. På tokensidan visas bara den valda lådan, utan lock (`InsertPlanner._close_up`), och vyn återställs när man lämnar sidan.
- **Rättat**: `design.smallest` gav en höjd som `_place` sedan avrundade nedåt, så lådan blev "too small". Höjden avrundas nu uppåt.
- **Känt**: i en trång låda kan ett korthörn nudda den runda foten med 0,1 mm (fanns redan). Tokenhålen (0,5 mm spel runt om) är inte provutskrivna.
- Test: `tests/test_game_insert_tokens.py`.

## Skissens Offset inåt tappade rundningarna — 2026-12-29 (0.9.9.80.334, rapport 20261229-225453)
- **Orsak**: en offset behåller bågens mittpunkt, så R5 med 5 mm inåt blir radie 0 och bågen togs bort. Geometriskt rätt, men inte det man vill ha.
- **Lösning**: `_round_lost_fillets` i `sketch_offset.py` rundar hörnet med den ursprungliga radien, eller den största som lämnar halva linjen till nästa hörn. Gäller bara en båge som tangerar en linje på var sida. Bågar som har radie kvar är koncentriska som förut (R5 med 4 mm ger R1).
- Kryssrutan *Keep fillets that don't fit* i Offset är på som standard; av ger exakt parallellkurva. I modellen är `keep_fillets` av som standard. Finns en kontrollpunktsspline i urvalet gäller rutan länken i stället, och rundningarna behålls alltid.
- Test: `tests/test_sketch_offset.py`.

## Skjutlockslådan: kortstorlekar, plan botten för kort och lockets håll — 2026-12-29 (0.9.9.80.333, rapport 20261229-225037)
- Bara skriptet `sliding_lid_box.py` och dess kopia i `~/.config/omacad/scripts/`; Game Insert har redan kortstorlekar men inget val av lockets håll.
- **Fot eller fas för kort**: med foten bärs korten bara i kanterna på lutningen, 3,3 mm över golvet. Med 1 mm fas ligger de på golvet. Att välja kort byter därför till fas (`fit_card`); väljer man foten efteråt står den kvar och loggen säger hur högt korten ligger.
- **Kortvalet** styr `width`/`depth` via `ctx.adjust`; ändras ett av måtten går valet till *Own size*. Hylsornas mått är samma som `SLEEVES` i `game_insert/plan.py`, så ändra i båda.
- **Lockets håll** (`opens`): skal och lock byggs alltid med utgången åt höger och vrids av `turned`. Mellanväggar och fingerurtag sitter kvar.
- **Appen**: `ctx.changed` var tomt vid ändring under *Settings* i trädet och vid *Run*. Då vann kortvalet över en nyss ändrad bredd. Inte provutskrivet.

## Skjutlockslådor: flärp vid fingerurtaget, valbar botten, eget skript — 2026-12-29 (0.9.9.80.332, rapport 20261229-213346)
- **Orsak**: urtagets vidgade överkant (`_notch`, tratten) gick 2 × vägg = 1,6 mm in, men lockets skena och hylla når 1,9 mm. Kvar blev två remsor på 0,3 mm. Etikettfickan lämnade samma sorts hinna.
- **Lösning**: båda skär förbi skenan (`RAIL`). Testet letar gods tunnare än 0,38 mm i snitt vid skenan.
- **Botten**: `plan["chamfer"]` = fas i mm i stället för foten, bara på lådor med skjutlock; saknas nyckeln eller är den `None` gäller foten. `P.clicks` säger om lådan har foten. Med fas ligger innehållet lägre, men lådorna står plant på varandra och låser inte. `plan["open"]` = golvhålens yta i procent av den största (100 = 7 mm kant, som förut).
- **Skriptet** `scripting/examples/sliding_lid_box.py` har all geometri själv, som de andra medföljande skripten. Testet jämför det med `_slide_shell`/`_slide_lid`, så ändra i båda.
- **Fälla**: större fas än ca 3,5 mm ger så runda hörn att locket tar i dem. Därför är högsta värdet 3 mm. Inte provutskrivet.

## Game Insert: insatser för brädspel — 2026-12-29 (0.9.9.80.325)
- **Delar**: `model/game_insert/` (`plan.py` planen som ren JSON, mått och kontroller; `pack.py` automatisk placering; `solids.py` geometrin; `group.py` objektgruppen `kind="game_insert"` som bär planen) och `ui/insert_planner/` (`guide.py` sidorna, `pictures.py` ritade mätbilder, `map_view.py` planen uppifrån, `box_view.py` 3D, `planner.py` fönstret).
- **Stapling**: lådans fot går in 45° (`step`, `sink`) och ner i kanten på lådan under. Lock = en mycket låg låda med samma fot, plus klämribbor. En fot som korsar en kant står ovanpå den; `settle` räknar ut höjden och om lådan står stadigt (minst två kanter, annars vippar den).
- **Skjutlock (0.9.9.80.331)**: `plan["lids"]` = `slide` (standard) eller `press`; saknas nyckeln gäller `press`, så gamla modeller ändras inte. `_slide_shell`/`_slide_lid` följer Björns förebild (brädspelslådor.zip): hylla och 45°-list i långsidorna, höger gavel lägre, knöl + tunga som snäpper, fjädrande gavlar i locket som griper skåror i foten på lådan ovanför. Foten är smalare (`SLIDE_IN`), så innehållet räknas från `base`, inte `floor`. `nest(upper, lower)` säger hur djupt en låda går ner; en skjutlockslåda får inte stå i en öppen låda, och två måste stå åt samma håll. Inte provutskrivet.
- **När en låda är för hög** räknar `_too_large` ut hur många mm som saknas (`lowest`) och provar vilka ändringar som räcker (`LOWER`); `rescue.ways` provar samma sak på hela planen.
- **Packaren** (`_search`) börjar från `STARTS` slumpade pussel och ändrar lite i taget; för högt räknas som ett steg på vägen. `_put_over` ställer lådor på brädhögar och på lådor av nästan samma storlek (`NEST`). Fast frö; den tar det billigaste förslaget där `checks` inte ger fel. Tomrum över `SPACER_FROM` får en bottenlös ram i stället för större lådor.
- **Lådornas form, mätt i Bambu Studio (P1S, 0,20 Standard)**: vägg 0,8 blir två linjer 0,42 utan gap infill; 0,88 ger 0,11 mm gap infill. Bara en vägg per hög öppnas (två = två halvor på en tunn botten). Högar som är mer än `LIFT_FROM` lägre än facket ligger på fyra hörnhyllor (`_shelf`, 45° ut ur väggarna) strax under locket; tidigare åtta tunna fenor, som såg ut som fel och var spröda.
- **Egen design (0.9.9.80.328)**: `model/game_insert/design.py`. `tray["layout"]` är ett delningsträd (rad `x` / kolumn `y`, löv = fackets id, `share` = hur överbliven plats delas). `tree()` rättar alltid trädet mot lådans verkliga innehåll, så mätsidorna kan ta bort och lägga till utan att känna till det. `_Sizes.need` räknar minsta mått rekursivt; väggar kan därför aldrig dras så att innehållet inte får plats. Lådor utan `layout` går den gamla vägen och är oförändrade. `tray["least"]` = minsta yttermått, som även packaren följer. Rityta: `ui/insert_planner/board.py`, sidan `design_page.py`.
- **Små lådor är standard (0.9.9.80.329)**: `plan["compact"]`. Lådorna växer inte, inga hyllor (`lift` = 0 om inte facket säger `raised`), ramar tar glipor över `FRAME_FROM`, `free_room` visar största fria ytan. Bara lådor som bär andra får lagrets höjd. `False` = det gamla läget som fyller spellådan.
- **Etiketter**: `tag`/`tag_side` på låda eller fack, `design.tags` väljer sida ur trädet (utan mått), `insets` tar 0,6 mm av rummet på den sidan. `solids._pocket`: bakvägg i 45° ur sidan, spår 0,85 för remsa 0,6, fönster öppet uppåt. Remsan ligger med framsidan mot plattan, bokstäverna är en egen kropp (0,4 djup) och `rides` med remsan. Inte provutskrivet.
- **Brädhögar**: `boards.py`. `plan["boards"]` = högar med egna mått; `top` räknas ur dem (`measure`), så all annan kod läser bara `top`. `arrange` provar att lägga ner högar bredvid lådorna (`put_down`: en ställföreträdare med `spacer` + `pile` som inte skrivs ut) och behåller det som gör hela packningen lägre.
- **Uppslag av spelet**: `lookup.py` (bara standardbiblioteket). Wikidata + Commons utan nyckel (spelare, ibland bild, aldrig lådmått). BGG:s XML-API kräver sedan hösten 2025 en nyckel (inställningen `bgg_token`); utan den svarar det 401. BGG:s interna API används medvetet inte. Bilder i `.state/data/game_insert_pictures/`, planen har bara filnamnet. BGG-delen är testad mot ett påhittat svar, inte mot tjänsten.
- **När allt inte får plats**: `rescue.py` provar varianter på riktigt med `pack.arrange` och visar bara dem som går. `tray["bag"]` = ingen låda utan platt påse ovanpå; `bags_height` drar av höjden.
- Utkastet sparas i `.state/data/game_insert_draft.json` vid varje ändring. El Dorado-exemplets lådmått och brickmått är gissningar tills de är uppmätta. Passningen (`FIT` 0,25, `RIB` 0,05) är inte provutskriven.

## Skriptets inställningsruta hoppade i sidled — 2026-12-28 (0.9.9.80.324)
- **Orsak**: `_refill_part` räknade om vänsterkanten; en kortare ruta ryms under browsern och flyttades dit. Beror på typsnittets höjd, så det syntes bara i CI (bygget av .322 och .323 föll).
- **Lösning**: rutan behåller sin vänsterkant så länge den får plats där. Test: `test_a_popup_that_shrinks_stays_where_it_is`.

## AI-agenter på Windows — 2026-12-28 (0.9.9.80.323)
- **Problem**: New Script with AI hittade ingen agent på Windows, eller startade en utan fönster.
- **Orsaker**: förvalet `omarchy` föll bara tillbaka på `agy`; npm lägger agenter som `.cmd`, som `Popen(["codex"])` inte startar; exe:n saknar konsol.
- **Lösning**: `omacad/ai_agents.py` äger allt: `find` (`.exe`/`.cmd` samt installationsmapparna), `command`, `launch`. På Windows `cmd.exe /k` i ny konsol, med miljön rensad från PyInstallers variabler och DLL-mapp. Ny agent = en rad i `AGENTS`.
- **Kontroll**: `tests/test_ai_agents.py`, och `Omacad.exe --selftest` startar en låtsasagent (`codex.cmd`) på riktigt i CI:s Windows-bygge. Riktiga agenter är inte provade på Windows.

## Burk med textremsa: smalare ram bredvid remsan — 2026-12-26 (rapport 20261226-192539)

- Bara användarskriptet `burk_med_remsa.py` (backup `.bak-ram`), ingen appkod.
- **Orsak**: den släta plattan runt fönstret gick `FRAME` 4 mm utanför spåret åt alla håll. I sidled blev det en klump på var sida i stilar med mönster.
- **Lösning**: `FRAME_SIDE` 1 mm i sidled. Uppåt och nedåt är det fortfarande 4 mm, för där tar fönstrets fasade kant upp till 1,7 mm. Godset runt spårets ändar, remsan, spåret och locket är som förut.
- Test: `test_the_frame_is_narrow_beside_the_strip`. Inte provutskriven.

## Burk med textremsa: sågtandslinje på insidan under halsen — 2026-12-26 (Björns skärmbild)

- Bara användarskriptet `burk_med_remsa.py` (backup `.bak-facetter`).
- **Orsak**: förtjockningen bakom remsan var ett platt hölje som böjdes med `refine_to_length` + `warp`. Höljets trianglar var upp till 34 mm långa och 0,03 mm höga, och de fick olika facetter när de böjdes. Samma sak gav strecket bredvid fönstret i Lantlig.
- **Lösning**: `plate` byggs direkt som ett nät ur två ringar (`_outline`) med punkter vid burkens egna facettkanter (`SEG`), så att varje facett är plan och snitten mot burken blir rena.
- Når förtjockningen nästan upp till skuldrans fas går den ända dit. Förut blev det en smal skåra mellan dem.
- **Lärdom**: att böja kolumner var för sig och slå ihop dem med union lämnar hinnor utan volym i skarvarna (fel `genus`).
- Test: `test_the_thicker_wall_behind_the_strip_has_a_clean_edge` (faller på den gamla versionen).

## Burk med textremsa: mindre burkar, ned till 36 × 24 mm — 2026-12-26 (Björn)

- Bara användarskriptet `burk_med_remsa.py` (backup `.bak-storre`). Minsta diameter 45 → 36 mm och minsta höjd 30 → 24 mm. Remsan 37 × 13,7 mm får plats i den minsta burken. Ny snabbknapp *Liten kryddburk* (38 × 26 mm).
- `low` (minsta avstånd från spåret till burkens botten och skuldra) är 4 mm i stället för 7. *Fönstret upp/ned* når därför 3 mm längre även på stora burkar.
- **Orsak till att locket tog i burken** (Facetterad och Lantlig): den släta plattan runt fönstret nådde upp förbi skuldran på en låg burk. Den skärs nu mot burkens släta ytterform.
- Test: alla sju stilar i 38 × 26 och 36 × 24 mm, och `test_the_smallest_jar_has_no_thin_wall_and_its_lid_turns`. Inte provutskriven.

## Burk med textremsa: nagelspåret borttaget — 2026-12-26 (Björn)

- Bara användarskriptet `burk_med_remsa.py` (backup `.bak-nagelspar`). Urtaget under remsan behövdes inte. Valet *Nagelspår* är borta och standard är *Ingen hjälp*; *Hål från insidan* finns kvar. Sparade värden med *Nagelspår* blir standardvalet.
- Remsan, spåret och gängan har samma mått som förut.
- Test: `test_there_is_no_recess_under_the_strip`.

## Burk med textremsa: locket gick inte att skruva på — 2026-12-26 (rapport 20261226-191035)

- Bara användarskriptet `burk_med_remsa.py` (backup `.bak-ganga`), ingen appkod.
- **Orsak**: lockets spår var burkens gänga plus spel, med samma uttoning i ändarna. Spåren tog alltså slut innan de nådde mynningen, och burkens tänder gick i plast (upp till 48 mm³ överlapp på vägen ned i rapportens burk). Stängt var överlappet 0, så testet märkte inget.
- **Lösning**: lockets spår går i fullt djup ut genom mynningen (`_thread(slack=)`). Gängan har tre ingångar (*Gängans ingångar*), så att locket hittar den inom ett tredjedels varv och bärs på tre sidor. Burkens tänder når full höjd snabbare.
- *En* ingång ger ett lock som passar burkar som redan är utskrivna (kontrollerat mot det gamla skriptets burk i rapportens mått).
- **Lärdom**: prova en gänga hela vägen: lyft locket `up`, vrid `360 * up / stigning` och mät överlappet.
- Test: `test_the_lid_screws_on_all_the_way`. Inte provutskriven.

## Burk med textremsa: tunnare gods och inga streck bakom remsan — 2026-12-26 (rapport 20261226-130637)

- Bara användarskriptet `burk_med_remsa.py` (backup `.bak-urgropt`), ingen appkod. Rapportens burk: 12 975 → 10 261 mm³ (−21 %).
- **Streck**: spårets tre svep hade olika facetter på samma bakvägg. Det gav smala flisor, och appen ritade tangentlinjer runt dem. `sector` sveper nu alltid lika långt med `SWEEP` facetter och kapar sedan.
- **Gods**: insidans hörn följer fotens rundning (förut en fas, 4,5 mm tjockt vid 1,2 mm vägg). Förtjockningen bakom remsan slutar `POCKET_EDGE` 0,6 mm utanför spåret (förut 3,2) och går bara längre ned när nagelspåret finns. Botten är vägg + 0,4 mm, 1,6–2,4 mm.
- Remsan, spåret, gängan och locket har samma mått som förut. Fasen under förtjockningen lutar 1,08, eftersom facetterna annars hamnar strax under 45°.
- **Lärdom**: strecken syns i `RenderMesh.tangent_lines()`, inte i `sharp_lines`.
- Test: `tests/test_jar_with_strip_script.py`. Inte provutskriven.

## Burk med lock och textremsa — 2026-12-26 (rapport 20261226-123938)

- Nytt fristående användarskript `~/.config/omacad/scripts/burk_med_remsa.py` (`FAMILY = "jar"`), ingen appkod. Sju stilar: Japandi, Japandi räfflad, Minimal, Art déco, Wabi-sabi, Lantlig, Facetterad.
- Remsan är 37,0 × 17,32 × 0,6 mm: servettringens remsa med Björns sparade mått (höjd 24, vägg 1,6, remsa 0,6), inte skriptets standardvärden. Testet jämför remsorna från båda skripten. Motiv- och textkoden är en kopia, så ändra den i båda.
- En stil är en rad i `_style`: fot, mönster (djup som funktion av vinkel och höjd) för burk och lock, lockets kant och ovansida, färger. Fönstret ligger i burkens yta, på en slät platta där stilen har mönster. Väggen är tjockare på insidan bakom spåret (`POCKET_BACK`).
- Remsan byts med ett nagelspår under den, så att burken är tät. *Hål från insidan* finns som val.
- *Kryddhål i locket* (Björn): antal, diameter och spridning. Hålen hålls innanför halsen och minst 1,3 mm isär.
- **Fällor**: ett gängspår som förstoras lika mycket åt alla håll får flankerna 39° i stället för 45°. Mönster ovanpå en 45°-rundning lutar för mycket, så `_skin` fryser mönstret där profilen inte är lodrät. `genus() == 0` visar om nagelspåret går igenom väggen.
- **Ej rättat**: `_find_svg` och `_svg` försvann ur `servettring_namnspar.py` den 24 december (finns i `.bak-enkla`), så *Egen SVG* kraschar där.
- Test: `tests/test_jar_with_strip_script.py`. Inte provutskriven.

## Rundning intill en rund vägg lämnade flisor (0.9.9.80.322, 2026-12-25, rapport 20261225-165859)

- **Orsak**: `CadKernel.edge_round_tool` räknar med två plana ytor. Där ett rakt snitt möter ett runt hål hamnade tangentpunkten bredvid väggen (0,3 mm vid R7,5 och radie 2), och en flisa av det gamla hörnet blev kvar. Inåtgående hörn hade redan `_circular_neighbor_tool`.
- **Lösning**: `model/curved_wall_round.py` (`curved_wall_tool`) tar kroppens eget snitt mitt på kanten: det kulan inte når (krymp och väx med radien) skärs bort. Gäller cirklar, bågar och splines, även Chamfer, där måtten mäts rakt från hörnet till väggen. Är båda ytorna plana, eller får rundningen inte plats, används det gamla verktyget.
- Bara nätkroppar. Exakta kroppar rundas av OpenCascade; rapportens kropp hade tappat sin exakta form (`NotManifold`), och det är inte rättat.
- Test: `tests/test_fillet_curved_wall.py`.

## By-ljuslykta: Dörr syns även på stadsporten — 2026-12-25 (Björn)

- Bara användarskriptet `by_ljuslykta_hus.py` (backup `.bak-dorr`), ingen appkod.
- **Orsak**: knappen *Dörr* doldes på stadsporten, för där gjorde den ingen skillnad. Det såg ut som att dörrarna hade försvunnit.
- **Lösning**: knappen visas alltid. En dörr på en stadsport gör den till ett vanligt hus, och *Typ* och *Dörr* följer varandra åt båda hållen (`follows` i `_resolve_step_by_step`).
- **Appen (0.9.9.80.321)**: bildknapparna kapades när valets namn blev två rader. `PictureChoice` håller nu plats för det längsta namnet.
- Test: `test_a_door_on_a_town_gate_makes_it_an_ordinary_house`, `test_a_long_name_does_not_cut_the_pictures`.

## Skriptets rad och rutor ur vägen för modellen (0.9.9.80.321, 2026-12-25, Björn)

- **Önskemål**: hjälprutorna till skripten låg för nära modellen och i vägen. Raden svävade 22 px ovanför förhandsvisningen, och på en stor modell hamnade den mitt på den.
- **Lösning**: raden ligger fast längst ned i vyn, ovanför Orbit/Pan/Fit (`BOTTOM_PX`), och följer inte längre kameran (`ScriptOverlay.keep_in_place`, förut `follow_camera`). En dels ruta öppnas i nedre hörnet på den sida som är längst från modellen; övriga rutor och listor öppnas uppåt från sin knapp.
- `ctx.toolbar(at=)` flyttar inte raden längre, utan säger bara vad rutorna ska hålla sig undan från.
- Test: `tests/test_script_overlay_ui.py`.

## Bildknapparna tog inte emot riktiga klick (0.9.9.80.320, 2026-12-25, rapport 20261225-130549)

- **Orsak**: en `QToolButton` tar inte fokus vid klick. Fokus gick till 3D-vyn under, `_focus_moved` stängde rutan redan när musknappen trycktes ned, och släppet valde ingenting.
- **Lösning**: `ValuePopup` stängs av ett musklick utanför sig (händelsefilter på hela appen), inte av att fokus flyttas. Knappen som öppnade rutan undantas, annars öppnas den igen av samma klick. Enter och Esc gäller bara inne i rutan, så en öppen rullista behåller sina tangenter.
- **Lärdom**: `button.click()` i ett test hoppar över fokus. Klicka via fönstret (`QTest.mousePress(win.windowHandle(), …)`), och vänta tills raden står still: den flyttas strax efter att panelen öppnats.
- "Attempt to retrieve context when no valid context" under xvfb: kör med `QT_XCB_GL_INTEGRATION=xcb_egl PYOPENGL_PLATFORM=egl`.
- Test: `tests/test_script_overlay_ui.py`.

## Vyn vrids till huset man ändrar (0.9.9.80.319, 2026-12-25, Björn)

- **Orsak**: knapparna i by-ljuslyktan verkade fortfarande döda. Kameran stod still medan husen går runt ringen, så från ungefär hus 5 ändrades fasaden på baksidan. Med Björns värden syntes 8 av 15 klick på hus 5 och 3 av 17 på hus 8.
- **Lösning**: `ctx.view_from(riktning)` och `ctx.part(..., view_from=)`. `ScriptOverlay` vrider vyn (`viewport.turn_to`) när sidan byts, till exempel nästa hus, och när en del öppnas. Har man vridit själv ligger vyn kvar medan värden ändras. Mindre än 30° fel lämnas i fred.
- Skripten (backup `.bak-vridvy`): *Gavel* visas från gaveln och *Detaljer* lite från sidan. I servettringens monterade läge är *Fingerhål* och *Grepp* borta ur raden, för de sitter bakom remsan. De finns kvar i panelen.
- **Lärdom**: att volymen ändras räcker inte. Mät skillnaden i bilden (`grabFramebuffer`) med riktiga klick, sparade värden och appens egen kamera, och för hus runt hela ringen.

## Knappar som inte gjorde något (0.9.9.80.318, 2026-12-25, Björn)

- **Orsak**: varje hus visade alla knappar. En stadsport har ingen dörr eller skylt, ett landmärke har eget tak och torn, tornets trappa kräver ett torn, och *Bred butiksruta* får inte plats bredvid en dörr.
- **Lösning**: `ctx.part(namn, parametrar, without={parameter: [val]})`. Skriptet skickar bara det som gör skillnad nu; valet som är gjort visas alltid. Ändras det medan rutan är öppen byggs den om på samma plats (`ScriptOverlay._refill_part`).
- `by_ljuslykta_hus.py` (backup `.bak-verkan`): `_parts_that_matter` håller reglerna. Ny knapp *Typ* (specialroll och stil). Servettringen: textrader, motivets plats, motivfärger och kanternas höjd visas bara när de används.
- **Rättat på köpet**: första ändringen på ett hus avrundade bredden till hela procent, så alla hus flyttades lite, och krönhus bytte höjd.
- **Så hittas döda knappar**: jämför volymen för varje val mot huset *sparat utan ändring*, inte mot byns förslag; annars döljer sparandets egna ändringar dem. Test: `test_every_button_shown_for_a_house_changes_it`.

## Bildknappar för skriptens delar och val (0.9.9.80.317, 2026-12-25, Björn)

- **Önskemål**: enklare knappar med bilder i stället för punkterna på modellen. `ctx.spot` är borttagen och ersatt av `ctx.part(namn, parametrar)`: en bildknapp per del i raden ovanför förhandsvisningen.
- `PICTURES` i skriptet ger bilderna: SVG-streck i en ruta 24 × 24 eller en färg `#rrggbb`. Nyckeln är delens namn, en ja/nej-parameter eller ett val med en bild per alternativ; en tupel delar bilder mellan flera val. Kontrolleras i `loader.parse_pictures`.
- `ui/script_pictures.py` (`PictureChoice`) är raden med bilder; det valda namnet, eller det under musen, står ovanför. Rutan läggs vid den sida av vyn där det är längst till modellen, så att den skymmer så lite som möjligt.
- Ordning i raden: steget med pilar, delarna, resten. Det sista faller bort först när det blir trångt.
- `by_ljuslykta_hus.py` och `servettring_namnspar.py` har bilder (backup `.bak-bildknappar`). Samma modeller som förut.
- Test: `tests/test_script_overlay_ui.py`, `tests/test_village_lantern_script.py`, `tests/test_napkin_ring_script.py`.

## By-ljuslykta: spröjs som inte syntes — 2026-12-25 (Björn)

- Bara användarskriptet `by_ljuslykta_hus.py` (backup `.bak-sprojs`), ingen appkod.
- **Orsak**: 1) byns *Genombrutna (öppna hål)* stängde av spröjsen även på hus med eget val, utan att säga det. 2) Y-spröjsens armar hade hörnen längs armen i stället för tvärs över, så bara stolpen blev kvar. 3) Panelen visade bottenvåningens sort även när övervåningen hade en annan, så att välja den gjorde inget.
- **Lösning**: spröjs avgörs per hus (`primary_mull`/`upper_mull`, `"none"` = öppet). Nya val i *Hus: Spröjs*: *Blandat (byns förslag)* och *Inget (öppna hål)*. Husets val sparas bara när det skiljer sig från byns. I reliefläget säger panelen varför spröjsen inte syns.
- `_window_mullions(shape=)` klipper spröjsen strax innanför karmen. Förut stack diagonalernas ändar ut utanför den.
- Breda skyltfönster på bottenvåningen har fortfarande sin egen fasta spröjs.
- Test: `tests/test_village_lantern_script.py`.

## Punkter i servettringen med namnspår (0.9.9.80.316, 2026-12-25, Björn)

- `servettring_namnspar.py` (backup `.bak-punkter`): punkter för namn och text, motiv, remsan, ram och spår, lister och kanter samt ringen. De sitter på den monterade ringen, i *Bara ringen* på ringen och i *Bara remsor* på remsan med texten uppåt. Bara i förhandsvisningen, så SCAD-filen berörs inte.
- **Appen**: rutan som en punkt öppnar läggs utanför alla synliga punkter (`BESIDE_PX`). Förut låg den tätt intill punkten och täckte namnet medan man skrev.
- Kontroll: samma delar och volymer som förut i fem lägen. Test: `tests/test_napkin_ring_script.py` (punkterna ligger på ytan), `tests/test_script_overlay_ui.py`.

## Punkter på skriptets modell, och sidofönster som inte fanns (0.9.9.80.315, 2026-12-25, Björn)

- `ctx.spot(namn, punkt, parametrar, normal=)` (variant C ur rapport 20261225-101430): en punkt på varje del öppnar just den delens inställningar. `ScriptOverlay.draw_spots` ritar dem, och en punkt vars `normal` pekar bort från kameran visas inte. `ValuePopup` tar nu flera fält och ligger kvar medan man ändrar.
- **Sidofönstren i by-ljuslyktan**: förhandsvisningen i stegläget skar fönster i varje gavel som råkade vara fri, även när nästa hus skulle täcka den. Nu finns de bara på halvmånens två ändhus, som i den färdiga lyktan, och *Hus: Sidofönster* stänger av dem per hus.
- Skriptet (backup `.bak-punkter`) har punkter på tak, torn, fönster, burspråk, fasad, dörr och sidofönster. Run ger samma modell som förut (jämfört för hel ring och två halvmånar).
- **Fälla**: listan i en `QComboBox` är ett eget fönster, så `isAncestorOf` säger nej. `_focus_moved` går därför via `parentWidget`.
- Test: `tests/test_script_overlay_ui.py`, `tests/test_village_lantern_script.py`.

## Skriptens inställningar vid modellen (0.9.9.80.314, 2026-12-25, rapport 20261225-101430)

- Björn valde variant A + B av fyra skisser: en rad ovanför förhandsvisningen och mått på modellen. Punkter på delarna (variant C) kan byggas senare ovanpå A.
- `ui/script_overlay.py` (`ScriptOverlay`, en `ContextBar`) finns så länge skriptpanelen är öppen (`viewport.script_overlay`). Panelens fält är sanningen: allt går via `ScriptParamsDialog.edit_value`, som även klarar fält som inte visas i panelen.
- Skriptet väljer med `QUICK` (utan `QUICK`: de fem första i Easy), `ctx.toolbar(names, at=)` och `ctx.dimension(namn, start, slut, center=, also=)`. Måtten är vanliga `ModelDimension` med `feature_id` "script" och ritas av samma kod som kropparnas mått.
- Raden flyttas från `draw_model_dimensions` (`follow_camera`) med en nolltimer, aldrig mitt i ritningen. Den står still medan ett värde ställs in. Knappar som inte ryms mellan panelerna utelämnas från slutet.
- `ValuePopup` tar `ShortcutOverride` för Esc, annars stänger fönstrets genväg hela skriptet.
- `by_ljuslykta_hus.py` (backup `.bak-rad`): raden visar husets inställningar i stegläget, annars byns. ◀ ▶ i *Hela byn* byter till stegläget. Run ger samma modell som förut.
- **Fälla**: `w.grab()` tar inte med det som ritas ovanpå 3D-vyn (mått, vykub). Använd `viewport.grabFramebuffer()`.
- Test: `tests/test_script_overlay_ui.py`.

## By-ljuslykta: knapp som slumpar en ny by — 2026-12-25 (rapport 20261225-100850)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-slump`), ingen appkod.
- **Önskemål**: en slumpknapp där man bara ställer tema, lägsta och högsta hus.
- **Lösning**: snabbknappen *Slumpa en ny by* sätter `step_action`. `_roll_village` drar nya värden, skriver dem i panelens fält med `ctx.adjust` och nollställer åtgärden, så Run bygger just den by som visades. Tema och de två höjderna ligger överst i panelen. Ljusets mått, väggar, fönstertyp, bågvinkel och färg rörs inte.
- Det temat bestämmer står kvar på "efter stil" (`_random_village`), så byn håller sig till temat även om det byts efteråt.
- Nya parametrar: `height_pattern`, `width_variation`, `depth_variation`. Med standardvärdena blir byn som förut.
- *Förra byn* går tillbaka upp till tio steg, även till egna hus. Historiken ligger i `houses_state`. Övriga snabbknappar tömmer den.
- **Ändrat**: när `min_height` är satt blir lägsta och högsta hus exakt de angivna höjderna. Förut kunde landmärket bli 4 % högre och porthuset flytta den lägsta höjden.
- **Fälla**: `PRESETS` läses med `literal_eval`, så `**konstant` går inte.
- Test: `tests/test_village_lantern_script.py`.

## Skiss-fillet säger vilken radie som ryms (0.9.9.80.313, 2026-12-25, rapport 20261225-093959)

- **Orsak**: radierutan började med den senast använda radien (30,9 mm). I hacket ryms drygt 28 mm, så ingen båge ritades och inget förklarade varför.
- **Lösning**: `sketch_extend.largest_radius(fits, wanted)` halverar sig fram till största radien, avrundad nedåt till hundradelar. Rutan börjar där, och `limit` i `_fillet_apply_picked` räknar bara när en radie inte ryms (sparas per urval av hörn). Med flera hörn gäller den radie som ryms i alla.
- `prompt_dimension_value` lägger rutans text i `value_prompt.label`, så att ett verktyg kan ändra den medan rutan är öppen.
- Test: `tests/test_sketch_fillet_round.py`.

## Scale för kroppar (0.9.9.80.312, 2026-12-25)

- `ScaleFeature` (`features/transform.py`), `Document.scale_body`, `ui/dialogs/scale_dlg.py`. Steget sparar bara faktorer. En faktor som kommer ur ett skrivet mått hålls exakt i dialogen (`_exact`), för fältet visar fyra decimaler.
- `placement_after` räknar med Scale, så matrisen är inte längre alltid stel. Den som bygger ett skissplan av den måste normera axlarna (se `PatternFeature._source_plane`).
- Måtten på modellen (`model_dimensions._live_steps`) visar inte steg före en Scale: deras värden är inte längre modellens storlek.
- Pattern av steg före en Scale: `_scaled_since` tar med Move och Scale däremellan. Utan Scale är allt som förut.
- Exakta kroppar: lika skala åt alla håll går via `gp_Trsf` och behåller cylindrar och plan. Olika skala gör ytorna till B-splines.

## Skiss-fillet mellan linje och cirkel/ellips (0.9.9.80.309, 2026-12-25, rapport 20261225-090903)

- **Orsak**: Fillet kände bara till hörn mellan ändar på linjer och bågar samt korsningar mellan två linjer. Där en linje möter en ellips eller cirkel fanns inget att klicka på.
- **Lösning**: `model/sketch_fillet_round.py`. Kurvan delas aldrig, bara linjen kortas. Bågens mittpunkt söks längs kurvan, eftersom en ellips inte har någon enkel parallellkurva. `line_crossings` ger även (punkt, linje, kurva), och `turn` i `fillet_info` (+1 moturs, −1 medurs) säger åt vilket håll bågen går; `end_b` är då `None`.
- Lösaren räknar med det skarpa hörnet precis som för två linjer (`_sharp_corners` med `line_b` `None`), så relationen "på cirkeln" kan ligga kvar.
- Finns det ett hack utanför formerna på bara ena sidan (`open_side`) gäller alltid det. Annars gäller sidan där musen är.
- **Rättat i 0.9.9.80.311 (rapport 20261225-093400)**: hacket gällde förut bara inom 6 px från punkten, så ett klick strax under linjen rundade den fyllda sidan. `crossing_signs` jämförde dessutom vinklar; nu delas musens läge upp längs de två riktningarna, vilket stämmer även för sneda korsningar.
- **Fälla**: `solve_profiles` lägger in linjeändar i kurvans kordor. För en fillet-båge får bara ändpunkterna läggas in, annars blir det flisor vid tangentpunkten. `open_ends` mäter nu också mot den verkliga kurvan.
- De orange punkterna i skissen är draghandtag för lösa ändar (`_free_endpoints`), inte gapmarkeringar. En fillet-båge får inga (0.9.9.80.310).
- Cirkel mot cirkel, och en linje mitt på en båge, stöds inte. Test: `tests/test_sketch_fillet_round.py`.

## Varianter (0.9.9.80.308, 2026-12-25)

- `model/variants.py`: varje rad har värden för samma parametrar. Vilken variant som är aktiv sparas inte, utan syns på parametrarnas värden (`active_variant`). Annars kunde namnet och modellen säga olika saker.
- En parameter som varianterna använder kan inte tas bort eller byta namn i Change Parameters; den måste först tas ut ur tabellen.
- Exporten bygger en kopia av dokumentet per variant (`build_variant`) med full kurvkvalitet. `expr.set_variables` är gemensam för hela programmet, så värdena läggs tillbaka efteråt.
- Ett steg eller mått som slutar fungera i en variant stoppar just den filen. Fel som redan fanns i modellen räknas inte.
- Filen får nyckeln `variants` bara när det finns varianter. Save Set/Load Set i Change Parameters finns kvar för att flytta värden mellan projekt.

## Mått direkt på modellen (0.9.9.80.307, 2026-12-25)

- `model/model_dimensions.py` avgör vilket steg som visas och var måttet ligger. En vald yta jämförs med hålens och extruderingarnas geometri, sista steget först. Annars visas steget som kroppen började med. Senare Move-steg räknas in via `placement_after`.
- Varje mått har flera möjliga lägen, till exempel fyra kanter för höjden, och `clearest` väljer efter kameran.
- Skissens mått ritas med samma kod som i skissläget: `draw_sketch_dimensions(painter, skiss, plan)`.
- Värdet skrivs när musknappen släpps. Annars skulle släppet räknas som ett klick på kroppen och ändra markeringen.
- De gamla yttermåtten (`body_dims.py`) finns kvar, men hoppar över storlekar som redan visas (`model_sizes`).
- Ett värde som inte ändrats sparas inte, för rutan visar två decimaler och skulle annars avrunda 8,12345.

## Skrivarens byggplatta (0.9.9.80.306, 2026-12-25)

- `model/build_plate.py` räknar: `placement` (rakt, vridet 90°, på snedden, får inte plats), plattans läge och `suggest_cut`. Varje kropp bedöms för sig, efter sin låda och så som den står. Liggande prövas inte.
- Skrivarens storlek finns på ett ställe: `print_check["bed"]` i inställningarna. Byggplattan, View > Printer och Print Check läser samma värde.
- `print_tools.split_to_fit` skapar ett plan innan Split Body öppnas. Avbryt tar bort planet och dess ångra-post, OK slår ihop posterna till en (`Document.merge_undo`).
- Snittet väljs i den riktning på plattan som kräver minst antal snitt. Kortast överskott räckte inte: 240 × 260 mm på 250 × 210 gav då ett snitt som inte hjälpte.

## Lugnare paneler (0.9.9.80.305, 2026-12-25)

- `dialogs.base.show_fields(form, fält, visa)` döljer fält med etikett. Dockningen flyttar fälten till reglage- och parrutor, och sedan hittar formuläret inte etiketten. Därför måste funktionen anropas en gång i dialogens `__init__`; fältet minns då sin etikett.
- Trädet: stegets mått ligger i `HINT_ROLE` och ritas av `HistoryDelegate.paint`. Radens text är fortfarande bara namnet, så att namnbyte fungerar. Texten kommer från tidslinjens tips (`FeatureNodeWidget._describe`).
- `model/print_estimate.py`: skal 0,85 mm + 15 % fyllning, PLA. En grov uppskattning, inte jämförd med slicern.
- ✓-knappen ritas i `paintEvent`: stilmallen fyllde hörnen utanför cirkeln ovanpå 3D-vyn.

## Split Body med tappar och laxstjärt (0.9.9.80.304, 2026-12-24)

- `model/split_joint.py`: `plan` väljer platserna en gång, ur hela kroppen, och `halves` skär med dem. Planen sparas i `SplitBodyFeature.joint`, eftersom halvorna har var sin kopia av historiken och annars kunde få tapparna på olika ställen.
- Laxstjärten är hela kroppen ∩ ett prisma, så den följer modellens utsida. Får fogen inte plats, eller lossnar en bit, blir det `NoRoom` med en förklaring.
- `SplitPinsFeature` (`split_pins`) är de lösa tapparna och läser sina värden ur delningssteget. `Document._match_other_half` håller båda halvorna och tapparna lika när steget redigeras.
- Tappar kräver 1,6 mm material runt hålet (`WALL`). Tunna skal: läppkant eller laxstjärt.

## Snabbare testsvit (2026-12-24, ingen appkod)

- **Orsak 1**: Manifold startar en tråd per kärna, så 12 xdist-processer blev ca 200 trådar. `conftest.cores_of_worker` ger varje testprocess egna kärnor (minst två). Tester på 8 s tog förut 2 minuter i sviten.
- **Orsak 2**: fönster från färdiga testfiler levde kvar och fick ny stil vid varje temabyte. `close_windows_of_the_file` tar bort dem efter varje fil.
- Krukans fixturer laddar med `marker_index` i stället för att bygga allt och backa. `test_sketch_keys_ui` väntar på att fönstret blir aktivt innan en menytangent trycks.
- Samma tester och samma kontroller. Summan av delarna gick från 977 till 729 s, med 8 processer i stället för 12.

## Ramval i 3D och ångra-historik (0.9.9.80.303, 2026-12-24)

- `viewport/box_select_mixin.py`: vänsterdrag är fortfarande rotation, så rutan ritas med Ctrl+drag eller efter `B`. Den använder skissens `_rubber`; utan öppen skiss avslutas den i `_box_release`, och en ruta som inte flyttats är ett vanligt klick.
- "Syns" provas med strålar mot punkter på kanten eller ytan (`_in_plain_sight`). För ytor tas punkter nära trianglarnas hörn: av ett djupt hål syns bara väggen vid kanten.
- `similar.pieces_only` tar bort konturer vars linjer och bågar också är egna kanter. Använd den överallt där kanter räknas.
- `Document.go_to_undo_step`: flera dokumentsteg i rad tas med en enda `restore`. Skissteg sparar bara skissen och måste tas ett i taget. Testet jämför varje hopp med steg för steg.

## Kommandosök, Isolera, Välj annat (0.9.9.80.302, 2026-12-24)

- `ui/command_search.py` använder samma sökning som F1 (`help_topics.search`). Kommandon som bara finns i en meny får också hjälpämnen (`commands.EDIT_MENU`, `VIEW_MENU`).
- `ribbon.recent_commands` fylls i `_emit_command`. `commands.NOT_REPEATED` är det som `.` hoppar över.
- `viewport/view_tools_mixin.py`: Isolera sparar id:n på de bleka kropparna i vyn och sätter `Body.ghost` efter varje dokumentändring (`sync_ghosts`), eftersom en ombyggd kropp är ett nytt objekt. `ghost` är inget fält och sparas aldrig. `pickable` tar hänsyn till det.

## Utskriftshål och Markera liknande (0.9.9.80.301, 2026-12-24)

- `model/print_holes.py`: måtten för M2–M5. Filen sparar bara måtten; `recognise` känner igen skruven när hålet öppnas igen.
- Droppform (`HoleFeature.teardrop`) gäller bara hål vars axel ligger mindre än 45° från byggplattan. Borren byggs av konvexa delar som alla når ända upp (`drop_pieces`). Exakta kroppar kräver att delarna slås ihop före snittet: överlappande solider i samma compound gav fel volym.
- `model/similar.py`: reglerna. `pocket_faces` går över trianglarna och stannar vid utåtgående hörn. Använd inte `trimesh.graph.connected_component_labels`: den kräver scipy, som inte följer med appen.

## Zoom mot markören, åtgärdsrad och Press Pull (0.9.9.80.300, 2026-12-24)

- `viewport/navigation_mixin.py`: `zoom_at` flyttar först vyns djup till punkten under markören (bilden är densamma), annars tar zoomen stopp vid `MIN_DISTANCE` framför en yta långt bort. `begin_orbit`/`orbit_by` räknar från läget när draget började, så inget glider iväg.
- `viewport/solid_selection_mixin.py`: vad ett klick utan verktyg väljer (`idle_pick`). Hovringen använder samma funktion. Kanten vinner bara inom 4 px; 8 px störde ythovringen (0.9.9.80.155).
- `ui/context_bar.py` är gemensam bas för skissens rad och `solid_context_bar.py`. Knapparna står i `commands.SELECTION_BAR`: lägg bara dit verktyg som verkligen tar emot det valda.
- `inspector.tool_changed` talar om när en verktygspanel öppnas eller stängs.

## Tydligare skissläge (0.9.9.80.299, 2026-12-24)

- `model/sketch_relations.py`: relationerna en snäppning ger (ORIGIN, ON_U_AXIS, ON_V_AXIS, CENTERED är nya typer) och vilka relationer som passar ett urval (`selection_relations`, `fitting_relations`). Menyn, raden vid markeringen och tangenterna frågar alla där.
- `model/sketch_autoconstrain.py`: `plan` provar en relation eller ett mått i taget och behåller det som tar bort frihet utan att flytta något. Skissen lämnas orörd; `Document.apply_suggestions` lägger till som ett ångra-steg.
- `model/sketch_motion.py`: `free_directions` skakar allt löst och ser vart punkterna får gå. Att knuffa EN punkt räcker inte: lösaren slår ihop sammanfallande punkter och knuffen försvinner. Dubblerade mått måste bort i provet, annars lyckas nästan inget försök. `let_go` släpper bara det som hindrar en flytt.
- Vänta med att lita på färger i skissen: ytans kontur ritades ovanpå linjerna, så varken "lös" eller "klar" syntes på slutna figurer.
- Mitt i ett arbete körs Björns Omacad från huvudmappen. Större ändringar görs därför i ett eget git-worktree.

## Servettring: enkla teman, munstycke 0,4 och SCAD-filen — 2026-12-24 (användarskript, ingen appkod)

- Nya teman **Stjärnor, Hjärtan, Linjer** (en motivfärg, tre färger per remsa) i `servettring_fyra_teman.py` (val *Remsor*) och `servettring_namnspar.py` (val *Motiv*).
- **Munstycke 0,4**: `LINE = 0.5` (remsans framsida är första lagret), `_bolder` breddar smala bokstavsstreck, smala rester av färg 1 intill färg 2 får färg 2. Fyrverkeri, serpentin, granris och vimpelsnöre är omritade.
- Samma nyheter i MakerWorld-filen `~/Projects/servettring/`: mallen har även *All four themes / All simple themes* och *Four shared colours*. Ändra skripten eller mallen, kör `make_servettring_scad.py` och sedan `jamfor_scad.py` (23 fall, största skillnad 1,6 % av delens volym).

## Snabbare förhandsvisning av skript — 2026-12-24 (0.9.9.80.298)

- **Orsak till väntan**: `preview_run` slog ihop alla kroppar till en solid två gånger bara för att visas (1,2 s + 0,4 s vid 500 000 trianglar), och varje `ctx.solid` gick via listor, ombyggd Manifold och `object_history.sync`.
- **Lösning**: med `preview=True` lägger `ctx.solid` in solidens egen form (`Document.add_preview_solid`), och `ctx.group`/namn rör inte webbläsarträdet. `res.colored` har en rad per kropp (sorterad på färg), och `set_preview(colored=...)` läser aldrig den hopslagna soliden.
- Skript kan själva förenkla med `getattr(ctx, "preview", False)`. `servettring_fyra_teman.py` ritar då ringens rundningar grövre; den färdiga körningen är oförändrad. Dess böjda remsor byggs nu med numpy/shapely i stället för Python-slingor (samma volym, yta och mått).
- Mätt på servettskriptet (skript + nät): 4,5 → 1,5 s för ett namn, 13,3 → 3,2 s för tre, 0,4 s med bara en sorts remsa (nytt val **Remsor**). Övriga 42 skript ger samma former som före.

## Färger i 3MF — 2026-12-24 (0.9.9.80.297, Björn)

- Har någon kropp färg skrivs färgerna som `basematerials` med `pid`/`pindex` per mesh. Bambu Studio 2.9 öppnar då sin färgmatchning ("Complete All" lägger till saknade filament) och varje del får ett helt filament.
- **Aldrig både färger och `model_settings.config`.** Med den filen räknar Bambu Studio 3MF:en som ett sparat projekt (`is_bbs_project_3mf`), tar bort platsnumren, hoppar över färgrutan och lägger allt på filament 1. Provat i 2.9.2.65.
- Platslistan finns kvar som eget filformat i sparrutan (`slots=True`): OrcaSlicer 2.5.4 läser bara den. Open in Slicer väljer rätt. Utan färger i modellen skrivs filen som förut.
- Pris: i färgläget får delarna objektets namn plus nummer (`Malou – Jul_2`), eftersom Bambu Studio bara läser delnamn ur platslistan. Därför har remsan i `servettring_fyra_teman.py` ingen färg i sitt eget namn.
- Prova slicern utan att störa skrivbordet: xvfb + `unshare -rn` + `dbus-run-session` + eget HOME med kopierad `system`-mapp och en `BambuStudio.conf` utan inloggning.

## Servettring: fyra teman per namn — 2026-12-24 (Björn)

- Nytt användarskript `servettring_fyra_teman.py`, ingen appkod. Bygger på en kopia av `servettring_namnspar.py`: ring, spår och remsans kontur är oförändrade, så ändras passformen i det ena ska det andra ändras likadant (testet jämför dem).
- Varje namn får fyra remsor (Jul, Nyår, Fest, Kalas). `DESIGNS` ger varje tema en egen ordning av samma fyra färger (botten, text, motiv 1, motiv 2). Färg 1 är ringens guld, så allt ryms i fyra filamentplatser.
- Färgens namn står i delarnas namn, t.ex. `Malou – Jul text (Röd)` (Björns önskemål). I slicern syns de bara med filformatet med platsnummer.
- Standard: höjd 24, vägg 1,6, remsa 0,6 mm (Björns senaste mått) och 2 lager text, för ljust på mörk botten.
- Kontroll: 1–6 namn, med hälsning, utan namn och med andra mått; ingen överlappning, fyra filament i 3MF. Inte provutskrivet. Test: `test_napkin_four_themes_script.py`.

## Print Check, Open in Slicer, Timeline Video, X-Ray, DXF och CI-hängningen — 2026-12-24 (0.9.9.80.296, Björn)

- Björn bad om populära funktioner från nya CAD-program. Källor: Shapr3D 2026 (Slicer export, X-Ray), OwlCAD (print checks, DXF). Fusions "Find Under Constrained" fanns redan (*Find movable elements…*).
- **CI-hängningen** (körning 51549383691): `test_current_view_icon_follows_camera` behöver GL, men kördes offscreen. `capture_icon` misslyckades och `QMessageBox.warning` väntade för evigt. Testet körs nu i CI:s xvfb-steg, jobbet har `timeout-minutes: 45`, och `conftest.no_unanswered_message_box` gör en oväntad `QMessageBox.warning/critical/information/question` till ett testfel. Ett nytt test som behöver GL: hoppa över offscreen eller lägg det i xvfb-steget.
- `model/print_check.py`: ren modellkod (`check_bodies` → `Issue`). Väggtjocklek = `Manifold.ray_cast` inåt från punkter på varje triangel; bara ytor inom ca 11° från parallella räknas som vägg (`OPPOSITE`), annars flaggas kilar och faser. Ett slutet hålrum är en del med negativ volym i `decompose()`, ingen lös bit. Varje kropp bedöms stående på sin egen lägsta punkt.
- `slicers.py`: på Linux går användarens `.desktop`-fil före programmet i PATH (Björns Bambu Studio behöver sina miljövariabler). 3MF-filen skrivs i `.state/data/slicer/`.
- `ui/timeline_video.py` ritar ur `doc.step_states` via `viewport.replay_bodies`; dokumentet och markören rörs inte. Nyss tillagda steg saknar tillstånd, då körs `recompute` först (som i `feature_edit`).
- Parallella `xvfb-run -a` kan få samma skärm och dela urklipp: ge varje körning ett eget nummer (`-n 111`).
- Tester: `test_print_check.py`, `test_slicers.py`, `test_dxf.py`, `test_print_tools_ui.py`, `test_timeline_video.py`.

## `document.py` uppdelad — 2026-12-24 (0.9.9.80.295, Björn)

- Grupperna Box in a Row, Star Brackets och skript flyttade oförändrade till `BoxRowMixin`, `StarBracketsMixin` och `ScriptGroupMixin`; `undoable` till `omacad/model/undo.py` så att mixinerna inte importerar `document.py` i cirkel. `document.py`: drygt 4 000 → 3 039 rader.
- `box_row_outer_height`/`box_row_inner_height` och `undoable` går fortfarande att importera från `omacad.model.document`.
- Kontroll: alla 202 metoder/funktioner jämförda som syntaxträd mot den gamla filen, golden utan skillnader.

## Servettring med namnspår: remsan infälld i väggen — 2026-12-24 (rapport 20261224-085235 och 20261224-085432)

- Användarskriptet `servettring_namnspar.py` (backup `.bak-infalld`), SCAD-mallen och generatorn, ingen appkod.
- **Orsak**: hela spåret låg utanpå väggen, så ram och lister stack ut spalt + ram (1,6 mm med 0,6 mm remsa) hur tjock väggen än var.
- **Lösning**: `sink` = vägg − `BACK` (0,8 mm, två linjer, alltid kvar bakom remsan), högst spaltens bredd. Ringens snitt är urtaget mellan fickornas bottnar (`section`), och listernas lutning fortsätter in till spårets botten. Utstick med 0,6 mm remsa: 1,2 mm vid 1,2 mm vägg och 0,8 mm vid 1,6 mm vägg (remsan i nivå med ringen). Ny snabbknapp *Infälld remsa* (vägg 1,6).
- Standardväggen är kvar på 0,9 mm i Omacad (infällt 0,1 mm) och 1,2 mm i SCAD-filen. Remsornas mått är oförändrade, så utskrivna remsor passar.
- `jamfor_scad.py` tar `0/3`, `1/3`, `2/3` för att köra delar samtidigt.
- Kontroll: 16 fall med 1 del per ring och 0 mm³ överlapp; enda överhänget är fingerhålets brygga. Ringen är lika i alla 19 fall mot OpenSCAD 2026.12.22. Panelregeln och `--check-script` OK. Inte provutskrivet. Test: `test_the_strip_is_sunk_into_the_wall`.

## Automatisk omstart tillbaka, `_edit_feature` uppdelad — 2026-12-24 (0.9.9.80.294, Björn)

- `app.py` startar `start_restart_watch` igen (togs bort i 4b4d952). `session.code_version` = hash för `omacad/` + `app.py`, så dagbokscommits inte startar om appen; `_busy_reason()` hindrar omstart mitt i ett verktyg.
- `omacad/ui/feature_edit.py`: 863 rader `if t == ...` blev en funktion per stegtyp i `EDITORS`; `can_edit` läser samma tabell. Grenarna är oförändrade (jämförda som syntaxträd).
- `TimelineBar.find_step` borttagen (oanvänd dubblett). Menyvalet Find in Timeline går via `MainWindow.find_in_timeline` och finns kvar.

## Servettring med namnspår: ramen lutar rakt ned mot ringen — 2026-12-24 (rapport 20261224-084435)

- Användarskriptet `servettring_namnspar.py` (backup `.bak-ramlutning`), SCAD-mallen och generatorn, ingen appkod.
- **Orsak**: ramens rundning mot ringen var fast 1 mm (`ROUND`). Med 4,6 mm breda sidor (Björns mått) stod resten kvar i full höjd som en klump utanför fickan.
- **Lösning**: `shoulder` rundar framsidan runt fickans yttre hörn med radien `lip`, så godset där är lika tjockt som ramen. Sedan går den rakt ned till väggen vid ramens ytterkant. `ROUND` är borttagen. På smala ramar (2,6 mm) finns ingen plats för lutningen och rundningen slutar rakt mot väggen.
- *Ramens sidor* har nu standard 4,6 mm (var 2,6), även i SCAD-filen, så att lutningen kommer med. Remsa, grepp och ficka är oförändrade, så utskrivna remsor passar.
- Kontroll: 16 fall mot OpenSCAD 2026.12.22, ringen lika i alla och högst 0,6 % skillnad i någon del. 0 mm³ överlapp mellan ring och remsa i tre rammått. `--check-script` OK. Inte provutskrivet. Test: `test_the_frame_slopes_straight_down_to_the_ring`.

## Servettring med namnspår: smalare, rundade ramsidor — 2026-12-24 (rapport 20261224-083407)

- Användarskriptet `servettring_namnspar.py` (backup `.bak-smalram`), SCAD-mallen och generatorn, ingen appkod.
- **Orsak**: ramens sidor var 3,2 mm breda med skarpa kanter. Grepp och spel bakom ramen kräver 1,8 mm; resten var fäste.
- **Lösning**: `POST` (fästet utanför fickan) 1,2 → 0,8 mm, så `bar` är 2,6 mm som standard. `height_at(u)` rundar sidorna: `ROUND` 1 mm ända in till väggen utåt, och `EASE` 0,25 mm mot fönstret (mer ger för tunn kant). Sidan byggs massiv och fickan skärs ur.
- Remsans längd, greppet och fickan är oförändrade, så remsor som redan är utskrivna passar.
- Kontroll: 20 fall med 1 del per ring, 0 mm³ överlapp och inget överhäng brantare än 45°. SCAD-ringen är lika i alla fall (OpenSCAD 2026.12.22). Panelregeln och `--check-script` OK. Inte provutskrivet. Test: `test_the_frame_sides_are_slim_and_rounded`.

## Servettring med namnspår: ramen följer listens rundning — 2026-12-24 (rapport 20261224-082438)

- Användarskriptet `servettring_namnspar.py` (backup `.bak-ramkant`) och SCAD-mallen, ingen appkod.
- **Orsak**: ramens sidor var ett rakt block ända upp till listens krön. De täckte listens rundning med en platt klack med hård kant.
- **Lösning**: framsidan (`cove`) följer listens kurva inåt och går lika mjukt ut igen, uppe och nere. Över listen ligger den 0,02 mm innanför ytan. `NECK` (0,25 mm) är minsta tjocklek mellan rundningens botten och fickan. Fasen mot fönstret (`mouth`) slutar i 45° vid fickans tak.
- `loft` klarar nu snitt som inte är konvexa (även i SCAD).
- Kontroll: 16 fall med 1 del per ring och 0 mm³ överlapp, inget överhäng brantare än 45°. SCAD-ringen är lika i alla 14 fall (OpenSCAD 2026.12.22). Inte provutskrivet. Test: `test_the_frame_follows_the_beads_rounding`.

## Städning och ny projektladdare — 2026-12-24 (0.9.9.80.293, Björn)

- Oanvända importer, variabler och nio oanropade funktioner borttagna. Kvar med flit: `start_restart_watch` och `TimelineBar.find_step` (anropas inte; oklart om de tappats av misstag) och skriptexemplens kopior.
- `Document._next_number(typ)` ger numret i standardnamn. `FacePlacementMixin`/`SmartParamsMixin` (`primitives_dlg.py`) ersätter kopierade metoder.
- `Exporter.apply_dict`: `elif`-kedjan ersatt av `FEATURE_CLASSES[typ].from_dict(data)`. Egen `from_dict` bara där sparformen avviker (sketch, branch, gängor, `ProfileRefs`).
- Kontroll: gammal och ny laddare gav samma objekt för alla sparade steg, även med ett fält i taget borttaget; saknas ett obligatoriskt fält blir felet `TypeError` i stället för `KeyError`. Test: `tests/test_feature_registry.py`.

## Snabbare ångra/gör om, SVD och skissprofiler — 2026-12-24 (0.9.9.80.292, Björn)

- **Orsak**: ångra/gör om gick genom `Exporter.apply_dict`, som tömde alla checkpoints och byggde om hela historiken.
- **Lösning**: `Document._unchanged_steps(nu, då)` räknar hur många första steg som är lika (steg, ägare, beroenden; 0 om parametrar, plan, markörer eller kurvkvalitet ändrats eller en skiss är aktiv). `Timeline.keep_steps`/`take_back` behåller de stegens objekt och checkpoints. Bara `_swap_state` använder det; `restore` efter ett fel bygger fortfarande om allt.
- `_normal_axis` (`curved_surface.py`): `full_matrices=False` (byggde en N×N-matris). `solve_profiles` och `_coplanar_face_outlines` skapar shapely-objekt i ett anrop.
- **Provat och bortvalt**: disk-cache för `ShellFeature._trimmed` (öppning 17 → 5 s för `sphere.omacad`). Ett inläst nät ger inte exakt samma senare booleans (≤ 5e-5 mm³, ±2 trianglar), troligen för att Manifolds interna epsilon inte kan sparas.
- Kontroll: golden utan skillnader. Test: `tests/test_undo_keeps_steps.py`. `test_preview_over_section_cap` faller headless även utan ändringen.

## Servettring med namnspår: slutna fickor, fingerhål och symmetriska lister — 2026-12-23 (Björn, efter provutskrift)

- Användarskriptet `servettring_namnspar.py` (backup `.bak-ficka`, `.bak-klack`) och SCAD-mallen, ingen appkod.
- **Orsak**: remsan gick för lätt att dra ur även med `lock` 0,5: nedtryckt i väggfickan gled den helt fritt ut åt sidan. En spärrklack i öppningen provades i modellen, men Björn valde slutna fickor.
- **Lösning**: ingen sidoöppning, tapp eller slits. Ramen är två sidor med en sluten ficka bakom var (`side`, speglad). Remsan är längre än fönstret: `grip` (1,2 mm) är det som alltid är kvar bakom ramen även om den skjuts åt sidan. Den böjs in framifrån, en ände i taget, och går bara ut om mitten böjs utåt.
- `push_hole` (*Fingerhål*, 14 mm brett): åttkantigt hål i väggen bakom remsan, för att trycka ut den inifrån.
- Den nedre listen lutar in mot väggen precis som den övre (`floor_z`). Remsans ändar står på plana klackar dolda bakom ramens sidor.
- Borttaget: `open_side`, `lock`, `lip_height`. Gamla remsor passar inte.
- SCAD-färger: `colour_scheme` står på *My own colours*. Med *Motif colours* som standard gjorde färgväljarna ingenting när ett motiv var valt. `coloured_edges` slår på egen färg uppe och nere.
- SCAD för Bambu Studio: MakerWorld slår ihop allt till ett nät med färgerna målade på ytan (`paint_color`). `part_gap` (0,02 mm) håller varje färg som ett eget slutet skal, så att *Split to parts* fungerar (förut satt text och remsa ihop). `jamfor_scad.py` kör med `part_gap=0`.
- SCAD-filens standardmått är Björns utskrivna ring (`scad_malou 2.3mf`): höjd 24, vägg 1,2, remsa 0,6 mm, text i 2 lager. Omacad-skriptet har kvar sina (18, 0,9, 0,4, 1); `jamfor_scad.py` läser måtten ur SCAD-filen.
- Kontroll: böjsimulering i 2D (elastisk remsa mot ringens snitt): ca 2 mm utböjning och ca 1 % töjning med 0,4 mm remsa och 1,1 mm grepp; 0,6 mm remsa ca 1,5–2 %. 28 fall med 1 del per ring och 0 mm³ överlapp. SCAD: ringen lika, högst 0,5 % skillnad i någon del. Inte provutskrivet. Test: `test_the_strip_is_caught_in_closed_pockets`.

## Servettring med namnspår: kil i fickan, textrader, textlager, mjuk rundning och SCAD för MakerWorld — 2026-12-23 (rapport 20261223-194807)

- Användarskriptet `~/.config/omacad/scripts/servettring_namnspar.py` (backup `.bak-rader`), ingen appkod.
- **Orsak**: fickan bakom remsan skars ur väggen med ett eget nät (`hull` + `bend`), och dess tak gick snett nedåt från listen i ändarna. Det gav en kil och småflisor upptill i fönstret.
- **Lösning**: ringen är nu ett svept nät (`loft`) där fickan ingår i tvärsnittet. Fickans tak fortsätter i listens lutning och ändarna är mjuka. Ramen använder samma snitt som ringen.
- **Nytt**: `lines` (Auto/en/två/tre rader, `|` = egen radbrytning), `text_layers` (1–3 lager, alltid en hel baksida, remsan görs tjockare vid behov), `soft` (0–100 %, standard 60; undersidan högst 45°) och snabbknappen *Bara namnremsor*. Remsan får vara upp till 0,8 mm.
- Bokstäver läggs ut med egen kerning (`_row`), och girlang och småfigurer väljs med avstånd i ett rutnät i stället för shapely-ytor. Därför kan OpenSCAD räkna likadant.
- **SCAD**: `~/Projects/servettring/Napkin ring with name strip makerworld.scad` genereras av `make_servettring_scad.py` ur skriptet och `servettring_mall.scad`. Ändra aldrig den färdiga filen; kör om generatorn efter varje ändring i skriptet. Formler i `_artwork`, `_text` och `loft` måste ändras i båda. `jamfor_scad.py` jämför färg för färg (kräver OpenSCAD).
- **Fällor**: `a ^ (a ^ b)` lämnar tunna hinnor, använd samma verktyg för båda delarna. Manifold kan ge falsk volym för två nät som ligger 0,1 mm isär (kontrollera i snitt), och läser in SCAD-filer fel om punkter ligger nästan på varandra (`all_ink` slår ihop dem).
- Kontroll: 14 fall mot OpenSCAD 2026.12.22, högst 0,5 % av en dels volym skiljer (ringen ≤ 0,01 %). 28 fall med 1 del per ring och 0 mm³ överlapp, `--check-script` och panelregeln OK. Test: `tests/test_napkin_ring_script.py`. Inte provutskrivet och inte provkört på MakerWorld.

## Skriptens förhandsvisning väntar medan man skriver — 2026-12-23 (0.9.9.80.291, Björn)

- **Orsak**: förhandsvisningen körs i fönstrets tråd och startade 150 ms efter varje tangent; för servettringen låste den fältet i 1–3 s.
- **Lösning**: `_script_preview` startar om timern vid varje ändring: 1,2 s i textfält, annars lika länge som förra förhandsvisningen tog (0,15–1,2 s). Körningen är fortfarande i samma tråd.
- Test: `tests/test_script_preview_delay.py`.

## Servettringens remsa låses med slits och tapp — 2026-12-23 (användarskript, Björn)

- `servettring_namnspar.py`: snäppkanten (`latch`) ersatt av `lock` (0,4 mm). Tapp på ramens baksida på öppna sidan, ramp åt öppningen, brant sida inåt, 45° undersida. Slits 1,6 × 5 mm i remsans ände, dold bakom ramen.
- Lossas genom att remsan trycks mot väggen: 0,35 mm djup ficka i väggen (`dip`) ger plats, minst 0,45 mm vägg kvar. Tappen kortas annars.
- Ramens sidor 3,0 → 4,6 mm och `HOLD` 1,5 → 1,0. Remsan blev 40,9 mm (var 36,7), så gamla remsor och ringar passar inte ihop med nya.
- Kontrollerat i snitt: utfjädrad remsa tar emot tappen, nedtryckt går den fri. Ej provutskrivet. Backup: `.bak-slits`.

## Skriptens förhandsvisning i riktiga färger — 2026-12-23 (0.9.9.80.291, Björn)

- **Orsak**: `preview_run` slog ihop alla kroppar till en och `_render_preview_mesh` ritade den genomskinligt blå, så infälld text och mönster syntes inte.
- **Lösning**: `RunResult.colored` = [(solid, rgb)] grupperat per färg när någon kropp har färg. `set_preview(colored=)` slår ihop dem till ett nät med `RenderMesh.color_ranges` (gränser, cache och bakgrundstråd som förut), som ritas täckande med tunna mörka kanter. Skript utan färger ser ut som förut.
- `servettring_namnspar.py`: i utskriftsläget visar förhandsvisningen (`ctx.preview`) även monterade ringar till höger; Run ger bara utskriftsdelarna. Isatta remsan byggs som ett nät av plana fält med fickor (`curved`).
- **Fälla**: två delar som ligger kant i kant i samma kropp ger 180°-kanter i skarven, och `EDGE_DEPTH_BIAS` drar fram dem genom 0,2 mm material som skräplinjer.
- Test: `tests/test_script_preview_colors.py` (volym per färg, färgade pixlar). `tests/test_preview_over_section_cap.py` faller under xvfb (11842 < 21435 röda pixlar), likadant utan ändringen.

## Servettring med namnspår: framsidan nedåt, motiv, egen SVG och färger — 2026-12-23 (Björn)

- Bara användarskriptet `~/.config/omacad/scripts/servettring_namnspar.py` (backup `.bak-motiv`), ingen appkod. Snäppkanten och de dolda ändarna är oförändrade.
- **Önskemål**: texten mot plattan, motiv (jul, nyår, fest, kalas) invävda med namnet, egen SVG, flera färger i remsan och egen färg överst och nederst på ringen.
- **Lösning**:
  - `face_down` vrider remsan 180° (ingen spegling), text och motiv ligger i första lagret (z 0–0,2).
  - `_artwork` ger text, motivfärg 1 och 2 utan överlapp. `layout`: *Invävt* (motiv på sidorna, girlang bakom namnet, små figurer i luckorna), *På sidorna*, *Före namnet*. Allt smalare än 0,45 mm tas bort (`_printable`).
  - `svg`: sökväg eller del av filnamn (Downloads, Pictures, Desktop, skriptmappen). `_svg` ritar filen med QtSvg i 500 px och läser av den, så linjer och grupper följer med; mörkt = motivfärg 1, ljust = 2, vitt = remsans färg. Tunna linjer görs bredare.
  - `edge_colour`/`edge_h` delar ringen med plana snitt, alltså två färgbyten per ring. Snabbknapparna för temana ger högst fyra filament.
- Kontroll: 28 fall med 1 del per ring och ≤ 0,02 mm³ överlapp, 3MF-export av alla fyra teman (4 filamentplatser), `--check-script` och panelregeln OK. Inte provutskrivet.

## Servettring med namnspår: remsans ändar dolda, snäppkant i öppningen — 2026-12-23 (rapport 20261223-173005)

- Bara användarskriptet `~/.config/omacad/scripts/servettring_namnspar.py` (backup `.bak-snapp`), ingen appkod.
- **Önskemål**: vänster ände ska hållas i spänn av en liten kant som inte syns framifrån, höger ände ska döljas helt, gärna med mindre remsa.
- **Orsak**: greppkanten (`tab` 3 mm) stack ut på båda sidor om ramen, och den stängda sidan var en lös klack utanför ramen.
- **Lösning**: remsan slutar `HOLD` 1,5 mm (+ 0,15 mm spel) innanför ramens ytterkanter (46,0 → 36,7 mm, samma fönster). Den stängda sidan är fylld mellan vägg och ram. På baksidan av den öppna sidan sitter en snäppkant (`latch` 0,3 mm, ersätter `tab`): jämn ramp från mynningen, 45°-hake, bara på mittersta 60 % av höjden där ramen fjädrar. Remsan vill räta ut sig och trycks därför ut bakom haken. Ta ut: tryck remsan mot väggen i fönstret och skjut mot öppningen.
- Haken klämmer `latch − clearance` = 0,1 mm när remsan passerar. För trögt: sänk Snäppkant till 0,2; för löst: höj.
- Kontroll: 16 fall med 1 del per ring, överlapp ≤ 0,004 mm³, överhäng > 45° ≤ 0,1 mm² (färgrandens ring räknad utan sin rand undantagen). Flyttas remsan 0,5 mm åt något håll tar den emot. `--check-script` och panelregeln OK, renderad framifrån och från sidorna. Inte provutskrivet.

## Servettring med namnspår: ny konstruktion, utbytbara textremsor och lite filament — 2026-12-23 (Björn)

- Bara användarskriptet `~/.config/omacad/scripts/servettring_namnspar.py` (omskrivet, backup `.bak-forsok1`), ingen appkod.
- **Önskemål**: ett bättre försök, utbytbara textremsor och minimalt med filament.
- **Lösning**: väggen är rak i höjdled, så remsan bara böjs åt ett håll. Listerna och ramen ligger utanpå väggen. Nedre listen är remsans hylla, ramen är ett U (två sidor + underkant) som står på den och går upp i övre listen. Remsan skjuts in bakom ena sidan och stannar mot en smal klack utanför den andra; den är lika lång åt båda håll så att namnet hamnar mitt på (första versionen hade greppkant bara till vänster, namnet satt snett på remsan). Den vill räta ut sig, så ändarna trycks mot ramens sidor och mitten mot väggen; därför behövs ingen överläpp (som skulle hänga i luften).
- Remsorna skrivs platt: `names` (en per namn, komma emellan; tomt = blank), texten är en egen färgdel i översta lagret (0,2 mm).
- `view`: *Monterad* ger en ring per namn med remsan på plats, *Båda* visar även utskriftsdelarna; snabbknappar för lägena.
- Standard: vägg 0,9 mm, en list, 18 mm hög, ca 2,8 g. `rims` ger dubbla lister och färgrand (mer spill).
- Kontroll: 15 fall utan fel, 1 del per ring, överhäng > 45° under 0,17 mm², överlapp ≤ 0,02 mm³ (böjda facetter), hela inskjutningsvägen fri, `--check-script` och panelregeln OK. Inte provutskrivet.

## Servettring med namnspår: tunt elliptiskt insticksspår med en enda sidoöppning utan support — 2026-12-22 (rapport 20261222-190656)

- Bara nytt användarskript `~/.config/omacad/scripts/servettring_namnspar.py` (+ `servettring_namnspar.png`), ingen appkod (`Servettring_V08.py` lämnas helt oförändrad enligt Björns val).
- **Önskemål**: utgå från den elliptiska servettringen och Björns skissade U-spårsprincip men behålla ellipsformen, ha ett mycket tunt spår längs framsidans halva varv för en egen utskriven/skriven namnruta (ca 0,2–0,4 mm), ha en enda insticksöppning från ena sidan med fast stopp i andra änden, samt undvika support.
- **Lösning**:
  - Elliptisk servettring (standard 39 × 24 × 24 mm) med 45° invändig kantfas, supportfria dekorlister (dubbla med valfri 3MF-färgrand, enkel list eller slät) och ett böjt namnspår längs framsidan (`slot_gap` 0,45 mm som standard för 0,2–0,35 mm papper; preset 0,60 mm för 0,3–0,4 mm plast/kort).
  - En enda sidoöppning (vänster eller höger): namnrutan läggs mot en tangentiell införingshylla med urtag (`finger_notch`) och skjuts in under en vertikal 2,4 mm hållbygel, längs underläppens kontinuerliga U-spår och in mot det stängda stoppet i motsatt ände.
  - För att undvika hängande krökta bryggor i luften har både spårtaket och fönstrets övre ram ~40° lutning (`slope = 1.20`) kombinerat med 40° konsolflikar (`top_arch_span`, standard 5 mm) från sidobygeln och stoppsidan som låser rutans båda övre sidor medan hela mittfönstret hålls fritt för texten. Valfri 0,3 mm prov-/utskriftsruta (`sample_label`) kan läggas platt bredvid på `z = 0` eller visas isatt i spåret.
- Kontroll: 15 parameterfall (vänster/höger öppning, alla 3 presets, isatt och platt ruta, enkel/slät/dubbel list, utan/max urtag, liten/stor ring, 0,30–0,85 mm spalt) ger `Error.NoError`, `1` sammanhängande solid del, `z = 0`, `0,000000 mm³` överlapp och `< 0,09 mm²` yta brantare än 45°; `--check-script` och panelregeln (Easy, Advanced och alla grupper) OK.

## Freyr öppen spis: galler framför elden med ställbar höjd och utseende — 2026-12-22 (rapport 20261222-192952)

- Bara användarskriptet `~/.config/omacad/scripts/freyr_oppen_spis.py` (backup `.bak-galler`), ingen appkod.
- **Önskemål**: ett galler (gnistskydd) på den låga härdkanten framför öppningen (de röda pilarna), där höjd och utseende ställs i skriptet.
- **Fel första försöket**: gallret ersatte den låga härdkanten framför öppningen. Strimman pilarna pekade på var i stället en genomgående slits (112 × 4,4 mm) i härden precis bakom fasaden, som i hörnspisen blir kvar när `hidden` (osynlig golvyta) skärs bort mellan fasaden och eldstadsväggarna. Den användes inte till något.
- **Lösning**: ny grupp *Galler framför elden*: `fender_style` (Inget / Spjälor / Rutnät / Ruter (diagonalt) / Ringar / Bågar (smide), standard Spjälor), `fender_height` (8–70 mm, standard 22), `fender_bar` (stångtjocklek), `fender_pitch` (avstånd mellan stänger) och `fender_color` (svart smide, mässing, brons, stenfärg). Stil och höjd är också med i Easy.
  - `_fender_pattern` ritar ramen (stolpar + över-/underlist, alltid kraftigare än stängerna) och mönstret i (X, Z). Stängerna fördelas jämnt över bredden och glipan hålls ≥ 2 mm. Allt är en enda extrudering i Y, så gallret skrivs ut platt på ryggen (`(-90, 0, 0)`) utan support.
  - Gallret är en egen kropp `<namn> galler`, 3,6 mm tjockt, mitt mellan fasadens baksida och eldstadsväggarna och `ins_hw_inner − 2 mm` på var sida (mellan benen på det mörka valvet bakom fasaden). Det står med en 1,6 mm fot i en falsad spårkant i härden (`_extend_foot` + `vertical_solids`). Slitsen är nu gallrets fals: `hidden` lämnar golvet helt under gallret, så den genomgående slitsen är borta. Härdkanten framför är orörd. Höjden begränsas via `ctx.adjust` till stängerna och valvets början.
  - Obs: eldens cirkel (Ø113) räcker förbi gallrets läge, så en rund veden-modell skär gallret i mitten. Gallret står alltså rakt framför elden, som i rapporten.
- Kontroll: 20 körningar (alla stilar × rak/hörn, höjd 8/70 mm, stång 1,2/4 mm, avstånd 6/25 mm, Nordisk, 180 mm-delning i utskriftsläge, sprängskiss, min/max-mått) ger 0,000 mm³ överlapp. Slitsen i härden är borta (sockeln har bara en 1,75 mm fals, ingenting genom golvet). Mönstret är en sammanhängande del i alla 360 kombinationer av stil, höjd, stång, avstånd och bredd. `--check-script` och panelregeln (Easy och Advanced, alla grupper) OK. Inte provutskrivet.

## Freyr öppen spis: löst svart eldstadstak som sluter eldstaden uppåt — 2026-12-22 (rapport 20261222-185131)

- Bara användarskriptet `~/.config/omacad/scripts/freyr_oppen_spis.py` (backup `.bak-eldstadstak`), ingen appkod.
- **Önskemål**: ett löst svart eldstadstak / täcklock som vilar ovanpå eldstadsväggarna (`z ≈ 137,1 mm`) så det svarta innerrummet blir slutet uppåt, utan att ändra en enda millimeter på någon av de befintliga delarna.
- **Lösning**:
  - Ny parameter `firebox_roof` (`Eldstadstak (täcklock ovanpå eldstad)`, på som standard) bygger den separata modulen `Freyr spis eldstadstak` (2,4 mm täckplatta ovanpå `eldstadsvalv` + eldstadsväggarna med 0,06 mm limspel, samt en 2,4 mm djup × 3,0 mm bred invändig styrkant med `clearance`-spel som håller ihop sidokinder och bak-/hörnväggar upptill).
  - Alla 17 befintliga kroppar i rapportens modell är 100 % oförändrade (`0,000000 mm³` symmetrisk volymskillnad), och taket skrivs ut upp-och-ned (`180°`) platt på `z = 0` med `0,00 mm²` överhäng.
  - Exporterade `~/Projects/eldstad/Freyr_eldstadstak_platt.3mf` (samt uppdaterade `Freyr_eldstadspaneler_platt.3mf` och `Freyr_hornspis_alla_delar_platt.3mf`).
- Kontroll: rapportens modell + 14 parameterfall (rak/hörn, Klassisk/Nordisk, monterad/sprängskiss/utskrift, 180 mm, min/max-mått, utan `save_filament`/murbruk) ger `0,000000 mm³` överlapp, `1` solid del och `0,00 mm²` överhäng; `--check-script` och panelregeln (Easy, Advanced och alla grupper) OK.

## Freyr öppen spis: invändig strävförstärkning av kransens styrtungor — 2026-12-21 (rapport 20261221-185556)

- Bara användarskriptet `~/.config/omacad/scripts/freyr_oppen_spis.py` (backup `.bak-forstark`), ingen appkod.
- **Orsak**: när `save_filament` urholkar övre kransen stod de invändiga styrtungorna för ytterväggarna som fristående 1,6 mm tunna, 36,4 mm långa blad rakt ned från det 2 mm tjocka kranstaket (och de främre tungorna på sidovingarna halverades dessutom av valvfasaden till bara 8,3 mm² tvärsnitt), så ett sidotryck vid montering kunde knäcka av dem längs lagerfogarna.
- **Lösning**:
  - De 9 raka styrtungorna är på exakt samma platser som förut (`(gamla_kransen - nya_kransen).volume() == 0,000000 mm³`, bakre V-fickan för bakstolpen är helt orörd), men breddade inåt till 3,4 mm vid spetsen och kilade ut med lutande triangulära strävstöd inåt mot kranstaket upp till ~12,3 mm djup (väggsidan förblir helt vertikal).
  - Uppdaterade även utskriftsexporterna `~/Projects/eldstad/Freyr_hornspis_alla_delar_platt.3mf` och `~/Projects/eldstad/Freyr_ovre_krans_platt.3mf`.
- Kontroll: 16 fall (rapportens hörnspis, rak/hörn, Klassisk/Nordisk, 180 mm delad krans, min/max-mått, pelarutstick) ger `0,000 mm³` överlapp, `1` solid del per kropp och `0,00 mm²` överhäng i utskriftsläget (`180°` upp-och-ned); `--check-script` och panelregeln (Easy, Advanced och alla grupper) OK.

## Export av valda 3MF-paneler med fastlänkade bakstycken — 2026-12-20 (0.9.9.80.290)

- Rapport 20261220-214918. `Exporter.export_bodies_to_3mf` och `Exporter.print_part_family_ids` exporterar valda kroppar till `.3mf` och tar automatiskt med kropparnas `doc.print_parts`-förälder/syskon som ett enda sammanhållet flerdelsobjekt (`<components>` + `Metadata/model_settings.config`), så t.ex. de svarta tegelpanelerna (`… dekor`, med 49 friliggande tegelstenar på sidokinderna) alltid sitter fast på sina murbruksbakstycken i Bambu Studio. Enkroppsobjekt i samma export får nu också sin färgs filamentplats i `model_settings.config` (t.ex. `eldstadsvalv` delar filament med det svarta teglet).
- UI: `Export as 3MF…` vid högerklick på kropp, objekt, flerval eller objektgrupp i trädet, `File → Export Selected as 3MF…`, samt `🔗 Attach as 3MF Part of…` (`Document.set_print_part`, med ångra/gör om) för att koppla/lossa 3MF-delar direkt i trädet.
- Exporterat de svarta eldstadspanelerna med bakstycken i utskriftsläge till `~/Projects/eldstad/Freyr_eldstadspaneler_platt.3mf` (samt hela spisen platt till `Freyr_hornspis_alla_delar_platt.3mf`), verifierat i Bambu Studio CLI. Test i `tests/test_export_3mf.py`.

## Script utan mapp — 2026-12-20 (0.9.9.80.289)

All scripts har filtret No folder. Sökning och flytt uppdaterar urvalet direkt. Test i test_scripts_ui.py.

## Scriptbibliotek — 2026-12-20 (0.9.9.80.288)

Rapport 20261220-181618. Virtuella mappar i inställningarna, sökning och bild-/listvy. Shift+S väljer senast körda script. Use Current View as Icon sparar synliga kroppar från aktuell kamera i .icons/ utan att köra om scriptet eller skriva över originalbilden. Test i test_scripts_ui.py och test_script_manage.py.

## Make a Lid — 2026-12-20 (0.9.9.80.287)

Rapport 20261220-180556. Jämför takhöjden med samma float32-precision som kantmeshen. Vid 62,85 mm missade annars både Chamfer och Fillet alla kanter. Test i test_make_lid.py.

## Mönstrad låda — 2026-12-20 (rapport 20261220-180219)

Settings sparade längden men skriptet återanvände förhandsvisningen. Vid redigering aktiveras nu skriptets separata förval `update=True` för booleska uppdateringsknappar. Verifierat med rapportens modell och `test_script_group_settings.py`.

Användarskript i `~/.config/omacad/scripts/` (Läskmärke, Kortbricka, Mätmått, Stjärnkula, Star Brackets m.fl.): äldre rättningar finns i `SOLUTIONS_LOG.md`, sök på skriptets filnamn.

## Freyr öppen spis: spara filament och murbruk — 2026-12-20 (Björn)

- Bara användarskriptet `~/.config/omacad/scripts/freyr_oppen_spis.py` (+ `.png`, backup `.bak-filament`), ingen appkod.
- `save_filament` (på): hörnspisen får en V-formad bakstolpe i stället för två bakväggar, sockeln saknar botten där den inte syns, sidoväggarna har en ficka på insidan och kransen är ihålig uppåt i utskriftsläget med korta styrtungor.
- `mortar_color`: eldstadsväggarna delas i murbruksbotten och 0,6 mm tegel med platta fogar; ett filamentbyte vid 3,9 mm.
- **Fällor**: `decompose()` ger slutna hålrum negativ volym (städa bara `0 <= volym < gräns`, annars fylls de); lister i full höjd i en ihålig del kostar mer filament än de sparar vid gles infill.
- Vikt slicad i Bambu Studio CLI (P1S 0,20, PLA Basic), hörn/rak: före 924/937 g, efter 646/750 g vid 15 % och 489/574 g med 8 % lightning (gamla modellen med lightning: 611/591 g).
- Kontroll: 18 fall med 0 mm³ överlapp och 1 del per kropp, `--check-script`, panelregeln och förvalen OK. Inte provutskriven.

## Freyr öppen spis: limmoduler och hörnvariant — 2026-12-20 (rapport 20261220-134700, Björn; fortsättning på Geminis arbete)

- Bara användarskriptet `~/.config/omacad/scripts/freyr_oppen_spis.py` (+ `.png`, backup `.bak-moduler`), ingen appkod.
- **Moduler**: pelare, valvfasad, sidoväggar, eldstadens valv och väggar, sockel och krans är egna limdelar med styrspår; `placement` = rak väggspis eller 90° hörnspis.
- **Rättat efter mätning** (Gemini hann inte): sockeln går förbi pelarna (de stack ut 8 mm) och hyllan förbi kapitälen; hörnets 45°-ytterväggar har jämn tjocklek (innerväggarna gick 18 000 mm³ in i dem på stor hörnspis); rosenkrönet slutar under kransen; tandsnitten täcks av profilen även på sidorna.
- **180 mm**: valvfasaden delas bakom en pelare och breda delar vrids på plattan; delar som ändå inte får plats skrivs i loggen.
- Kontroll: 16 fall (rak/hörn, båda stilarna, 180 mm, min/max, pelaravstånd, spel) ger 0 mm³ överlapp, 1 del per kropp, fri plats för elden och z = 0; överhäng 0 utom 2 mm² (0,05 mm kant) på pelare med accentfärg; bredd 360 × höjd 340 får inte plats på 256 mm. `--check-script`, panelregeln (Easy/Advanced) och alla förval OK. Inte provutskriven.

## Libre-sensorlock: 15 nya jul- och nyårsteman — 2026-12-20 (Björn)

- Bara användarskriptet `~/.config/omacad/scripts/libre_sensorlock.py` (backup `.bak-jul`) och `~/Projects/Libre cover/`, ingen appkod.
- **Teman**: `Jul: krans, julgran, julkula, julklapp, pepparkaka, snögubbe, ren, klockor, tomteluva` och `Nyår: skål, raketer, konfetti, fyrklöver, hästsko, 2027`. Egna motiv, högst 4 färger. Med text krymper de (`FIGURE_THEMES`); 5 mm-hålet tar då en stor del av de små motiven.
- Inga snabbknappar för dem, och de sex rena Star Wars-temaknapparna är borttagna (38 knappar tryckte inställningarna ur bild; nu 17).
- SCAD-filen: motiv och temafärger skrivs nu ur skriptet av `Libre cover/svg/gen_scad.py` (kör om efter ändrade motiv). Ny `colour_scheme` (`Theme colours` standard).
- Kontroll: 90 temafall (text, hål 0/8, munstycke) 0 mm³ överlapp och 1 del; med 0,4 mm munstycke < 0,25 mm² för smal yta, med 0,6 upp till 3 mm² (julkula, snögubbe, ren). SCAD: 240 körningar i OpenSCAD 2026.12.17 utan varningar. `--check-script` och panelregeln OK.

## Libre-sensorlock: Star Wars-emblem från SVG — 2026-12-20 (Björn, fortsättning på Geminis arbete)

- Bara användarskriptet `~/.config/omacad/scripts/libre_sensorlock.py` (backup `.bak-svg`) och `~/Projects/Libre cover/`, ingen appkod.
- **Lösning**: 9 emblem från Wikimedia Commons spårade med `potrace` (`Libre cover/svg/trace_emblems.py` → `emblems.json`, källor och licenser i `svg/KALLOR.md`) och inbäddade som `EMBLEMS` sist i skriptet. Imperiet och Rebellalliansen ersätter de handritade; nya teman: Republiken, Jedi-orden, Första Ordningen, Sith, Sith-imperiet, Separatisterna, Stormtrooper (förval utan hål). Med text krymper emblemet innanför texten i stället för att skäras.
- Snabbknapparnas texter var avklippta (även Nyår) och är kortade.
- Samma teman i `Libre cover med text makerworld.scad`. Provrenderad med OpenSCAD 2026.12.17 (tillfällig AppImage): alla 15 teman med och utan text, inga varningar, 1 del; emblemen öppnas 0,6 mm som i skriptet.
- Kontroll: 27 temafall med och utan text (0 mm³ överlapp, 1 del), `--check-script` OK, panelregeln i Easy och Advanced.

## By-ljuslykta: en ändring på ett hus rör bara det huset — 2026-12-19 (Björn)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-etthus`), ingen appkod.
- **Orsak** (återskapad i den riktiga panelen med Björns sparade hus):
  - *Hela byn* byggde utan de sparade husen. När ett `Hus:`-fält ändrades bytte skriptet till stegläget och lade in alla sparade hus på en gång: tak och höjder ändrades på flera hus, lyktan vreds 90° och bara hus 1 till det aktiva visades.
  - Ett val som gjordes innan förhandsvisningen hunnit ladda det nya huset kastades.
- **Lösning**:
  - Sparade hus ingår alltid, även i *Hela byn*. Vill man börja om finns *Nollställ alla manuella hus* eller byarnas snabbknappar.
  - Byte från *Hela byn* behåller visningen av hela byn, och hus 1 börjar alltid vid −90°.
  - `typed` i `_resolve_step_by_step`: fält som skiljer sig från det laddade huset sparas på det hus man lämnar, eller på det nya huset om ett `Hus:`-fält ändrades sist.
  - Byns val heter nu *Alla hus: Takpannor* och *Alla hus: Takriktning*.
- Kontroll: 10 panelfall (båda lägena, pannor och takform, med och utan väntan, direkt vidare till nästa hus). De 8 första föll i flera fall på förra versionen. Björns lykta byggd från båda lägena blir 1 del. Standardlyktan har oförändrad volym (76 557,758 mm³) men är vriden 90°.

## By-ljuslykta: takpannor per hus följer byn tills de ändras — 2026-12-19 (Björn)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-takpannor`), ingen appkod.
- **Orsak**: så fort något ändrades på ett hus sparades även husets takpannor och fasadyta. Byns `Takpannor: sort` påverkade därför inte anpassade hus (7 av Björns 10 var låsta på munk-nunne). Kupoltak, platt krön och landmärken har inga takpannor, men det sades inte.
- **Lösning**:
  - `tile_kind` och `wall_finish` sparas bara när de skiljer sig från byns förslag, precis som höjd och djup.
  - `houses_state` har fått `version` 2. Äldre sparade hus rensas en gång från värden som är lika med byns förslag; andra val rörs inte.
  - `Hus: Takform` och `Hus: Takpannor` syns alltid, direkt under höjd och djup. Gruppen *Hus: tak* heter nu *Hus: torn*.
  - Panelen säger till när det valda taket saknar takpannor.
- Kontroll: alla sex pannval ger olika volym på alla fem taktyper med pannor. Flödet är provat med Björns sparade hus (i minnet). Standardlyktan har oförändrad volym (76 557,758 mm³). Panelregeln och `--check-script` är OK.

## Skriptpaneler: inställningsknappar som fälls ut, och redigerare för grupperna — 2026-12-19 (0.9.9.80.285, Björn)

- **Önskemål**: enkla knappar i skripten där inställningarna dyker upp under knappen, och ett läge vid högerklick på skriptet där man väljer vad som grupperas. Björns val: en knapp = en grupp, bara en öppen åt gången, eget fönster för redigeringen, och skriptets förslag + egna ändringar i Omacads inställningar.
- **Lösning**:
  - `GROUPS = [{"label": ..., "params": [...]}]` i skriptet (`loader.parse_groups`). Parametrar utan grupp syns alltid, ovanför knapparna.
  - `omacad/scripting/groups.py`: en layout är `{"top", "groups", "hidden"}`. `normalise` ser till att varje parameter finns exakt en gång: nya parametrar blir synliga, borttagna försvinner. Användarens layout ligger i inställningen `script_groups` (skriptets sökväg som nyckel). Är den lika med skriptets förslag sparas den inte.
  - `ScriptParamsDialog._build_form` bygger om hela formuläret vid byte av läge eller layout och behåller värdena. Knapparna packas som snabbknapparna (`_pack_buttons`), och öppnad grupp får markören i första talfältet. Easy-läget visar bara grupper med Easy-parametrar.
  - `omacad/ui/script_groups.py` (*Edit setting buttons…*): en ruta per knapp, dra eller högerklicka för att flytta, byt namn och ordning, dölj. Nås från menyernas högerklick, Scripts-fönstret och panelen. Listposterna saknar `ItemIsDropEnabled`, annars skriver ett släpp över posten under.
- **Rättat på köpet**: byte Easy/Advanced i en dockad panel gjorde ingenting när skriptet hade talfält (`takeRow` hittade inte fält som flyttats in i en reglage- eller parruta, `AttributeError`). `&` i namn visades som understreck.
- `by_ljuslykta_hus.py` har fått 12 grupper (backup `.bak-knappar`).
- Test: `tests/test_script_groups.py`. `test_render_script_images_for_own_scripts` kräver EGL-miljön (se *Testa GUI-saker*) och faller annars, även utan den här ändringen. Kör inte flera `xvfb-run -a` samtidigt: de kan ta samma skärm och avbryta varandra, ge dem egna nummer med `-n`.

## By-ljuslykta: burspråk i alla stilar, per hus eller för hela byn — 2026-12-19 (Björns följdfråga till rapport 20261219-131839)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-bursprak`), ingen appkod.
- **Önskemål**: kunna göra burspråk. Förut fanns de bara på Harry Potter-hus, hopslagna med takkupor och drakhuvuden i `cur_ornament`.
- **Lösning**:
  - `cur_bay` (`Hus: Burspråk`): inget, en våning, två våningar eller ända upp till taket. `bay_windows` (`Burspråk`) gäller hela byn: efter stil, vartannat hus, alla hus eller inga. `bay_depth` (`Burspråkens utstick`) är 1,4–4 mm, standard 2,4.
  - `_bay_window` ersätter `_wizard_oriel_bay_window`: tre sidor, 45°-konsol, sluttande tak och ett fönster per våning. Är den sneda sidan minst 2,2 mm lång får den också fönster.
  - Burspråket läggs mellan fönsterkolumnerna om det ryms, annars ersätter det fönstren bakom. Med hörntorn hamnar det på andra sidan. Konsolen går fri från dörr, port, fönster och överkragning; blir första våningen för låg börjar burspråket en våning upp.
  - Landmärken får inga burspråk, och burspråk ersätter balkongen. Ryms det inte på ett anpassat hus visas en anmärkning i panelen.
  - Specen har `bay_storeys` i stället för `has_oriel`. Äldre sparade hus med `has_oriel` får ett burspråk i en våning.
- Harry Potter-hus som redan fick burspråk får nu den nya formen, med sidofönster och fönstren bredvid kvar när de ryms.
- Kontroll: standardlyktan har oförändrad volym (76 557,758 mm³). 15 fall (6 stilar, 24 hus, relief, täta hus, båge, utstick 1,4–4 mm, torn, överkragning) ger `NoError`, 1 del och `z = 0`. Burspråket för sig har 0 mm² yta brantare än 45°. Panelflödet, panelregeln och `--check-script` är OK.

## By-ljuslykta: höjd och djup ställs per hus — 2026-12-19 (rapport 20261219-131839)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-husmatt`), ingen appkod.
- **Orsak**: måtten per hus låg långt ned i panelen (sist i Advanced). Djupet var dessutom bara en förskjutning, −4 till +6 mm.
- **Lösning**:
  - `Hus: Höjd` (18–170 mm) och `Hus: Djup` (9–40 mm, verkligt mått, `cur_depth` ersätter `cur_depth_offset`) ligger i par direkt under *Aktivt hus nr* och *Snabbsteg*, i både Easy och Advanced.
  - Höjd och djup sparas i `houses_state` (`h_total`, `depth`) bara när de skiljer sig från byns förslag. Ett hus där bara taket är ändrat följer alltså fortfarande byns mått. Äldre sparade hus (`depth_delta`) ser ut som förut.
  - Fälten laddas om när ett värde för hela byn ändras, även för anpassade hus. Att ändra ett `Hus:`-fält från automatiskt läge behåller husets tidigare sparade val.
- Måtten per hus gäller i *Ett hus i taget*. *Hela byn (automatisk)* bygger utan dem, men de ligger kvar sparade.
- Kontroll: standardlyktan har oförändrad volym (76 557,758 mm³). 10 fall med djup 9–40 och höjd 18–170 mm blandat (6 stilar, 6 och 24 hus, båge, relief) ger `NoError`, 1 del och `z = 0`. Panelflödet (byta hus, kopiera, återställa, ändra byns djup), panelregeln och `--check-script` är OK.

## IKEA-lampa polkagris: bara de röda ränderna som tunn film (0,4 mm) — 2026-12-19 (rapport 20261219-102519)

- Bara användarskriptet `~/.config/omacad/scripts/ikea_lampa_polkagris.py` (backup `.bak-baraander`), ingen appkod.
- **Önskemål**: en tunnare variant där bara de röda ränderna skrivs ut, 0,4 mm tjock, för enklare montering.
- **Lösning**: ny parameter `variant` (`Film`: `Hel film (flerfärgad)` standard / `Bara ränderna (tunn)`), `stripe_t` (0,4 mm) och snabbknappen *Bara röda ränder (0,4 mm)* (1 del, 50/50, 8 spiraler).
  - `stripe_pieces` bygger huvudranden i en färg utan bakgrund. Kanter på `groove_depth + 1` mm upptill och nedtill håller ihop ränderna och har vridlåsens spår.
  - Laxstjärtarna sitter inuti ränderna vid skarven (`_seam_tongues`). Med flera filmdelar, eller när en smal rand annars slutar löst i skarven, läggs en 2 mm kant längs skarven.
  - *Röd med vita ränder* skriver ut det röda mellan ränderna. Trippelfärgens accentrand utelämnas.
  - Snabbknapparnas text var avklippt och är kortad.
- Kontroll: 60 tunna fall ger 1 sammanhängande del per filmdel och 0,4 mm höjd. Monterad: 0 mm³ överlapp film/ringar och film/film. Hel film är oförändrad (volym och trianglar, 12 fall). `--check-script` och panelregeln OK.
- **Ej rättat (fanns före)**: ringarnas innervägg har radie 35,5 mm, så en rak cylinder Ø75 × 147 mm går inte genom ringarna och ryms inte mellan dem (137 mm fritt). Björn behöver bekräfta lampans form.

## Förhandsvisningens konturer: opacitet, kantfärg och kanttjocklek som inställningar — 2026-12-19 (0.9.9.80.284, Björn)

- **Orsak**: `render_preview` (`omacad/ui/viewport/render_mixin.py`) hade hårdkodat alpha 0,42/0,50 och kanter i ytans egen färg × 0,8 på 2 px. Mot mörk bakgrund smälte konturerna ihop med den genomskinliga ytan, särskilt i skriptpanelens förhandsvisning.
- **Lösning**: `settings.preview_style()` ger (opacitet, kant-rgba, bredd) ur `preview_opacity` (0,65), `preview_edge_color` (`None` = ljus kant på mörk vy, mörk på ljus, enligt temats `canvas_rgb01`) och `preview_edge_width` (2,5 px). Inställningsfält under *Appearance → Live preview (tools & scripts)*, med återställning. Cut/intersect ligger 0,08 över opaciteten (de ses genom kroppen). Gäller alla förhandsvisningar som går via `_render_preview_mesh`.
- Test: `tests/test_settings_dialog.py::test_preview_style_defaults_contrast_with_view_and_settings_roundtrip`. Renderad headless med xvfb + EGL.

## Kortram: skjutkort under 45°-kanter, kubfack och lös fackremsa med snäpp — 2026-12-18 (rapport 20261218-163921)

- Bara nytt användarskript `~/.config/omacad/scripts/kortram_fack.py` (+ `kortram_fack.png`), ingen appkod.
- **Önskemål** (i tre steg, med Björns svar på frågor med svarsalternativ):
  - Kortramen från importen (`Encounter+Slay+the+spire+V0.1 (1).3mf`, fiendekort i Slay the Spire: The Board Game) ska bli ett skript med ändringsbara mått. Kortfickan 67 × 93 mm ska behållas.
  - Fler kubfack ska sitta på en lös remsa som snäpps fast uppifrån.
  - Kortet ska skjutas in från en kortsida under 45°-kanter.
  - Första tolkningen (fasta fack på båda sidor, som krympte kortfickan) var fel.
- **Uppmätt ur meshen**:
  - 77 × 95 × 3 mm med ytterradie 2 och ytterkant 1 mm. Kortfickan är 67 × 93 mm med 1,5 mm botten, och fönstret har 4 mm kant och radie 4.
  - 10 kubfack (8 × 8 mm) med 0,5 mm mellanväggar till vänster.
- **Lösning**:
  - **Höjd och kort**: höjden är nu 4 mm. Kortet glider i en spalt (`card_gap` 0,8 mm) ovanför fickans botten under en 45°-kant (`card_lip` 1,5 mm) på båda långsidorna och den stängda kortsidan.
  - **Öppningen**: `open_end` väljer om den nedre eller övre kortsidan är öppen. Där är ändväggen bortskuren, och en låg ås (`latch` 0,4 mm) är kortspärr.
  - Ryms inte kant + spalt höjs ramen via `ctx.adjust`. Med `card_lip` 0 blir ramen platt och sluten som originalet (preseten *Platt ram*).
  - **Fasta fack**: de är slutna, med `inner_wall` 1 mm mot kortet som bär 45°-kanten. Facken blir 7 × 8 mm och 3,5 mm djupa, så ramens bredd och kortfickan ändras inte.
  - **Lös fackremsa** (egen kropp, standard höger): laxstjärtar med samma tvärsnitt som ramen (`frame ∩ fotavtryck`). Kortspalten och 45°-kanten löper därför obrutna över dem.
    - En 45°-snäppklack (`snap` 0,2 mm) på laxstjärtarna klickar i ett spår i uttaget, och spelet runt om är `fit` 0,15 mm.
    - Laxstjärtarna lämnar 1 mm mot fönstret.
    - En remsa kan inte sitta på en sida med fasta fack (`ctx.adjust`).
- Kontroll:
  - Monterat överlappar ram och remsa 0 mm³, även med remsan flyttad 0,1 mm mot ramen.
  - Remsan låser i sidled (dragen 1 mm utåt: 3,5 mm³ överlapp). Snäppet tar när den lyfts (0,05 mm: 0, 0,3 mm: 0,09 mm³).
  - Ett kort på 66,5 × 92 × 0,5 mm ligger fritt. Det hålls uppåt av 45°-kanten och hindras bara av spärren när det dras ut, tills det är helt ute.
  - 6 parameterfall (båda remsorna och öppning +Y, platt ram, högre kant som höjer ramen, utan snäpp, 100 × 150 × 5 mm): varje del är 1 solid.
  - `--check-script` OK (0,08 s), panelregeln (`_cut(dlg) == []` i Easy och Advanced) OK, och modellen renderad med xvfb + EGL.

## Svensk kyrka som rund värmeljushållare + fristående kyrklykta i fem stilar — 2026-12-17 (rapport 20261217-211725)

- Bara nya användarskript i `~/.config/omacad/scripts/` (`kyrka_ljuslykta_ring.py` + `svensk_kyrka_ljuslykta.py` samt förhandsvisningsbilder), ingen appkod.
- **Önskemål**: utgå från `by_ljuslykta_hus.py` och göra en kyrk-ljushållare med värmeljuskopp och innergård som husringen, där ett högt kyrktorn möter ett lägre långhusparti likt en svensk kyrka, med flera valbara stilar, stora spröjsade fönster och kors (samt spara även det fristående kyrkoskriptet).
- **Lösning**:
  - `kyrka_ljuslykta_ring.py` (`Kyrk-ljuslykta – svensk kyrka runt värmeljus`): rund värmeljushållare med bottenplatta + integrerad värmeljuskopp (`_build_base_and_cup`, plattan stannar halvvägs in under ringväggen utan utstickande kant) omgiven av en kyrka krökt i en ring runt ljuset:
    - Fram (`-Y`) står det höga västtornet med västportal och trappa till `z = 0`, stort rosettfönster med hjulmasverk, tornur med visare, klockvåning med 45°-vinklade ljudluckor (*ljudgluggar*) och ett högt inre valv mot värmeljuset så skenet lyser rakt upp i tornet och ut genom lanternin/rosett.
    - Runt sidorna löper det lägre långhuset med stora rund- eller spetsbågiga kyrkfönster (svenskt 1800-talsspröjs med solfjäderlunett, gotiskt masverk med oculus, romber eller småspröjs; 45° V-köl under horisontella tvärspröjsar), öppna fönstervalv även i innerväggen mot ljuset, samt utskjutande vapenhus med portal och sakristia.
    - Mittemot tornet ligger östkoret med halvrund/femsidig absid eller trefönstergrupp, rosettfönster i gaveln och gavelkors (eller ett andra torn i preseten *Domkyrka (2 höga torn)*).
    - `_party_wall_cuts` öppnar alla dolda mellanväggar inuti ringen till ett enda sammanhängande hålrum med ≥ 45° konsoler där tornet och koret reser sig över långhuset.
  - `svensk_kyrka_ljuslykta.py` (`Svensk kyrka – fristående kyrklykta`): fristående rektangulär svensk kyrka med högt västtorn, lägre långhus, kor med absid, vapenhus i söder och sakristia i norr (öppen botten som ställs över LED-värmeljus, bottenplatta med kopp eller tät modell).
  - **5 stilar (+ 6 presets)** i båda skripten: *Svensk landsortskyrka* (vitputs med hörnkedjor, falsat koppartak, svängd tornhuv med genombruten åttkantig lanternin och solkors med flöjel), *Nygotisk tegelkyrka* (tegel med 45°-fasade fogar, hög spira med hörnfialer och lukarner, strävpelare, klöverkors), *Skånsk trappgavelskyrka* (trappgavlar med gotiska blinderingar på torn och kor), *Nordisk stavkyrka* (spåntak i två taknivåer, snidade drakhuvuden och keltiskt ringkors) samt *Röd träkyrka* (stående locklistpanel, spåntak och spira). Alla korsarmar har 45° konsolundersida så korsen skrivs ut helt utan support.
- **Kontroll**:
  - `app.py --check-script` OK på båda skripten (`1,59 s` resp. `1,38 s`).
  - Panelregeln (`_cut(dlg) == []` i både Easy och Advanced) OK på båda skripten.
  - 19 parameterfall över alla stilar, presets, kors-, tak- och ytval: `Error.NoError`, `z = 0` och `1` sammanhängande solid utan lösa delar (`pos_pieces = 1`).
  - Alla stilar renderade och visuellt granskade huvudlöst via `xvfb-run` + EGL.

## Hjärtformade vinglasmarkörer som SCAD för MakerWorld — 2026-12-17 (rapport 20261217-184745)

- Ingen appkod. `~/Projects/Färdiga STL-STEP filer/Heart wine glass charms makerworld.scad` är en kopia av `heart_wine_charms.py` på engelska. Den genereras av `make_heart_charms_scad.py` i samma mapp: ändra generatorn, inte `.scad`-filen.
- Björn ville ha en ren kopia av Omacad-skriptet, inte en egen design (`New Year glass charms makerworld.scad` var fel tolkning).
- MakerWorld saknar Honey Script. Ett första försök med Dancing Script, där prickarna räknades fram som `text("ö") − text("o")`, gav klumpar ("Björn ser jättekonstig ut"). Nu ligger glyferna (SemiBold) som `polygon()`-data i filen (159 KB), med samma advance som Qt (typsnittet har ingen kerning).
- Prickar: originalets läge (avstånd till bokstavens högsta punkt under pricken + `dot_overlap`). Skulle pricken då bli lös sänks den till verklig kontakt (10 % av prickens yta). Originalet lämnar lösa delar i vissa storlekar (t.ex. `Zoë`, och t/v/7 ovanför balken vid stora storlekar). Kopian höjer därför balkens överkant vid behov.
- Kontroll (Python bygger samma 2D ur filens data): namnen avviker ~1–4 % i yta från Omacads egna, och 0 lösa delar för alla bokstäver och siffror vid 8–40 mm och överlapp 0,5–1,5. Bindestrecket sträcks i sidled en liten bit (≤ 0,6 mm) in i grannbokstäverna (`EDGES` = varje glyfs kanter i bindestreckets höjd). Björn vill inte ha stöd eller streck nedåt. Originalskriptet i Omacad har samma lösa bindestreck (inte ändrat). Apostrof, `!`, `?` och `+` är borttagna (blev lösa), och filen säger till om ett namn har ett tecken som saknas.
- Licens: typsnittet har bara "All rights reserved" (Typographer Mediengestaltung / Dieter Steffmann) i filen. Kontrollera villkoren innan modellen publiceras öppet.
- Provkörd i MakerWorld: alla fyra standardnamnen renderas utan fel.
- Fälla i SCAD: variabler på toppnivå räknas uppifrån och ned. Tabellen måste stå före koden som läser den, annars `len() ... undefined`.

## Libre-sensorlock: tydliga färgdetaljer med 0,4 mm munstycke — 2026-12-16 (rapport 20261216-180402)

- Bara användarskriptet `~/.config/omacad/scripts/libre_sensorlock.py` (backup `.bak-munstycke`), ingen appkod.
- **Orsak**: i Bambu Studio blev Jul-temats vita stjärnor klumpar med taggar.
  - Stjärnorna var 2,6 mm stora med spetsar smalare än munstycket.
  - `_clean` tog bara bort remsor under 0,3 mm (med spetsiga `mitre`-hörn). Nålspetsar blev därför kvar.
  - Text, prickar, polkagrisens gröna rand (0,7 mm) och fotbollens sömmar (0,6 mm) låg också vid eller under gränsen.
- **Lösning**:
  - Ny parameter `nozzle` (`Munstycke`, 0,4 mm, i Advanced). `_open` gör en morfologisk öppning med runda hörn på `LINE_FACTOR` 1,5 × munstycket (0,6 mm). Varje färgdetalj blir då minst 0,6 mm bred, och spetsar kapas till en rund ände.
  - `_bold_text` gör texten fetare i steg om 0,025 mm tills öppningen inte tar något streck (+0,2–0,3 mm). En snittbredd räckte inte: o:ets topp och d:ets stam försvann.
  - Smulor (< `CRUMB_AREA` 3 mm², avklippta från en större form, t.ex. en ring som bryts av texten) tas bort.
  - Öar av lockets färg som är smalare än `GAP_FACTOR` 1,25 × munstycket rakt igenom fylls av grannfärgen. Smala ändar av bredare glipor fylls inte, eftersom det gav nya nålspetsar.
  - Större motiv: Jul-flingor 3,8 mm (`R·0,74`), Snöflingans småstjärnor 2,8 mm (`R·0,60`, glipan mot grenarna var 0,41 mm), Stjärnhimmelns stjärnor ≥ 1,6 och prickar Ø1,0, polkagrisrand 0,9 och fotbollssömmar 0,8 mm.
  - `top_regions`/`printability` loggar för smala färgdetaljer i mm² och den bredaste glipa under en linje som är kvar.
- Kontroll:
  - 9 teman × (ingen, kort och lång text): 0,000 mm² färgdetalj under 0,6 mm, 0,0000 mm³ överlapp och 1 sammanhängande del. Förut var det upp till 40 mm² för smalt (polkagris) och 8 mm² för Jul.
  - Kvarvarande glipor ≤ 0,44 mm finns bara i bokstäver och spetsiga hörn.
  - `--check-script` OK (1,2 s), panelregeln (`_cut(dlg) == []` i Easy och Advanced) OK, och alla teman renderade ovanifrån.

## Libre-sensorlock: hullingar, hål i mitten och flerfärgade teman på den platta toppen — 2026-12-15 (rapport 20261215-185644)

- Bara nytt användarskript `~/.config/omacad/scripts/libre_sensorlock.py` (+ `libre_sensorlock.png`), ingen appkod.
- **Önskemål**: Björn importerade `Libre Style 2 plus cover.3mf` (ett lock till en FreeStyle Libre-sensor) och ville ha små hullingar på fyra ställen, ett 5 mm hål i mitten och flera teman i flera färger på den platta delen, men enfärgat där kantradien börjar.
- **Lösning**:
  - Locket är parametriskt med mått uppmätta ur 3MF-meshen: Ø31,2 × 5,4 mm, vägg och tak 0,5 mm, utvändig kantradie 2,0 mm (invändig 1,5 mm, samma centrum). `cover_profile` revolveras med toppen på `z = 0`, alltså i utskriftsläge. Volymen 581,63 mm³ stämmer med importens 581,41 mm³ (skillnaden är meshens grövre båge).
  - `barb`: `barbs` (4) hullingar på insidan vid öppningen, vridna `barb_angle` 45°. De är `barb_size` 0,3 mm höga och `barb_width` 4 mm breda, med 3 × höjden lång införingsramp från kanten, 0,2 mm platå och 45°-hake mot taket. Allt skrivs ut utan support.
  - `hole` 5 mm går genom taket. Runt hålet lämnas `HOLE_RIM` 0,6 mm i lockets färg.
  - Färgerna ligger bara inom `r_flat = R − kantradie` (13,6 mm), där både ut- och insidan är plana, och går `inlay_depth` 0,4 mm in från utsidan. Resten av taket och hela radien/väggen är lockets färg. Varje färg är en egen kropp med `part_of=lock`, så 3MF ger en filament per färg.
  - 9 teman i `THEMES`/`THEME_COLOURS`: Snöflinga, Stjärnhimmel, Blomma, Hjärtan, Polkagris, Fotboll, Måltavla, Jul och Enfärgad (bara text). Varje tema har upp till 3 mönsterfärger, och alla färger går att byta (`Temats färg` = temats val).
  - `text` böjs längs nederkanten eller överkanten (`arc_text`). Den krymps om den inte ryms på 180°, och mönstret viker undan 0,5 mm runt texten.
  - Allt speglas så att toppen läses rätt utifrån (den ligger mot plattan). Färgstrimlor under 0,3 mm tas bort (`_clean`, öppning som klipps mot originalet så att färger aldrig överlappar).
- Kontroll:
  - `--check-script` OK (0,5 s) och panelregeln (`_cut(dlg) == []` i Easy och Advanced) OK.
  - Alla 9 teman, med och utan text samt lång text på överkanten, ger 0,0000 mm³ överlapp mellan färgerna och 1 sammanhängande del.
  - Toppen är renderad utifrån och ett snitt genom hullingen är kontrollerat.

## By-ljuslykta: öppet hålrum mellan husen utan onödiga mellanväggar — 2026-12-15 (rapport 20261215-183006)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-oppenring`), ingen appkod.
- **Orsak**: `_party_wall_cuts` tunnade bara ut de dubbla sidoväggarna (`2 × wall`) till en gemensam mellanvägg av tjocklek `wall`, så 10 radiella mellanväggar inuti husringen skrevs ut i onödan (de syns aldrig utifrån och klyver dessutom ljusspridningen inuti husen).
- **Lösning**:
  - `_party_wall_cuts(cavities, wall)` (`shared_walls` = `Öppet mellan husen (utan mellanväggar)`, på som standard) tar nu bort hela den dolda mellanväggen under båda grannhusens innertak så husen bildar en enda sammanhängande ihålig ring.
  - Mot ytterfasaden stannar öppningen `cy1_t = min(cy1, y1 - 0.55 - max(0.85, 0.8·wall))` innanför husgränsernas 0,55 mm fasadspår så ytterväggen behåller full styrka bakom spåret.
  - Där ett hus reser sig över ett lägre grannhus kragar öppningen in i ≥ 45° (`slope_x = 1,08`) från det lägre husets takskal, så det högre husets fria yttervägg ovanför grannens tak vilar på en självbärande 45°-konsol med **0,00 mm²** extra överhäng (även på radiella gavlar där två lägre hus i rapporten hade takfot under snittplanet `z = 32,6 mm`).
  - Volym i rapportens lykta (10 hus, `wall = 1,2 mm`): `59,22 cm³` (dubbla väggar) → `55,25 cm³` (delade väggar) → **`51,61 cm³`** (öppet mellan husen, −13 % mot dubbla väggar / −6,6 % mot delade väggar); med standardvägg `1,8 mm` (12 hus): −11,3 cm³ (−13 %); med 24 hus: −21,2 cm³.
- Kontroll:
  - `--check-script` OK, panelregeln (`_cut(dlg) == []` i Easy och Advanced) OK.
  - 14 fall (rapportens inställningar, alla 6 presets, 6/8/12/24 hus, Harry Potter med torn & `wall = 1,2 mm`, extrema höjdsteg radiellt och tangentiellt): `Error.NoError`, 1 sammanhängande solid på `z = 0` och `0,00 mm²` extra överhäng > 45°.
  - Snittvyer renderade huvudlöst med xvfb + EGL.

## By-ljuslykta: en fönsterform per hus, grannhusen alltid olika — 2026-12-14 (Björns följdfråga till rapport 20261214-221411)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-perhus`), ingen appkod.
- **Önskemål**: alla fönster ska inte vara bågar. Ett hus ska ha likadana fönster, och husen bredvid ska ha en annan form.
- **Lösning**:
  - Formerna är nu bågar (`classic` segment, `arched` halvcirkel, `pointed` spetsbåge, `lancet` gotisk) och kantiga former (`peaked` 45°-gavel, `tear` droppform), plus `round` (oval).
  - `_crown(cx, hw, z_spring, kind, rise)` ger alltid ett enda krön. De kantiga formerna delas inte heller längre, utan sänks om de inte ryms.
  - `_pick_window_pool` ger minst tre olika former per val, så regeln kan alltid uppfyllas.
  - `_house_window_shapes` väljer en form per hus runt ringen, där varje hus skiljer sig från föregående hus. Det sista huset skiljer sig också från det första.
  - Valet görs ur en egen slumpström (`seed·6151+29`), så hus, spröjs och trappor blir som förut.
  - `_generate_house_specs` sätter `primary_win`/`upper_win`/`top_win`/`attic_win` till husets form. Torn, burspråk, utbyggnader och takkupor följer också husets form (förut byttes de).
- Kontroll:
  - Grannregeln håller för alla 6 val × 3 stilar × 6–24 hus × 30 frön.
  - 7 körningar (rapportens inställningar plus 3 stilar × 2 blandningar): `NoError`, 1 del och `z = 0`.
  - `--check-script` OK och render med xvfb + EGL.

## By-ljuslykta: fönster och dörrar får riktiga bågar i stället för spetsar — 2026-12-14 (rapport 20261214-221411)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-bagar`), ingen appkod.
- **Önskemål**: Björn gillade inte de spetsiga 45°-krönen, och särskilt inte de breda fönstren där krönet delades i flera små spetsar med en romb emellan. Han ville ha bågar.
- **Lösning**:
  - `_crown(cx, hw, z_spring, rise)` ritar nu en enda äkta cirkelbåge. Med `rise ≤ hw` blir den segment- eller halvcirkelbåge, med `rise > hw` en spetsbåge av två cirkelbågar.
  - `_arched_opening` delar aldrig krönet längre. Är bågen för hög för öppningen sänks den (spets → rund → segment, högst `CROWN_SHARE` 0,6 av höjden).
  - Formerna: `classic` = låg segmentbåge, `arched` = halvcirkel, `peaked` = lätt spetsbåge (1,3·hw), `lancet` = liksidig gotisk båge och `round` = hel oval.
  - Avvägning: bågens flacka topp är en kort brygga över öppningen (≤ ca 4 mm på fönstren, upp till ca 8 mm på de breda bottenvåningsfönstren). Det skrivs ut utan support, men regeln "varje kant ≥ 45°" från droppformen gäller inte längre för fönstertopparna.
- Kontroll:
  - `--check-script` OK.
  - 9 fall (3 stilar × frö 7/14/21): `NoError`, 1 sammanhängande del och `z = 0`.
  - Rapportens inställningar renderades med xvfb + EGL.

## By-ljuslykta: ingen rund kant framför husen, trappor till marken, väggytor och olika takpannor — 2026-12-14 (rapport 20261214-210201)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-ytor`), ingen appkod.
- **Orsak**:
  1. Den "lustiga kanten" var bottenplattan: en rund skiva (`r_in + 0,92·djup + plaza`) med 45°-fas under, som stack ut som en skära med varierande bredd framför de raka fasaderna.
  2. Dörrtrapporna byggdes från plattans ovansida (`z_ground = base_h`). De nådde aldrig marken och fick sneda 45°-undersidor där de stack ut förbi plattans kant.
  3. Med takspira utan balkong (`_roof_ridge_spirelet`) började konen exakt på kragens ovansida. Två ytor som bara nuddar blir två kroppar, så spirtoppen (29–36 mm³) kastades tyst. Felet fanns före den här ändringen (HP-stil, frö 7 och 21).
- **Lösning**:
  - `_build_base_and_cup(r_inner, r_outer_base, …)`: plattan slutar halvvägs in under det grundaste huset, så den syns bara som golv på innergården. Husen står direkt på byggplattan.
  - Dörrtrapporna byggs från `z = 0`, och `DOOR_RISE` 1,2 mm lägger till steg vid behov.
  - Spirkonen går 0,1 mm in i kragen.
  - Ny parameter `wall_texture` (`Väggarnas yta`): blandad per hus, puts, tegel, stående panel eller slät.
    - `_facade_finish` bygger sockel med 45°-avfasad topp och hörnkedjor (växelvis 2,2/1,4 mm, med 45°-undersida).
    - Våningsband läggs bara i Klassisk julby, och bara där glappet mellan fönsterbågen och nästa fönsterbleck räcker.
    - Bottenvåningen blir rusticerad. Tegel läggs i förband, och panelen får stående bräder.
    - Fogarna är 0,4 mm höga (två lager), 0,5 mm breda (> munstycket) och 0,35 mm djupa. De skärs bara ur husets skal (`add_parts[0]`), så fönster, dörrar, trappor och torn förblir hela.
    - Våningsband och hörnkedjor stannar före dörr, torn och burspråk (`_keep_out`).
  - Ny parameter `tile_mix` (`Takpannor: sort`): `_tile_solid` ger enkupigt tegel, bävertegel (rundade), skiffer (mindre och tätare), munk-nunne (kupade ribbor) eller spetsiga spån.
  - Alla stenar vilar på 45° (Björns följdfråga):
    - De liggande fogarna (`_joint_grid`) har plant golv och 45°-tak, och panelspåren har 45°-topp.
    - `_band`, fönsterblecken (`_window_frame_relief`) och korsvirkesbanden (`_wizard_timber_framing`) har 45°-undersidan förlängd in i väggen. Där ett spår går under dem blev annars den platta botten inne i väggen synlig.
    - Överhäng brantare än 45° (inte på `z = 0`): tegel 2 990 → 1 470 mm², puts 1 728 → 1 469 mm², slät 1 462 mm². Det som är kvar är fönster- och dörröppningarnas valvhjässor och överliggare, alltså korta bryggor, inte stenar.
  - Spetsiga fönster- och dörrbågar (Björn, backup `.bak-droppform`): `_window_opening_profile` bygger alla överkanter med `_crown`/`_arched_opening`, så varje kant stiger minst 45°.
    - Raka fönster får en 45°-gavel, spetsbågar raka 45°-sidor och rundbågar droppform (halvellips upp till 45°-tangenten, sedan rakt till en spets).
    - Lansettfönster blir en liksidig gotisk båge, och runda fönster får droppformad topp.
    - Ryms inte spetsen inom `CROWN_SHARE` 65 % av höjden blir det flera bågar sida vid sida; spröjsen hamnar i dalarna.
  - Takfoten på gavelhusen (`_roof_cap_radial`) byggs i tre delar: bakre utsticket, mellan väggarna och främre utsticket. Konsolen går 0,5 mm djupare än utsticket. Ett enda skal över det kilformade huset vred takfoten till 31–40°.
  - Innertaken i ihåliga hus fick faktor 0,6 i stället för 0,54. Mätningen visade dock att de 44°-ytor jag sökte satt i takfoten, inte i innertaken.
  - Överhäng brantare än 45° i standardlyktan: 1 462 → 470 mm². Kvar är 433 mm² plana bryggor (spröjsens tvärpinnar, ca 3–4 mm spann) och 37 mm² små ytor mellan 30 och 45°.
  - Stil och takpanna väljs per hus ur en egen slumpström (`seed·7919+101`), så hus, fönster och trappor blir som förut. Grannhus får alltid olika sort (`_pick_varied`).
- Kontroll:
  - 18 fall (3 stilar × 5 yt-/takval, bottentjocklek 2–10 mm, svängda trappor med 6 steg, relief/massiv/bara tröskel): `NoError`, `z = 0` och inga lösa bitar över 0,01 mm³.
  - `--check-script` OK, panelregeln (`_cut(dlg) == []` i Easy och Advanced) OK.
  - Bilderna kontrollerades med xvfb + EGL.

## By-ljuslykta: tornets spiraltrappa går dörr till dörr, spiran fri från kreneleringen — 2026-12-14 (rapport 20261214-204445)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-spiraltrappa`), ingen appkod.
- **Orsak**:
  1. Tornet står till 28 % av radien inne i fasaden, men `_turret_spiral_stairs` svepte 195–310°, så trappan började och slutade inne i husväggen. Den var byggd av lösa block med ett eget räcke per steg.
  2. Med väktargång låg spirans kon (`z_roof0 = z_eave + 0,65`) nere i kreneleringen, så tinnarna stack ut genom konens undersida. Takfotsringen var dessutom 51° (> 45°).
  3. Kroken spira (`crooked`) stod bara kant i kant på takfoten (samma plan z), så den blev en lös bit som skriptet tyst kastade (redan före rättningen).
- **Lösning**:
  - `_turret_spiral_stairs(cx, cy, r, y_face, z_end, z_min)` håller sig inom tornets fria båge framför fasaden (`y_face` = `y1_upper` skickas nu in). Den börjar på en avsats med dörr (`_turret_door`, spetsbåge med nisch och blad) vid den inre flanken mot den släta fasaden och slutar på en avsats med dörr vid den yttre flanken, en dörrhöjd under väktargången eller takfoten. Undersidan är en sammanhängande sluttande 45°-konsol (`STAIR_SLAB`) och räcket en sammanhängande sluttande ledstång. Steget är `STAIR_RISE` 1,2 × `STAIR_TREAD` 1,3 mm.
  - Med väktargång fortsätter tornet som en trumma upp till `z_eave + 2,2` (över tinnarna), och spiran börjar där. Takfoten har ≤ 45° undersida och går 0,1 mm in i spiran.
  - Tornets konsol lutar in i fasaden (ett hörntorn på konsol) under en profilerad ring, i stället för en nedåtriktad spets. Tornfönstret ligger under trappan.
- Kontroll:
  - `--check-script` OK.
  - 21 fall (alla `spire_stairs` × 3 frön i Harry Potter-stil plus Klassisk och Vikinga): `NoError`, `z = 0` och inga lösa bitar med volym (förut 79–181 mm³ lösa spirtoppar). Kvar finns bara gamla nollvolymsflisor, som skriptet redan sorterar bort.
  - Bilderna kontrollerades med xvfb + EGL.

## By-ljuslykta: ställbar höjd på det kortaste huset — 2026-12-14 (rapport 20261214-203709)

- Bara användarskriptet `~/.config/omacad/scripts/by_ljuslykta_hus.py` (backup `.bak-lagsta`), ingen appkod.
- **Önskemål**: kunna ställa in även det kortaste husets höjd (förut bara högsta + höjdvariation i %).
- **Lösning**: ny parameter `min_height` (`Lägsta husets höjd`, i Easy-läget, 0 = auto som förut). `_rescale_heights` mappar husens `h_total` linjärt efter att `_generate_house_specs` slumpat allt annat, så kortaste = `min_height` exakt, högsta behåller sin höjd och alla andra val (torn, takkupor, fönster, trappor) blir identiska med auto-läget. Med variation 0 ger stilens höjdmönster ordningen. `run` klämmer värdet till `MIN_HOUSE_HEIGHT` 18 mm … högsta höjden via `ctx.adjust`.
- Kontroll: alla 3 stilar × (0/20/25/30/45 mm, variation 0/28/45 %) ger exakt min-höjd, oförändrade övriga val, 1 solid på `z = 0`; `--check-script` OK; panelregeln (`_cut(dlg) == []`).

## By-ljuslykta: parametriskt skript med Klassisk julby, Vikingaby & Harry Potter-stil — 2026-12-14 (rapport 20261214-190440)

- Bara nytt användarskript `~/.config/omacad/scripts/by_ljuslykta_hus.py` (+ förhandsvisningsbild `by_ljuslykta_hus.png`), ingen appkod.
- **Önskemål**: återskapa en importerad ComfyUI-mesh (`ComfyUI_00039.glb`, 700k trianglar, krans av 12 små hus runt en värmeljushållare) som ett rent, 3D-utskrivbart parametriskt Omacad-skript, med valbar **Klassisk julby** (standard), **Vikingaby** och **Harry Potter-stil**.
- **Lösning**:
  - `by_ljuslykta_hus.py` (`By-ljuslykta – ring av små hus`): bottenplatta med integrerad värmeljuskopp (`candle_diameter`, standard 42 mm, fasad kant) omgiven av en tät ring av `houses` (6–24, standard 12) kilformade små hus med varierande höjd (`height_variation`), bredd och djup.
  - `village_style` (`Arkitekturstil`, + 6 presets):
    - *Klassisk julby* (standard): småstadshus med takpannor, skorstenar, takkupor, dörrar och 4-rutiga spröjsfönster.
    - *Vikingaby*: branta stavkyrko-/mjödhallstak i två nivåer med utskurna drakhuvuden och korsade vindskidor på gavlarna, tandad nockkam, rököppningar (*ljore*), spetsiga stavspån, X-timmerband, järnbeslagna portar och runda vikingasköldar på väggarna.
    - *Harry Potter-stil*: smala höga hus i Diagongränden-/Hogsmeade-stil med överkragande övervåningar på 45°-konsoler, korsvirke, åttkantiga hörntorn med häxhattsspiror, utskjutande burspråk, sneda skorstenar med skorstenspipor och spetsbågiga/diagonalspröjsade fönster.
  - Alla utstick, överkragningar, fönsterbleck, takfötter och ihåliga innertak (`hollow_houses`) lutar ≤ 45° från lodlinjen så hela lyktan skrivs ut i ett stycke utan support.
- Kontroll: `app.py --check-script` OK (`1,5 s`), 14 parameterfall över alla 3 stilar och presets (6–16 hus, täta/ihåliga) med `Error.NoError` och 1 sammanhängande solid på `z = 0`, samt panelregeln (`_cut(dlg) == []` i både Easy och Advanced).

## B-rep fillet/chamfer i hjälpprocess: OpenCascade-krasch tar inte ned appen — 2026-12-13 (0.9.9.80.283, coredump PID 2134501)

- **Orsak**: `BRepFilletAPI_MakeFillet.Build` (OCP 8.0.1) segfaultar (SIGSEGV i `Geom2dAdaptor_Curve::EvalD1` via `BRepBlend_SurfRstConstRad`) i stället för att misslyckas: låda 50×50×25, Shell 2 mm med öppen topp, fillet på en övre ytterkant med r = 2 mm = väggen. Fillet-panelens live-förhandsvisning anropar det direkt vid kantklicket, och en segfault går inte att fånga i Python, så appen dog (två gånger samma dag, 12:38 och 13:42).
- **Lösning**: `omacad/model/brep/isolated.py`: en långlivad hjälpprocess (`multiprocessing` spawn, handskakning vid start, värms upp i `brep.warm_up`). Formen skickas som BinTools-bytes, kanterna som index i `rounding.edges`-ordning. `rounding.fillet`/`chamfer` går via `isolated.run`; själva OpenCascade-anropen heter nu `fillet_here`/`chamfer_here`. Dör processen blir det `OcctCrashed` (RuntimeError), så `FilletFeature._execute_brep` faller tillbaka på mesh-verktygen och loggar "OpenCascade crashed"; nästa anrop startar en ny process (~0,7 s). Hänger den i mer än `TIMEOUT` (120 s) dödas den. Går processen inte att starta alls körs allt i appen som förut (`_no_helper`), och `app.py --selftest` larmar då, så CI:s Windows-exe upptäcker en trasig start. `app.py` anropar `multiprocessing.freeze_support()` (krävs i den frusna exe:n). `OMACAD_BREP_INPROCESS=1` = gamla sättet (för gdb).
- Test: `tests/test_brep_isolated.py` (exakta kraschen fångas, hjälpprocessen startar om, fallback till mesh i `FilletFeature`, samma resultat i och utanför processen, fallback när processen inte kan starta). Med `OMACAD_BREP_INPROCESS=1` kraschar kraschtestet pytest, alltså återskapar det felet.

## Make a lid: mjuka övergångar utan trappsteg på hålrum, hullingar och spår — 2026-12-13 (0.9.9.80.282, rapport 20261213-125229)

- **Orsak**: både `LidFeature._follow` (hålrummet som följer lådans fillet/chamfer) och `LidFeature._staircase` (hullingar + spåret i lådan) staplade 0,1 mm höga vertikala `extrude`-lager ovanpå varandra, så snedställda och rundade ytor blev 90°-trappsteg med synliga kantlinjer på varje nivå.
- **Lösning**:
  - `LidFeature._follow` (`omacad/model/features/lid.py`): samplar konturen adaptivt uppifrån och skinnar hålrummet mjukt med `loft_solid` (smälter in `GRIP_ROOT` i kjol/tak), så fasade kanter får släta plan och rundade kanter en kontinuerlig mjuk radie utan trappstegskanter.
  - `LidFeature._staircase` (`omacad/model/features/lid.py`): sveper greppets/spårets 2D-tvärsnitt längs konturens sidor med exakt girade hörnplan (`trim_by_plane` med enhetsnormal) i stället för trappstegslager.
  - Test: `test_cavity_and_grip_transitions_are_smooth_without_staircase_terraces` i `tests/test_lid_follow_edges.py`.

## Make a lid: hålrummet följer lådans fillet/chamfer — 2026-12-13 (0.9.9.80.281, rapport 20261213-123132)

- **Orsak**: lockets hålrum var konturen (hela överlappets projektion + spel) extruderad rakt upp till taket, så en rundad/fasad lådkant lämnade en fyrkantig spalt under taket.
- **Lösning**: `LidFeature.follow_edges` (sparas, gamla filer `False`, panelens kryssruta "Follow the rim's fillet / chamfer" på som standard). `_follow` fyller hålrummet uppifrån i `FOLLOW_STEP` 0,1 mm-lager: lagret `[z0, z0+h]` = `inside` minus (fylld kontur av kroppen ovanför `z0 − spel`) + spel (rund offset). Konturen ovanför växer nedåt, så hålrummet är monotont och locket glider fortfarande rakt på; slutar när inget mer fylls. `_outline` = projektionen med stängda hål. Test: `tests/test_lid_follow_edges.py` (rapportens låda i `tests/data/lid_follow_box.omacad`, fillet + chamfer, 0 mm³ överlapp).

## Väderstad-lykta: stjärnorna som egen färgdel i 3MF + SCAD-version för MakerWorld — 2026-12-13 (rapport 20261213-070926)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (backup `.bak-stjarnor`), ingen appkod.
- **Önskemål**: hörnstjärnorna (Stjärnhimmel) och julstjärnorna vid texten i en annan färg i 3MF.
- **Lösning**: ny parameter `star_colour` (`Färg: stjärnor (hörn + text)`, standard `Guld`; `Samma som motiv/text` = gamla beteendet). `text_logo` ger `(plate, openings, stars)` och overlays är nu 3-tupler; `panel_lattice` lägger hörndekoren i `accent_out` (inte i motivet) när `film_pieces(star_part=True)`; `film_pieces` samlar hörndekor + textstjärnor (tagna ur `gul`) i nyckeln `stjarna`, och `_barbs` har paren `stjarna`→`film` och `stjarna`→`logga` (exakt). Kroppen heter `<namn> stjärnor`, `part_of=film`, så 3MF ger den egen filament (verifierat: extruder 3 i `model_settings.config`).
- Kontroll: 9 fall (rapportens Junilie, utan egen färg, hörn i filmfärg, monterad, Väderstad-loggan, 3 väggar, liten i panel + Grangirlang, 2 delar panorama, ljusstencil) med 0,0000 mm³ överlapp och 1 enhet per filmdel; `--check-script` OK.
- SCAD-port för MakerWorld Parametric Model Maker: `~/Projects/Färdiga STL-STEP filer/Liten lykta (Junilie) makerworld.scad` (text + stjärnor, 4 motiv, hörnstjärnor, `color()` per del med `// color`-parametrar, mittlager-hullingar, laxstjärtar, L-spår/vridlås, ringar, värmeljushållare). OpenSCAD finns inte lokalt, så den är **inte körd** här.

## Skiss-fillet på nästan stängt hörn + snäpp vid 90°-inferens — 2026-12-12 (0.9.9.80.280, rapport 20261212-224048)

- **Orsak**:
  1. När sista linjen (`line_5`) drogs tillbaka mot startpunkten (`line_1.p1`) var den nästan 90° mot `line_4`; när musen låg strax utanför `snap_distance` (~0,55 mm) från `line_1.p1` kombinerade `SketchSnapper` `90°`-vinkelsnäpp med vertikal inferenslinje (`_infer`) från `line_1.p1` och satte punkten på skärningen `0,043 mm` under `line_1.p1` i stället för på själva ändpunkten.
  2. `Sketch.find_corners`, `Sketch.fillet_corner` och `chamfer_plan` krävde `< 1e-3 mm` mellan ändpunkterna, så ett nästan stängt hörn med `0,043 mm` glipa varken hittades vid hovring eller kunde rundas genom att klicka på de två linjerna.
- **Lösning**:
  - `SketchSnapper` (`omacad/model/sketch_snap.py`): om en `ANGLE`/`ORTHO_H`/`ORTHO_V`/`INFER`-skärning hamnar inom `snap_distance` från en befintlig ändpunkt snäpper den direkt till `ENDPOINT`.
  - `Sketch.find_corners` & `Sketch.fillet_corner` (`omacad/model/sketch_editing.py`), `corner_point` (`omacad/model/sketch_fillet_curves.py`, nu även linje–linje utifrån varje ändes egen riktning) samt `chamfer_plan` (`omacad/model/sketch_extend.py`): två fria ändar inom `NEAR_CORNER_TOL = 0,5 mm` som möts i vinkel räknas som ett hörn vid sin sanna skärningspunkt `V` och rundas/fasas längs linjernas ursprungliga riktningar så konturen sluts utan knick.
  - Tester: `test_near_miss_open_corner_is_found_and_filleted_from_true_intersection` i `tests/test_sketch_fillet_multi_click.py` och `test_angle_inference_landing_within_snap_distance_of_endpoint_snaps_to_endpoint` i `tests/test_sketch_inference.py`.

## Väderstad-lykta: avklippta snabbknappar och för långa val — 2026-12-12 (rapport 20261212-210609)

- Rapporten gjordes på 0.9.9.80.277; snabbknapparna (*Tema: …*) rättades redan i 0.9.9.80.279 (`ScriptParamsDialog._layout_presets`). Kontroll med det riktiga skriptet dockat: alla 10 knappar får plats (breda får hel rad).
- Samma kontroll hittade en avklippt combo: `multi_theme_mode` hade valet `Tre separata filmväggar (3 utbytbara skärmar)` (behöver 414 px, panelen har 330). Bara skriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` ändrat (backup `.bak-kortval`): valen heter nu `Olika teman per sida (3 sidor)` och `Tre separata filmväggar` (skriptet läser dem med `startswith`, så logiken är oförändrad). `tests/test_panel_rule.py` grönt, `--check-script` OK.

## Snabbknappar i skriptpanelen aldrig avklippta + olika texter per filmvägg — 2026-12-12 (0.9.9.80.279)

- **Orsak (snabbknappar)**: `ScriptParamsDialog` (`omacad/ui/scripts_ui.py`) lade alltid `PRESETS`-knappar i 2 (eller 3) kolumner (`~162 px`/knapp i sidopanelen), så knappar med längre etiketter (`194–265 px`) klipptes; `tests/test_panel_rule.py` kontrollerade heller inte `QPushButton`.
- **Lösning (appkod)**: `ScriptParamsDialog._layout_presets` (anropas i `__init__` och igen från `auto_pair_rows` när panelens QSS är satt) packar korta knappar 2 (eller 3) i bredd men ger varje knapp bredare än halva panelen en hel rad (`columnSpan=2`). `QPushButton` tillagd i `_cut(dlg)` + regressionstest `test_script_preset_buttons_never_cut_text` i `tests/test_panel_rule.py`.
- **Lösning (`~/.config/omacad/scripts/vaderstad_lykta_platt.py`)**: nya parametrar `logo_text_2` (`Egen text (vägg 2)`) och `logo_text_3` (`Egen text (vägg 3)`): tom = ärver vägg 1, `-` = ingen text/logga på den väggen, annars egen text på respektive vägg i *Tre separata filmväggar* (och per sida i *Liten i varje panel*). Preseten *Tema: 3 separata filmväggar* sätter nu tre olika texter (*God Jul*, *Gott Nytt År*, *Merry Christmas*).

## Snabbare skriptförhandsvisning/rendering + Väderstad-lykta med 3 väggar/teman — 2026-12-12 (0.9.9.80.278)

- **Orsak (prestanda)**:
  1. `preview_run` (`omacad/scripting/runner.py`) körde `undoable(...)` på ett tillfälligt `Document()`, vilket gjorde full `analyse_bodies` (ytor, loop-kanter, cirkelkanter och mjuka normaler: **20,9 s av 25,9 s**) på kroppar som sedan kastades bort.
  2. `_render_preview_mesh` (`omacad/ui/viewport/render_mixin.py`) saknade GPU-VAO/VBO-cache och byggde om + laddade upp trianglar och tjocka kantlinjer på varje `paintGL`.
  3. `_loop_edges` (`faces_edges.py`) och `_flat_triangles` (`kernel.py`) hade Python-loopar över 100k+ triangelpar, och `vaderstad_lykta_platt.py` saknade topologisk förenkling i flerfärgsläget + hade `quad_segs=16` på mittlagrets hullingar (`226 846` trianglar).
- **Lösning (appkod)**:
  - `run_script(..., preview=True)` + `ScriptContext.preview`: hoppar över snapshot och `analyse_bodies` på det temporära preview-dokumentet (lat analys fungerar fortfarande om skriptet läser `.edges`).
  - `_preview_gpu_cache` i `Viewport3D` / `render_preview`: cachar VAO/VBO för preview-soliden och dess tjocka kantlinjer precis som `_body_gpu_cache`.
  - Vektoriserad NumPy i `_loop_edges` och `_flat_triangles`.
  - Test: `tests/test_script_adjust.py::test_preview_run_skips_eager_body_analysis_and_sets_preview_flag`.
- **Lösning (`~/.config/omacad/scripts/vaderstad_lykta_platt.py`)**:
  - Topologisk förenkling med `shapely.coverage_simplify` över alla färgregioner (`0,03` / `0,04 mm`, bevarar `0,0000 mm³` överlapp), `quad_segs=4` på mittlagrets hullingar och hoppar över 3D-kontrollunionen under `ctx.preview` → förhandsvisning **25,9 s → 2,16 s** (~12× snabbare), full körning inkl. analys **25,9 s → 4,70 s** (~5,5× snabbare) och **~60k–96k** trianglar i stället för **227k**.
  - Nytt val `multi_theme_mode` (`Temaläge (flera väggar)`): `Ett tema (standard)`, `Olika teman per sida (1 lykta, 3 sidor)` och `Tre separata filmväggar (3 utbytbara skärmar)` med `motif_2`/`frame_theme_2`/`flake_colour_2` och `motif_3`/`frame_theme_3`/`flake_colour_3`, plus `Logga = Ingen (bara julmotiv)` och 2 nya presets.
  - Kontroll: `check_script` OK (`rc=0`), både 3 sidor på 1 lykta (med/utan logga, 3 motivfärger) och 3 separata filmväggar (platt/monterad) med `0,0000 mm³` överlapp.

## Väderstad-lykta: tjockare linjer för Handskriven (Script) — 2026-12-12 (rapport 20261212-202526)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py`, ingen appkod.
- **Orsak**: `TEXT_FONTS["Handskriven (Script)"]` använde `Honey Script` med `bold=False` (`HoneyScript-Light`, snittbredd ~0,49 mm och bara 22 % > 0,4 mm för 16 mm text), och flerfärgad text fick ingen extra marginal i `text_logo`, så munstycket (0,4 mm) inte fyllde de tunna strecken och röd platta blödde in i det vita.
- **Lösning**: `bold=True` (`HoneyScript-SemiBold`, snittbredd 0,77 mm) i `TEXT_FONTS`, plus `letters.buffer(0.12, join_style=1, quad_segs=8)` i `text_logo` för `Handskriven (Script)` i flerfärgsläge (snittbredd ~1,05 mm, 62 % > 0,4 mm, med öppna hål i `e`/`a`).
- Kontroll: `check_script` OK (`rc=0`), 6 testfall (`Merry Christmas`, `God Jul`, liten i varje panel, två stora loggor, ljusstencil, standard Väderstad) utan fel.

## IKEA-lampa (Ø75×147): polkagris-skärm som platt film + vridlås — 2026-12-12 (rapport 20261212-183301)

- Bara nytt användarskript `~/.config/omacad/scripts/ikea_lampa_polkagris.py`, ingen appkod.
- **Lösning**:
  - Samma princip som `vaderstad_lykta_platt.py`: 0,6 mm platt film (1–3 delar med laxstjärtsfogar; standard 2 delar ca 120 × 147 mm som ryms på en Bambu P1S-platta) som rullas ihop och låses med bajonett/vridlås i botten- och toppring.
  - Måttanpassat för Ø75 mm × 147 mm cylinderlampa (`lamp_diameter=75.0`, `lamp_clearance=1.0` → inner-Ø76 mm, `height=147.0`).
  - Sömlöst spiralmönster (`_polkagris_stripes`) som möts exakt runt omkretsen och över skarvar: `Klassisk polkagris (bred + smal rand)`, `Enkla ränder (50/50)`, `Trippelfärg (röd / vit / grön)` och `Röd med vita ränder`, med ställbart antal spiraler, vinkel och riktning (`Höger`/`Vänster`).
  - Hullingar i mittlagret (`_barbs`, 0,2–0,4 mm) låser ränderna i grundfilmen utan överlapp.
  - Bottenring med valbar öppning (`Öppen ring (sladd/brytare)`, `Ring med kant (stöd)`, `Hel botten`) och toppring (`Slät`, `Bågar (klassisk)`, `Krona (spetsig)`).
- Kontroll: `--check-script` OK (`0.73 s`), 12 testfall (platt/monterad, alla 4 mönsterstilar, 1–3 delar, höger/vänster, ringvarianter) med `0.0000 mm³` överlapp och 1 sammanhängande del per filmdel.

## Väderstad-lykta: ramteman, panoramascen, färgade hörn, toppring & fler julmotiv — 2026-12-12 (rapport 20261212-171524)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (backup `.bak-tema`), ingen appkod.
- **Lösning**:
  - `frame_theme` (`Mönstertema (ram)`): `Klassisk (krusiduller)` (standard), `Gotisk båge (kyrkfönster)`, `Stjärnhimmel`, `Grangirlang` och `Minimalistisk` för både logg- och motivpaneler.
  - `back_layout` (`Bakstycke`): `Enskilda paneler` (standard) eller `Panoramascen (bred)` (`_panorama_scene`: sammanhängande bred scen över angränsande bakpaneler per filmdel).
  - `accent_corners` (`Hörndekor (färg)`): `Samma som filmen` eller `Motivets färg` (hörnstjärnor, kulor och gotiska rosetter blir egna färgdelar med mittlager-hullingar; `_barbs` validerar mellanresultat med `_area` för att undvika GEOS-topologifel).
  - `top_edge` (`Toppringens kant`): `Bågar (klassisk)`, `Krona (spetsig)`, `Stjärnspetsar` eller `Slät`.
  - Nya motiv i `MOTIFS`: `Julkrubba`, `Julängel`, `Julklockor`, `Ren`, `Tomtesläde`, `Snögubbe`, `Pepparkakshus`, `Adventsljusstake` och `Kyrka`.
  - 4 färdiga tema-presets i `PRESETS` (*Julkrubba Röd/Vit Gotisk*, *Stjärnhimmel Blå/Guld*, *Julgran Mörkgrön/Guld/Röd*, *Klassisk Väderstad*).
- Kontroll: `--check-script` OK, 30 testfall för nya motiv/panorama/hörnfärg/toppring + alla 4 tema-presets med `≤ 0,0043 mm³` överlapp och 1 sammanhängande del per filmdel.

## Väderstad-lykta: flera julmotiv (bakstycken) och fler färger — 2026-12-12 (rapport 20261212-165330)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py`, ingen appkod.
- **Lösning**: ny parameter `motif` (`Julmotiv (bakstycke)`) med sex motiv i `MOTIFS`: `Snöflinga` (standard), `Julgran` (`_christmas_tree`), `Julstjärna` (`_christmas_star`), `Julkula` (`_ornament`), `Julhjärta` (`_christmas_heart`) och `Järnek` (`_holly`), alla anslutna till medaljongringen med egna ljusöppningar. `flakes` (`Motivets färg`) bytte text till `Egen färg (separat del)` / `Samma färg som filmen` (bakåtkompatibel med `"Vita (egen färg)"`), och `flake_colour` (`Färg: julmotiv (bakstycke)`) kan nu väljas fritt (t.ex. `Grön` eller `Mörkgrön`). `COLOURS` utökades med `Mörkgrön`, `Ljusgrön`, `Vinröd`, `Isblå`, `Koppar` och `Beige`. `_barbs` skär nu `skin` mot `mid[parent]` så två barn (`vit` och `logga`) aldrig tar samma mittlager-remsa (fixade `0,27 mm³` överlapp på `Julstjärna`), och `_area`/`slabs` reparerar med `shapely.make_valid` vid behov. Kontroll: `--check-script` OK och 22 fall (alla 6 motiv × Ø60 `Egen text`/Ø82 `Väderstad-loggan`/en färg, Ø225 3 delar, `Monterad`) med ≤ `0,0001 mm³` överlapp och 1 enhet per filmdel.

## Väderstad-lykta: "God Jul" i skrivstil – överlappande bokstäver, mjuk platta och julstjärnor — 2026-12-12 (rapport 20261212-162441)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (backup `.bak-godjul`), ingen appkod.
- **Orsak**: `_text_polys` förenklade Qt-sökvägen med standardregeln OddEven, så där skrivstilens bokstäver överlappar (d/o, l/u i "God Jul") blev det hål i texten: plattans röda färg syntes i stället för vitt. Plattan var en fast rundad rektangel runt hela textrutan (85×31 mm), stor och fyrkantig.
- **Lösning**: `path.setFillRule(WindingFill)` före `simplified()` (överlapp slås ihop). Plattan för stor text = texten (+ stjärnor) buffrad med marginal och stängd med en bred rund buffert (`c = max(rib, 0,35·höjd)`), så den följer texten som ett mjukt moln. Ny parameter `text_deco` (`Julstjärnor` standard / `Ingen`): två stora och två små femuddiga stjärnor (`_star`, rundade spetsar, radie `STAR` 0,25 × bokstavshöjd) i textens färg på var sida; texten krymps så text + stjärnor ryms i samma bredd. Kontroll: `--check-script` OK, 8 fall (skrivstil/sans/kalligrafi, med/utan stjärnor, stencil, två loggor 120 mm/2 delar, monterad, liten i panel) med 0 mm³ överlapp och en enhet per filmdel.

## Väderstad-lykta: egen text med typsnitt, centrering och flerfärg — 2026-12-12 (rapport 20261212-161729)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (backup `.bak-egentext`), ingen appkod.
- **Orsak**: `Egen text` hade hårdkodat `Arial` fet kursiv, använde inte `overlays` i `En stor logga`/`Två stora loggor` (hamnade i vänstra panelen `k == 0` i stället för mitt på remsan `L/2`), och `two_colour` var spärrat till `brand` så egen text alltid blev ljusstencil.
- **Lösning**: ny parameter `logo_font` (`TEXT_FONTS` med 9 installerade typsnitt: sans, serif, Bookman, Chancery, Honey Script, Condensed, Mono); `_text_polys` centrerar nu exakt på polygonernas `bounds`; `text_logo` skapar `(plate, holes)` för `overlays` i både stora lägen (centrerat på `L/2` respektive `L/4, 3L/4`) och panellägen; `two_colour` gäller nu även `Egen text` så `plate_colour` och `logo_colour` med hullingar fungerar likadant som Väderstad-loggan (och ljusstencil använder `_stencil`). Kontroll: användarens fall (`L/2 = 95,19`, `gul_cx = 95,19`, `H/2 = 35,00`, `gul_cy = 35,00`), alla 9 typsnitt och alla 4×2 placerings-/färglägen med `clash = 0,0000 mm³` och 1 sammanhängande del per filmdel.

## Väderstad-lykta: loggans text flöt ut på liten lykta — 2026-12-12 (rapport 20261212-121442)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (backup `.bak-rentext`), ingen appkod.
- **Orsak**: `_barbs` gav föräldrens svarta remsor tunnare än `BARB_WALL` (1,0 mm) intill barnet till barnet i *alla* lager. För `gul` → `logga` var det mellanrummen mellan bokstäverna, kring Ä-prickarna och i bokstävernas hål, som på en liten logga (86 mm, bokstäver 7,7 mm) är < 1 mm: gult växte 10,7 mm² ut i synliga lager och texten flöt ihop.
- **Lösning**: paret `gul`/`logga` har `exact=True`, så de gula ytterlagren blir exakt loggans former; hullingen (0,5 mm) och tunna remsor till barnet gäller bara mittlagret. Film/vit/logga oförändrade. Kontroll: Ø45/60/82 mm, gult ytterlager = inlägg (0,0 mm² tillväxt), överlapp 0, alla delar en enhet per filmdel.

## Väderstad-lykta: friställd loggplatta, egen färg per del och hullingar mellan alla delar — 2026-12-12 (rapport 20261212-111555)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (backup `.bak-friloggan`), ingen appkod.
- **Önskemål**: kunna färga alla delar separat, loggan friställd från spetsmönstret, och hullingar så att allt hålls ihop.
- **Lösning**: `film_pieces` ger nu `[(x0, {nyckel: (ytterlager, mittlager)})]` med `film`, `logga` (loggans svarta platta = plattorna − gult − skarvzoner, dragen ur filmen), `gul` och `vit`. `_barbs` gör mittlagrets hullingar generella: barnet når in i föräldern (`vit`/`logga` → `film` med `min(2,2, max(0,8, rib − 1,0))` mm, `gul` → `logga` med 0,5 mm) och lämnar `BARB_WALL` 1,0 mm. Föräldraremsor tunnare än så bredvid barnet går till barnet (i mittlagret, eller i alla lager om remsan redan är tunn i ytterlagren, annars blev bara lösa topp- och bottenhinnor kvar). `slabs` staplar lagren per kropp; sido- och mittskivor går 0,01 mm in i kroppens egen kärna så de blir ett skal. Sex färgval (`film_colour`, `plate_colour`, `logo_colour`, `flake_colour`, `bottom_colour`, `top_colour`, tabell `COLOURS`) sätts via `ctx.solid(color=)`; svart film + svart platta hamnar på samma filament i 3MF (platsen följer färgen). `colours` = `Flerfärgad (egna delar)` / `Ljusstencil` (gammalt värde "Tvåfärgad…" faller tillbaka på standard = flerfärgad).
- Fällor: PARAMS läses med `literal_eval`, så färglistan måste stå utskriven i varje parameter (inte en konstant); differenser kan ge `GeometryCollection` med linjer → `_polygons`/`_area` före `_cross_section`.
- Kontroll: `--check-script` OK; 8 fall (platt/monterad, 1–3 delar, Ø82–225, två loggor, stencil, små loggor, egna färger, `rib=2,0`) med överlapp mellan delarna ≤ 0,0006 mm³ platt och alla delar hänger ihop i en enhet per filmdel. Filmen ensam har några små mönsteröar runt loggan (satt förut i plattan); de låses av loggans hullingar. Monterad visar ~1 mm³ överlapp från böjningen av förhandsvisningen (originalet 0,4 mm³), utskriftsläget påverkas inte.

## Make a lid: antal grepp och klickad placering — 2026-12-12 (0.9.9.80.273, Björn)

- `LidFeature.grip_count` (per sida, 0 = auto: barbs 1, ribs ca var 15:e mm), `grip_length` (0 = auto: barbs sidan/(2n+1), ribs 1 mm) och `grip_points` (världspunkter). `_grip_mask`: band genom konturen per axel (motstående sidor får grepp på samma ställen); med punkter tar `_point_mask` närmaste punkt på konturen (shapely `project`/`interpolate`, så ett klick på kantens ovansida hamnar på väggen) och lägger en skiva med diameter = längden där (kordan över den tunna ringen ≈ längden oavsett sidans riktning). Spåret använder samma mask förlängd med spelet. `parts` ger (lock, spår, grepp); `checked` ger (lock, spår eller grepp) som förhandsvisningen ritar rött (`extra_op="cut"`) så man ser exakt var de hamnar. Panelen: "Grips per side" (Auto), "Grip length" (Auto), "Click to place grips" (`LidDialog.attach(viewport)` slår på `pick_step_mode` och tar `step_point_clicked`; klick inom 3 mm från en placerad tar bort den; släpps i `finished`), "Clear". Test: `tests/test_lid_grip.py`.

## Make a lid: spår i lådan för hullingarna — 2026-12-12 (0.9.9.80.272, Björn)

- Hullingar mot slät vägg höll inte; `LidFeature.groove` (sparas, gamla filer `False`, panelens kryssruta på som standard) skär ett matchande spår i källkroppen för `barbs`/`bead` (inte ribs: de går ända upp, ett spår blir en kanal). `groove_profile` = hullingens profil förstorad med passningsspelet runt om: plant golv upp till toppen, sedan samma ≤ 45°-tak som hullingens hake (skrivs ut stående utan support). `_staircase` delas av hulling och spår; spårets mask förlängs med spelet. `LidFeature.execute` skär spåret i målkroppen (ett steg, ångras ihop med locket; locket är eget objekt, lådan behåller sitt). `cut_groove` vägrar om väggen bryts igenom (genus/antal bitar ändras), `checked` gör samma kontroll i förhandsvisningen så OK släcks. Sittande lock: 0 mm³ överlapp mot spårad låda; lyft 1 mm tar emot. Test: `tests/test_lid_grip.py`.

## Make a lid: hullingar som håller locket uppochner — 2026-12-12 (0.9.9.80.271, rapport 20261212-102916)

- `LidFeature.grip` (`none`/`barbs`/`bead`/`ribs`), `grip_size` (hur långt förbi kroppens vägg, interferens, 0,3 mm) och `grip_height` (2 mm), i `PARAMS` så fil, ångra och tidslinjeredigering följer med (gamla filer: `none`). Bara på locket; källkroppen rörs inte (ingen spårfräsning i lådan). Barbs = lång införingsramp från öppna kanten och 45°-hake mot taket, bara i mittredjedelen av varje sida (`_grip_mask`, band genom konturens mitt, korta bitar fjädrar lättare); Bead = symmetrisk ås runt om; Ribs = smala lodräta krossribbor ca var 15:e mm med införingsfas. `grip_profile` ger (höjd, andel) och håller ytor mot taket ≤ 45° (locket skrivs ut med taket nedåt). Byggs som trappsteg av offset-ringar (`GRIP_STEP` 0,1 mm ≈ ett lager, lika steg slås ihop), varje steg tar profilens max över sin höjd så toppen når exakt `grip_size`; ringarna går `GRIP_ROOT` in i kjolen så de smälter ihop, och börjar `GRIP_START` 0,4 mm från öppna kanten. Test: `tests/test_lid_grip.py` (rapportens låda i `tests/data/lid_grip_box.omacad`).

## Väderstad-lykta: mellanlager-hullning på vita snöflingor — 2026-12-12 (rapport 20261212-093537)

- Bara användarskriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py`, ingen appkod.
- **Lösning**: `film`-parametern togs bort och tjockleken låstes till `0,6 mm` (`3 × 0,2 mm`). `film_pieces` bygger `white_mid` genom att expandera de vita snöflingorna `min(2.2, max(0.8, rib - 1.0))` mm (`2,2 mm` vid `rib=3,2`) in i den svarta filmen (lämnar ≥ `1,0 mm` / 2+ vägglinjer svart med 0,4 mm munstycke, utanför skarvzoner och loggplattor, filtrerat så inga lösa öar hoppar över luftgap) i det mittersta lagret (`0,2..0,4 mm`), och `_drop_dust` rensar bort `< 0,1 mm²` förenklingsrester längs skarven. `_extrude_with_barb` låser fast den vita hullingen inkapslad mellan svarta botten- (`0..0,2 mm`) och topplager (`0,4..0,6 mm`) i både `Platt (utskrift)` och `Monterad`. Kontroll: `--check-script` OK, 6 testfall (platt/monterad, Ø60–225 mm, 1–3 delar, `rib=2,0`) med `Error.NoError`, `0,0000 mm³` överlapp svart/inlägg och större vit snittyta i mitten (`1600,8` vs `1538,7 mm²` vid standardmått).

## Vita snöflingor i Väderstad-lyktan + filamentplats efter färg i 3MF — 2026-12-10 (0.9.9.80.270)

- `Exporter.export_all_to_3mf`: `slot(b)` = färgens plats (nyckel = avrundad RGB ur `doc.body_colors`, okänd färg = egen plats), numrerad i ordning över alla flerdelsobjekt med huvudkroppen först; objektets `extruder` = huvudkroppens plats. Förut efter delens ordning, så en filmdel med bara vit del lade vitt på gula filamentet. Test: `tests/test_export_3mf.py::test_filament_slots_follow_colour_across_objects`.
- Skriptet `~/.config/omacad/scripts/vaderstad_lykta_platt.py`: ny parameter `flakes` (`Vita (egen färg)` standard / `Samma färg som filmen`). `panel_lattice(flake_out=)` ger snöflingans egen yta (flingan minus ring, stag och ram, inom panelens material); `film_pieces` lägger den i alla paneler utan logga, utom skarvzoner och loggplattor, drar den ur filmen och ger varje del `{"gul": …, "vit": …}`. Kropp `<namn> vit[ nr]` med `part_of=film`. Volymen bevaras (svart + vit = gamla svarta). Kontroll: 26 fall OK, överlapp 0, svart+gul+vit en bit per filmdel; Bambu läser film 1, gul 2, vit 3.
- **Värmeljushållare** (2026-12-11, samma skript): `candle_d` (innermått, min 40 mm, standard 40) och `candle_h` (5 mm, 0 = av). `candle_holder` revolverar en 1,6 mm vägg på bottenplattan med 0,8 mm införingsfas inuti (utan support). Kräver `floor`; ryms den inte innanför bottenringens innervägg krymps den via `ctx.adjust` (aldrig under 40). Kontroll: Ø50–82 mm lyktor, Ø40/58/70 mm hållare, monterad 0 mm³ överlapp.

## Tvåfärgade utskriftsobjekt i 3MF + Väderstad-lyktan från officiell vektorlogga — 2026-12-10 (0.9.9.80.269)

- **3MF**: `Document.print_parts` (del-kropp → huvudkropp, sparas i `.omacad`, rensas när kroppen tas bort) och `ScriptContext.solid(..., part_of=, color=)`. `Exporter.print_objects` grupperar synliga kroppar (dold huvudkropp → delen blir eget objekt); `export_all_to_3mf` skriver varje kropp som mesh-objekt och gruppen som ett objekt med `<components>`, samt `Metadata/model_settings.config` (`<object id=komponentobjekt>`, `<part id=mesh-objekt>` med `name` och `extruder` 1, 2, 3 …). Verifierat med `bambu-studio --datadir <tmp> --export-3mf` under xvfb: utan config blir delen "film_2" utan egen filament, med config läses namn och extruder 2. `import_3mf` följer nu komponenter (förut tappades allt som bara nåddes via ett komponentobjekt). Test: `tests/test_export_3mf.py`.
- **Väderstad-lyktan** (`~/.config/omacad/scripts/vaderstad_lykta_platt.py`): loggan kommer nu från den officiella `Vaderstad_Logo_RGB.eps` (media.vaderstad.com, sökningen laddar resultat via `?offset=0` med `X-Requested-With: XMLHttpRequest`, nedladdning `/detail/download/<id>`). EPS → `gs -sDEVICE=pdfwrite -dCompressPages=false` → läs `m/l/c/f` och färg (`k`) ur innehållsströmmen, Bézier plattas till < 0,0004 av höjden. 17 fyllningar: svart bas + 16 gula (ovalens linje, 4 ränder, 9 bokstäver, 2 prickar, ® ingår i en av dem). Ingen breddning av gula linjer längre (tunnaste ≈ 4 % av höjden = 0,8 mm vid 19 mm logga). Gul kropp per filmdel med `part_of=film` och färg via API:t (`_tint`-hacket borta). Platt utskrift: filmen vänds (`scale(1, -1)`) så lyktans utsida/loggan ligger mot byggplattan.

## Väderstad-lykta: snöflingelyktan med Väderstad-loggan — 2026-12-10 (rapport 20261210-212219)

- Bara nytt användarskript `~/.config/omacad/scripts/vaderstad_lykta_platt.py` (kopia av `snoflinga_lykta_platt.py`), ingen appkod.
- Loggan hämtad från `media.vaderstad.com/assets/Vaderstad_logo_RGB.png` (500×82 PNG, ingen SVG/EPS publikt), uppskalad 8× med `magick` och spårad med `potrace -b geojson` till `LOGO_YELLOW` (gula delar: ovalens linje + ränder, bokstäver, Ä-prickar; ® borttaget) och `LOGO_SHAPE` (siluett), höjd 1, inbäddade som literaler sist i skriptet. Mask för gult = R·alfa.
- `brand_logo` lägger loggan tvärs över hela fönstret (ränderna går in i ramen): platta = siluetten + `max(0,8, 0,35·rib)` mm, öppningar = gult + 0,12 mm (tunna linjer blir ≥ ~0,6 mm). `_bridge_islands` kopplar varje lös ö (ovalens insida, bokstavsögon) med en lodrät brygga från öns lägsta punkt ner till första material under, så det blir en enda brygga i ovalens nederkant i stället för en per bokstav. `logo = "Egen text"` behåller textstencilen (`logo_medallion`, `_stencil`: brygga bara nedåt från ögat, annars klipps Ä-prickarna). `logo_panels` = alla / varannan / en panel.
- Kontroll: `--check-script` OK, 9 fall (platt/monterad, 60–225 mm, 1–3 delar, alla lägen, egen text) utan lösa bitar och `0 mm³` överlapp monterad.
- **Större logga + tvåfärgad** (samma dag, Björn): `logo_panels` = `En stor logga` (standard) / `Två stora loggor (mitt emot)` / `Liten i varje panel` / `Liten i varannan panel`. Stor logga läggs som överlägg (`film_pieces(overlays=...)`) över flera paneler, centrerad så långt från skarvarna som möjligt; bredden begränsas av skarvzonerna, höjden och ca 160° av omkretsen (`0.45·L·logo_size`, 100 % → 117×19 mm på 82 mm-lyktan, max 140 %). Paneler under loggan får ingen snöflinga. `colours = "Tvåfärgad (svart + gul)"` (standard): de gula delarna blir en egen kropp `<namn> gul` som fyller hålen i den svarta filmen (svart och gul hänger ihop i en del per filmdel, ingen överlappning; ingen gul i skarvzonerna där laxstjärtarna sitter; filmens kontur förenklas inte när det finns en inlägg, så den delade kanten blir exakt lika). Färgen visas i vyn via `ctx._doc.set_body_color` (skript-API:t saknar färganrop, tyst om det ändras). Kontroll: 13 fall utan fel.

## Star Brackets (script): kopplad spets- och dalvinkel — 2026-12-10 (rapport 20261210-195847, 0.9.9.80.268)

- **Orsak**: `omacad/scripting/examples/star_brackets.py` (och användarens kopia `~/.config/omacad/scripts/star_brackets.py`) saknade koppling mellan `outer_angle` och `inner_angle`, så när den ena ändrades stod den andra kvar och stavarna hamnade snett mot beslaget.
- **Fix**: `run()` i `omacad/scripting/examples/star_brackets.py` kopplar nu `inner_angle = outer_angle + 72°` åt båda håll via `ctx.changed` och `ctx.adjust` (klampad till parameterramens gränser), synkat till `~/.config/omacad/scripts/star_brackets.py`. Regression: `test_star_brackets_script_couples_angles` i `tests/test_builtin_scripts.py`.

## Stjärnkula: hel rund lampbricka ovanifrån utan ändring av halsen — 2026-12-10 (rapport 20261210-183025)

- Bara användarskriptet `~/.config/omacad/scripts/stjarnkula.py`, ingen appkod.
- **Orsak**: `make_lamp_washer` byggde bajonettöron med `ear_mask` vid 90°/270° och `make_ledge(..., bayonet=True)` skar två 22°-urtag i halsens kant.
- **Lösning**: `make_lamp_washer` roterar nu hela 360°-profilen (`r_wing = r_in - 0,5` med 45°-kona runt om och genomgående sladdspår till `r_wing + 2,0`) så brickan läggs i uppifrån på den obrutna 45°-kanten, och `make_ledge` återställdes utan `bayonet`-urtag (`sector` borttagen). Kontroll: `app.py --check-script` OK, kollisions- och uppifrån-nedsläppskontroll (`< 1e-6 mm3` överlapp) för `Löstagbar`/`Fast på klotet`, `250`/`90 mm` klot, med/utan sladdspår samt `Utskrift`-utläggning.

## Stjärnkula: bajonett-lampbricka underifrån med vänd fas i mitthålet — 2026-12-10 (rapport 20261210-181807)

- Bara användarskriptet `~/.config/omacad/scripts/stjarnkula.py` (backup `.bak-lampbricka`), ingen appkod.
- **Lösning**: Ersatte ja/nej-valet för batterihållaren med `battery_holder` ("Insats i halsen": `Lampbricka` / `Batterihållare` / `Ingen`, standard `Lampbricka`, bakåtkompatibel med `"Ja"`/`"Nej"` i förval) samt `lamp_hole` (`25,0 mm`) och `lamp_slot` (`8,0 mm`). `make_ledge(..., bayonet=True)` skär två motstående bajonetturtag i halsens kant och `make_lamp_washer` bygger en bricka med bajonettöron som förs in **underifrån** (jämns med halsens underkant), vrids 90° och vilar på 45°-kanten, med `2,5 mm` 45°-fas i mitthålet vänd nedåt (`30 mm` nertill → `25 mm` upptill) samt radiellt sladdspår (skrivs ut upp-och-ner `(180, 0, 0)` utan stöd). Kontroll: `app.py --check-script` OK, införande underifrån + 90°-vridning på plats ger `< 1e-6 mm3` överlapp för både `Löstagbar` och `Fast på klotet`.

## Multi-objekt-export till 3MF + Läskmärke med text neråt — 2026-12-06 (0.9.9.80.267)

- `Exporter.export_all_to_3mf` (`omacad/io/exporter.py`), `on_export_all_3mf` (`omacad/ui/controllers/file_session.py`) och `File → Export All as 3MF…` (`omacad/ui/controllers/menu_setup.py`): exporterar varje synlig kropp som ett eget namngivet `<object>`/`<item>` i `.3mf`, så flerfärgs- och flerkroppsmodeller öppnas som separata objekt direkt i Bambu Studio utan att behöva "Split to Objects". Regression: `tests/test_export_3mf.py`.
- `~/.config/omacad/scripts/drink_marker.py`: i `Platt (utskrift)` (och `include_clip=False`) med `Infälld (plan yta)` placeras `Text` spegelvänd neråt mot byggplattan (`z = 0..text_depth`).
