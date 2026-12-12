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
Användaren trycker **F10 / "Report problem"** (F9 hör till Omarchy) i appen. `omacad/feedback.py` skriver en mapp i `.state/data/feedback/<tid>/` med skärmbilder, `document.omacad` + `document.json`, `report.json`, `log.txt` och `PROMPT.md`, och startar Omarchys standardagent via `omarchy agent prompt`. Gör så: titta på bilderna, reproducera från dokumentet, hitta rotorsaken, rätta, lägg ett regressionstest i `tests/`, kör testerna, skriv i lösningsloggen, commita.

## Omstart på ny version
`omacad/session.py` + `MainWindow.start_restart_watch/restart_app/restore_session`: appen jämför `git rev-parse HEAD` var 3:e sekund; ny commit => sparar dokument, öppen skiss och kamera i `.state/data/session.json`, startar `app.py --resume` och stänger sig. Efter en rättning (commit) startar alltså appen om av sig själv, så **commita först när testerna är gröna**. Inställningen `auto_restart` stänger av det.

## Kodkarta
| Modul | Ansvar |
|---|---|
| `omacad/model/document.py` | `Document`: bodies, sketches, timeline, parametrar, plan, snitt, canvases, **ångra/gör om** (`snapshot`/`restore`, `@undoable`), alla `add_*`/`edit_*` |
| `omacad/model/timeline.py` | `Feature`-klasser (Box, Extrude, Revolve, Fillet, Pattern, Shell, Hole, Move, Split, DeleteBody, ImportMesh ...) och `Timeline.recompute` som bygger om allt från början |
| `omacad/model/kernel.py` | `CadKernel`: bool-operationer, fillet/chamfer-verktyg (`edge_round_tool`, `circle_round_tool`, `loop_round_tool`), render-mesh |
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
| `omacad/feedback.py`, `applog.py` | Problemrapporter och loggen som följer med dem |
| `tests/` | pytest: exakta volymer, ångra, offset, rapporter |

## Mönster att följa
- **En ny solid-funktion** = en `Feature`-klass i `timeline.py` med `execute(doc)` och `to_dict()`, en rad i feature-fabriken i `exporter.apply_dict`, en `Document.add_*` med `@undoable("Namn")`, en post i `Document.EDITABLE` om den ska gå att redigera, en ikon i `timeline_bar.py`, en dialog (`dialogs.py`) och en `prompt_*` i `main_window.py` som visar live-förhandsvisning via `viewport.set_preview`.
- **Ett nytt skissverktyg**: `set_sketch_tool(NAMN)` i viewporten, ett press-block i `mousePressEvent` (före fillet-blocket), hovring i `mouseMoveEvent`, tangent i `keyPressEvent`, ribbonknapp i `ribbon.py` och synk i `main_window.sync_sketch_tool_from_viewport`.
- **Ångra**: allt som ändrar dokumentet går genom en `Document`-metod med `@undoable`. Redigeringar inne i en skiss använder `before = sketch.to_dict(); ...; doc.record_sketch_change(sketch, before)`.
- **Historiken är sanningen**: kroppar byggs om av `Timeline.recompute`; efter varje ändring byts `Body`-objekten ut, hämta dem på nytt. Kanter lagras som koordinatreferenser och hittas igen med `edge_from_ref`/`fuzzy_edge_from_ref`.
- Ytor och profiler: en yta är "kurvig" först när den har minst två grunda grannar (en mild knyck mellan två väggar är fortfarande plan).
- Nya funktioner ska ha ett test med **exakt** förväntat värde (volym mot formel eller shapely), inte bara "ser rätt ut".

## Hjälp i appen (Help > Help & Commands, F1)
Bildguiderna är borttagna (Björns beslut). Hjälpen är `ui/help_dialog.py` (`HelpWindow`, `MainWindow.show_help`): alla funktioner grupperade som bandet, hjälptext, genväg och var den finns, sök på nyckelord (början av ord: "hole" hittar hål, inte "whole"), Enter/Run kör vald funktion. Innehållet byggs i `ui/help_topics.py`: kommandona kommer från `ui/commands.py` (ett nytt kommando hamnar i hjälpen automatiskt; `test_help_window.py` kräver hjälp för varje bandkommando), `MORE` ger längre text och sökord per kommando, `EXTRA` det som inte är bandkommandon (fil, vy, tidslinje, constraints, arbetssätt). Lägg till i `MORE`/`EXTRA` när en funktion behöver förklaras. Menyerna Create/Modify/Inspect visar kommandots tips när man håller musen över en post.

## Testa GUI-saker
Kör aldrig tester på den riktiga skärmen (Björns regel, `~/.claude/CLAUDE.md`): `QT_QPA_PLATFORM=offscreen` för tester utan GL, annars `xvfb-run -a env -u WAYLAND_DISPLAY QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 .venv/bin/python -m pytest …`; skärmbilder via `viewport.grabFramebuffer()` med `QT_XCB_GL_INTEGRATION=xcb_egl PYOPENGL_PLATFORM=egl` (eller `glx`). Sätt `QSurfaceFormat` (3.3 Core, depth 24) före `QApplication`, rikta vyn med `align_to_plane` före musklick och anropa `mouseMoveEvent` direkt i stället för `QTest.mouseMove`. Ändra aldrig det riktiga temat i tester (peka `theme.COLORS_FILE` på en tema-fil). Modal dialog som blockerar: ersätt `prompt_dimension_value` med en lambda. Isolerad profil: `OMACAD_HYBRID_STATE_DIR`. Användarskript provas med `app.py --check-script <fil>` (skriver `<fil>.check.txt`).

## Lösningslogg (5 senaste; äldre historik i `SOLUTIONS_LOG.md` — sök med `grep_search`, läs inte hela!)
- **Requests #246–#249** (0.9.9.80.201): #246 `brep.shell` provar `GeomAbs_Intersection` före `GeomAbs_Arc` (bågen rundade burkens axel inifrån, fasen lämnade en vass läpp). #247 `ThreadFeature.run_out`/`find_run_out`: skärkroppen förlängs hela varv förbi en ände där inget av kroppen är i vägen (`_run`, satt i `execute`; även Pattern och förhandsvisning); gamla filer False. #248 `viewport.cut_tool_ids` ritas rött i `render_bodies`. #249 `Document.thread_at` (punkt på `zone_triangles`, oavsett ytindelning) → ref `kind: thread` direkt vid klick, `thread_triangles` för markering (släta lappar i en skuren gänga hänger ihop med ytterväggen, så lappen dög inte). Fälla: kroppar vridna av Move efter gängan hittas inte. Första hovringen ~1 s i mjukvaru-GL, sedan cache. Test: `test_requests_246_249.py`.
- **Requests fastnade med HTTP 422** (0.9.9.80.200): `rfc._api` procentkodade `+` i den redan kodade sökfrågan (`urlencode`) till `%2B`; `+` står nu i `safe`. Test: `test_rfc.py::test_api_keeps_an_encoded_search_query_and_encodes_file_names`.
- **Requests #243–#245 + skriptuppladdning** (0.9.9.80.199): #244 `display_smooth._level`: kantmittpunkt som delas med en plan triangel projiceras tillbaka i triangelns plan (`flat_n`); boxsidans två stora trianglar fick annars hörnblendernas lutande normaler och buktades 0,25 mm ut, platta hovringslappen z-fightade i fläckar. Kvar: hörnremsorna själva buktar ~0,25 mm förbi planet (syns inte). Fälla vid kontroll: mät inte bara inom ytans bbox – utbuktningen ligger utanför. #243/#245 = användarskript i `~/.config/omacad/scripts/` (`drink_marker.py`: snäppknopparna borta; `card_tray_kit_v1_2_hinge_nu_vill_jag.py`: `label_*`-parametrar, `_label_layout` i ryggens u/v, `_patterned_plate(keep=)` håller rutan solid, text via `QPainterPath.addText` (Arial Bold + Qt:s typsnittsreserv för symboler); gångjärnsvarianten har ryggen under botten (tappar uppåt) → texten infälld i undersidan och spegelvänd; `place_back`-lambdan måste användas direkt, den fångar `y_next` som ändras). `rfc._api` procentkodar sökvägen. Test: `test_request_244_box_side_flat.py`, `test_script_share.py`.
- **Fillet med radie per kant** (0.9.9.80.198): `FilletFeature.edge_sizes` (None per kant = `size`), `size_list()`. `execute`: en storlek → `_execute_uniform` (gamla vägen, `take(body, edge, size)` sparar `_edge_size[id(edge)]`); blandade → `_execute_uniform(mesh=False)` (B-rep: `rounding.fillet(items=[(edge, r)])` = en OCCT-operation, äkta hörnblend, 23791,357 = eval D) och resten som delsteg per storlek, största först, `target_body_ids = rest`. Fas: `rounding.chamfer(items, ratio)`. UI: `RoundEdgesDialog.btn_add_set` / `add_set_row` / `set_size_changed` / `set_removed`; kontrollern håller `radius_sets`, `all_edges()` ger kanter + storlekar till förhandsvisning och `add_fillet(edge_sizes=)`. Fälla: förhandsvisningens tmp-`Body` saknade `brep=` → visade mesh-resultat på 💎. Test: `test_brep_bodies.py` (inkl. panelen).
- **B-rep Shell/Hole/Pattern** (0.9.9.80.197): `brep.shell` = `MakeThickSolidByJoin` med öppna ytor från `planar_face_at(normal, origin)`; utan öppen yta ger den bara offset-skalet (volym = inre kärnan!) → `MakeOffsetShape` + cut. "both" = mesh. Hole: `hole_profile` utbruten ur `hole_tool` (samma punkter), `HoleFeature.brep_tool` revolvar profilen (`sketch_solids.revolve`) per `_placements`-matris. Pattern: `Timeline` sparar `doc.step_breps[i]` bredvid `step_states` (även i checkpoint), `compute` sparar `_funcs/_pos/_whole_body`, `_execute_brep` tar delta före/efter som B-rep och flyttar med `brep.matrix_of(f)` (`MatrixProbe` spelar Manifold och samlar translate/mirror/rotate/transform till en 4x4). `_keep` (rundkropps-trim) behövs inte exakt. `gp_Trsf.SetValues` klarar spegling (det −1). Test: `test_brep_bodies.py`.

# Dagbok (senaste först)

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

## Läskmärke: skavfötters-utläggning för flera namn — 2026-12-07

- Bara användarskriptet `~/.config/omacad/scripts/drink_marker.py`, ingen appkod.
- **Fix**: `build_parts` lägger nu ut flera exemplar med klämma skavfötters (varannan rad roterad 180° runt Z med `5 mm` marginal och automatiskt kolumnantal som minimerar maxdimensionen på byggplattan). Kontroll: `app.py --check-script` OK, kollisionskontroll för `2–6` namn × `clip_dia` `27–75 mm` (`< 1e-6 mm3` överlapp) samt offscreen-rendering i `Viewport3D` verifierad.

## Läskmärke: 0,5 mm kantradie på gångjärnsknogar och ramens gångjärnsurtag — 2026-12-07 (rapport 20261207-174314)

- Bara användarskriptet `~/.config/omacad/scripts/drink_marker.py`, ingen appkod.
- **Orsak**: Gångjärnsknogarna (`clip_neck`, `frame_neck`) extruderades rakt längs Y utan ändradie, vilket gav vassa 90°-kanter på knogarnas ändytor och ett skarpt steg vid övergången mot klämmans `0,5 mm`-fillet vid `y = ±frame_w_y`; dessutom skars ramens knogurtag (`cut_2d`) rakt ur en rektangulär `_rounded_rect_fillet_slab` så ramens framkant mot de yttre knogarna fick vassa 90°-kanter.
- **Fix**: Delad `_loft_profile_rings` loftar nu även `_frame_ring_pts` (ramens trappstegade ytterkontur runt knogurtagen med `0,5 mm` ovan-/underradie) och `_hinge_neck_ring_pts` (gångjärnsknogarna med `0,5 mm` ändradie längs Y, begränsad vid tunna mått så dropphålet inte bryter igenom). Kontroll: `app.py --check-script` OK, 6 testfall (`Platt (utskrift)`, `Ihopmonterad`, `Ihopfälld` + kantfall `clip_dia` 18–75 mm, `thickness` 2–5 mm, `hinge_clearance` 0,2–0,6 mm) med `Error.NoError` och `< 1e-6 mm3` överlapp samt offscreen-rendering i `Viewport3D` verifierad.

## Läskmärke: mjuk hörnövergång och 0,5 mm kantradie på klämman — 2026-12-07 (rapport 20261207-173820)

- Bara användarskriptet `~/.config/omacad/scripts/drink_marker.py`, ingen appkod.
- **Orsak**: Klämmans gångjärnsbrygga (`_rect(-clip_wall * 0.5, -frame_w_y, x_hinge - hg, frame_w_y)`) började vid fast `x = -1,5 mm` medan klämmans yttercirkel vid `y = ±frame_w_y` (`±7,8 mm`) ligger längre bak (`x ≈ -1,96 mm` för 27 mm klämma), vilket gav ett skarpt hack i båda hörnen; dessutom extruderades klämman med vassa 90°-kanter i stället för `0,5 mm` radie som ramen.
- **Fix**: `_clip_ring_pts` och `_clip_fillet_slab` (delar `_fillet_z_profile` med `_rounded_rect_fillet_slab`) bygger klämma + brygga med exakt tangentfillet mellan yttercirkeln och `y = ±frame_w_y` (med avsmalning om `frame_w_y >= r_out`) samt `0,5 mm` radie på ovan- och undersidan innan mittledsfickan skärs ur. Kontroll: `app.py --check-script` OK, kollisionskontroll (`Platt (utskrift)`, `Ihopmonterad`, `Ihopfälld` + 7 kantfall `clip_dia` 18–75 mm) med `Error.NoError` och `< 1e-6 mm3` överlapp samt offscreen-rendering i `Viewport3D` verifierad.

## Kortbricka (undersides-snäpp): separat mönster för Botten och Rygg — 2026-12-06 (rapport 20261206-210337)

- Bara användarskriptet `~/.config/omacad/scripts/card_tray_kit_v1_2_hinge_nu_vill_jag.py`, ingen appkod.
- **Orsak**: `pattern` ("Väggmönster") styrde alla plattor gemensamt, så med solida sidor (`pattern="Inget"`) gick det inte att ha hexagonmönster på `Botten` och `Rygg`.
- **Fix**: Lade till `pattern_floor` ("Mönster botten") och `pattern_back` ("Mönster rygg") med standardval `"Som väggmönster"` (samt `"Hexagon"`, `"Cirkel"`, `"Kvadrat"`, `"Inget"`). `peg_pattern` väljs från `pattern_floor` (om inte `"Inget"`) så snäpp-tapparna linjerar med bottens hålmönster, `_peg_hole_2d` delas mellan `floor_plate_cs` och `_solid_fold_reliefs`, och `_solid_fold_reliefs` körs när någon av `pattern` eller `pattern_floor` är `"Inget"` så solida sidor fortfarande får rena genomgående hål. Kontroll: `--check-script` (`RESULT: OK`), `Platt (utskrift)` (`0.0 mm3` kollision), `Ihopfälld (180°)` (`Botten ^ Rygg == 0.0 mm3`) för 1–2 tappar och textetikett, samt 2D-snittverifiering.

## Kortbricka (undersides-snäpp): rena hexagonhål i Sida A och Sida B — 2026-12-06 (rapport 20261206-205354)

- Bara användarskriptet `~/.config/omacad/scripts/card_tray_kit_v1_2_hinge_nu_vill_jag.py`, ingen appkod.
- **Orsak**: `_solid_fold_reliefs` projicerade ett tunt Z-snitt av `pegs_w` (som har en `1,4 mm` bred slits genom mitten) och använde `.offset(1.0, Miter).offset(c - 1.0, Miter)` för att stänga slitsen. Vid spetsarna av hexagonen klipptes miter-utskjutningen och lämnade ett V-format hack (`len=20` hörn i stället för en ren 6-kantig hexagon) i både `Sida A` och `Sida B`.
- **Fix**: `_solid_fold_reliefs` bygger nu hålprofilen `foot` direkt från `d["peg_centers_floor"]` med samma exakta hexagon (`r_hex = cell / math.sqrt(3.0)`) som `floor_plate_cs` skär i `Botten`. Kontroll: `--check-script` (`RESULT: OK`), `Sida A`, `Sida B` och `Botten` har identiska rena hexagonhål (`x`-bredd `12,0 mm`, `y`-höjd `13,856 mm`) utan hack, och kollisionskontroll i `Platt (utskrift)` samt `Ihopfälld (180°)` för 1 och 2 tappar ger `0.0 mm3`.

## Kortbricka (undersides-snäpp): borttagna gångjärnsurtag på Rygg — 2026-12-06 (rapport 20261206-204907)

- Bara användarskriptet `~/.config/omacad/scripts/card_tray_kit_v1_2_hinge_nu_vill_jag.py`, ingen appkod.
- **Orsak**: `_solid_fold_reliefs` skar två `0,85 mm` djupa, `1,3 mm` breda frigångsspår i `Rygg`s ovansida bredvid snäpptungan (`x >= t + c`) för `Sida A`:s gångjärnsknogar i `Ihopfälld (180°)`.
- **Fix**: Tog bort `back_plain_w` / `pockets`-utskärningen ur `_solid_fold_reliefs` så `Rygg` förblir slät i `Platt (utskrift)` och `Monterad`, medan genomgående snäpphål i `Botten`, `Vänster sida` och `Höger sida` behålls. Kontroll: `--check-script` (`RESULT: OK`), `Platt (utskrift)` och `Ihopfälld (180°)` (`Botten ^ Rygg == 0.0 mm3`) samt rapportfallet (`Inget`, `66×91`, `H53`, `Discard`) ger `NoError`.

## Kortbricka (undersides-snäpp): hexagon-snäpptapp och hexagonhål vid solida väggar — 2026-12-06 (rapport 20261206-204332)

- Bara användarskriptet `~/.config/omacad/scripts/card_tray_kit_v1_2_hinge_nu_vill_jag.py` (backup `.bak-20261206`), ingen appkod.
- **Orsak**: När `pattern == "Inget"` (solida väggar) föll `_build_under_snap_pegs` ner i `else:`-grenen och byggde en rund snäpptapp, `floor_plate_cs` skar ett runt hål i `Botten` (`CrossSection.circle`), och `_solid_fold_reliefs` använde `JoinType.Round` vid projektion av urtagen i `Vänster sida`/`Höger sida`.
- **Fix**: `_build_under_snap_pegs` bygger nu hexagon-snäpptapp även för `pattern == "Inget"`, `floor_plate_cs` skär matchande hexagonhål i `Botten`, och `_solid_fold_reliefs` använder `m3d.JoinType.Miter` så att alla snäpphål i `Botten`, `Vänster sida` och `Höger sida` får skarpa hexagonhörn som låser ihop utan att kunna vrida sig. Kontroll: `--check-script` (`RESULT: OK`), kollisionskontroll för alla 4 mönster × 1–2 tappar samt offscreen-rendering i `Viewport3D` verifierad.

## Läskmärke: grövre klämvägg bakom gångjärnsurtaget — 2026-12-06 (rapport 20261206-194358)

- Bara användarskriptet `~/.config/omacad/scripts/drink_marker.py` (backup `.bak-20261206-2`), ingen appkod.
- **Orsak**: `x_hinge = hg + 0.4` (`0,75 mm`) placerade gångjärnet så nära klämman att urtaget för mittleden (`x_hinge - R_hinge - hc = -2,60 mm`) bara lämnade `0,40 mm` vägg kvar i klämman vid `y = 0` (`clip_wall = 3,0 mm`), dvs. en enda sträng med 0,4 mm munstycke (och genombruten vägg vid tunnare klämma eller tjockare bricka).
- **Fix**: `min_clip_bridge = max(1.8, min(2.2, clip_wall * 0.65))` och `x_hinge = max(hg + 0.4, R_hinge + hc - clip_wall + min_clip_bridge)` ger `1,95 mm` klämvägg vid standardmått (~5 strängar med 0,4 mm munstycke) och minst `1,80 mm` i alla kantfall. Kontroll: `--check-script` OK, 8 testfall (`Platt`, `Ihopmonterad`, `Ihopfälld`, `clip_wall` 2–5 mm, `thickness` 2–5 mm, `hinge_clearance` 0,2–0,6 mm) ger `NoError` utan kollision och offscreen-rendering i `Viewport3D` verifierad.

## Multi-objekt-export till 3MF + Läskmärke med text neråt — 2026-12-06 (0.9.9.80.267)

- `Exporter.export_all_to_3mf` (`omacad/io/exporter.py`), `on_export_all_3mf` (`omacad/ui/controllers/file_session.py`) och `File → Export All as 3MF…` (`omacad/ui/controllers/menu_setup.py`): exporterar varje synlig kropp som ett eget namngivet `<object>`/`<item>` i `.3mf`, så flerfärgs- och flerkroppsmodeller öppnas som separata objekt direkt i Bambu Studio utan att behöva "Split to Objects". Regression: `tests/test_export_3mf.py`.
- `~/.config/omacad/scripts/drink_marker.py`: i `Platt (utskrift)` (och `include_clip=False`) med `Infälld (plan yta)` placeras `Text` spegelvänd neråt mot byggplattan (`z = 0..text_depth`).

## Läskmärke: snäpp-klick i ramen och flera namn — 2026-12-06 (rapport 20261206-183353)

- Bara användarskriptet `~/.config/omacad/scripts/drink_marker.py` (backup `.bak-20261206`), ingen appkod.
- **Orsak**: (1) Ramens snäppskåror skars genom hela tjockleken `t` i `frame_2d` med raka klackar på brickan, så brickan hade inget stopp i Z och gled rakt ut. (2) `text` tog bara ett namn och byggde en enda hållare och bricka.
- **Fix**: `_extrude_yz_along_x` skär slutna interna snäppfickor i ramen (fast bottenstopp och övre låsläpp med 45°-ramper och övre styrfas) och brickan får 45°-fasade snäppklackar som klickar fast i båda riktningarna (`intersection=0.0`, `up_hit=2.267`, `dn_hit=2.328`). `_parse_names` delar kommaseparerade namn i `text` (`ALEX, JEFF, SARA`) och lägger ut en komplett hållare + bricka per namn i ett 2D-rutnät. Kontroll: `--check-script` OK (`16` kroppar för 4 namn), 10 testfall med `Error.NoError` och offscreen-rendering i `Viewport3D` verifierad.

## Mätmått: 1 ml (krm) handtagets ovankant, mätstreck mot hällpip och exakt volym — 2026-12-06 (rapport 20261206-135617)

- Bara användarskriptet `~/.config/omacad/scripts/matmatt.py` (backup `.bak-20261206-5`), ingen appkod.
- **Orsak**: (1) `_build_gusset_loft` använde en centrum-triangelfläkt som självskar konkava `r_fillet`-ringar (38 vända trianglar på 1 ml-handtagets ovankant), `_handle_cross_section_pts` hade för kort `x_in` (`tx + 0,5`) så `_offset_ring_inward` vek sig vid sidan, och handtagets rundade ovankant saknade plan buffert-ring så hörnnormaler läckte in i långa topptrianglar till texten (`SODA`). (2) `z_spout_start` krävde `>= 2,5 mm` marginal för att starta ovanför mätstrecket, så 1 ml (`2,0 mm` marginal) startade pipen under strecket (`+5,82 %` volym), och `_build_mark_ring` tonade bara ner till `sc=0` inom `360°`-ringen så en rest stack ut i pipkanalen.
- **Fix**: `_triangulate_ccw` öronklipper enkla/konkava ringar utan dubblettpunkter; `x_in = min(-0.2, max(tx + 2.5, x_close))` och en plan buffert-ring (`r_h_top + 0.35`) på handtagets ovankant ger slät topp utan sneda strimmor; pipens insida startar ovanför `z_mark` redan från `1,2 mm` marginal och `_build_mark_ring` byggs som öppen båge utanför pipsektorn (`[a0, 2π − a0]`). Kontroll: alla 6 förval (`1–200 ml`) och 8 kantfall ger `Error.NoError`; volym upp till strecket är `1,007 ml` (+0,73 %), `5,024 ml` (+0,49 %), `15,071 ml` (+0,47 %), `50,144 ml` (+0,29 %), `100,213 ml` (+0,21 %) och `200,347 ml` (+0,17 %); offscreen-rendering av `1 ml`, `5 ml` och `50 ml` verifierad.

## Mätmått: borttagna konvexa `.hull()`-vingar på handtagets ovankant — 2026-12-06 (rapport 20261206-114105)

- Bara användarskriptet `~/.config/omacad/scripts/matmatt.py` (backup `.bak-20261206-4`), ingen appkod.
- **Orsak**: Handtagets rundade ovankant byggdes med `m3d.Manifold.compose(top_layers).hull()`. Eftersom handtagets tvärsnitt (`h_cs`) är konkavt vid utsvängningen `r_fillet` mot bägaren överbryggade det konvexa höljet konkaviteten med en rak kant på båda sidor, vilket gav två onödiga utstickande triangulära överhängs-vingar i höjd med `handle_z_top - r_h_top` som krävde support vid utskrift.
- **Fix**: `_handle_cross_section_pts` och `_offset_ring_inward` bygger handtagets rundade ovankant som en vattentät loft via `_build_gusset_loft(top_rings)` i stället för `.hull()`, med `r_h_top` begränsad till `min(rt, actual_handle_t * 0.35, r_end * 0.85)` så profilen följer `r_fillet` utan överhängsvingar. Kontroll: rapportfallet (`44,2 ml`, `46 mm`, `8,5°`, `35 mm`), alla 6 förval (`1–200 ml`) och kantfall (`0°`, utan hål, `18 mm`) ger `Error.NoError`, och offscreen-rendering från rapportkameran (`BOTTOM`) samt 3/4-ovansida verifierad.

## Mätmått: mjuk loftad handtagsförstärkning på båda sidor — 2026-12-06 (rapport 20261206-112244)

- Bara användarskriptet `~/.config/omacad/scripts/matmatt.py` (backup `.bak-20261206-3`), ingen appkod.
- **Orsak**: `gusset` skars i XY med en rak ribba `[-hw2, hw2]` medan handtagets tvärsnitt (`h_cs`) svänger ut med `r_fillet` mot bägaren, vilket lämnade en skarp horisontell kant/hylla under handtagets utsvängning på båda sidor.
- **Fix**: `_gusset_ring_pts` och `_build_gusset_loft` bygger förstärkningen som en slät vattentät `m3d.Mesh`-loft i 25 höjdringar från `g_z0` till `handle_z_bot` (`+0,05 mm` överlapp). Upptill matchar profilen `h_cs` (inkl. `r_fillet`-utsvängningen) utan hylla; nedåt smalnar `hw2_k` mjukt (`0,55·hw2`..`hw2`) och `r_cup_k` följer `r_out(z) - 0,15` med kontinuerlig `r_fillet_max` så inga vingar eller fasettränder bildas. Kontroll: alla 6 förval + rapportfall (`44,2 ml`, `46 mm`) + kantfall (`35 mm`, `0°`, utan hål, `18 mm`) ger `NoError` och offscreen-rendering från rapportkameran verifierad.

## Mätmått: renare handtagsövergång, rak förstärkning utan vingar och större handtagstext — 2026-12-06 (rapport 20261206-111317)

- Bara användarskriptet `~/.config/omacad/scripts/matmatt.py` (backup `.bak-20261206-2`), ingen appkod.
- **Orsak**: (1) `gusset_xy` extruderade `h_cs` rakt ner med `r_fillet`-utsvängning dimensionerad för toppen (`r_out_top`), vilket stack ut som vingar utanför den koniska bägaren längre ner och fick 20-segments fasetter. (2) Handtagets övre kantradie `r_h_top` var begränsad till `0,8 mm` medan bägarens kant var `rt = 1,0 mm`, och `r_cup_join = r_out_top - 0,5` gick utanför bägarens avrundade ovankant och koniska vägg vid `handle_z_bot` så ett skarpt steg syntes vid övergången. (3) Handtagstexten använde stora fasta marginaler (`hole_margin`, `4 mm`) och radbröt aldrig på breda/korta handtag.
- **Fix**: `r_h_top = min(rt, actual_handle_t * 0.35)` (`n_top = 8`) och `r_cup_join = max(hw2 + 0.5, min(r_out_top - rt, r_out_h_bot - 0.15))` (`segs=24`); `gusset` skärs i XY av en rak ribba (`[-hw2, hw2]`) med `arc_n = 48` och `g_x1` beräknad så ribban ryms innanför `r_out` vid `g_z0`; handtagstexten beräknar `hole_margin` från verkligt hål, minskar marginalen mot bägaren till `2 mm` och radbryter automatiskt vid mellanslag när två rader ger större skala. Kontroll: alla 6 förval + rapportfall (`30 mm`, `35 mm`, `0°` lutning, infälld text, utan hål, `18 mm`) ger `NoError` och offscreen-rendering av `35 mm` verifierad.

## Mätmått: mjuk hällpip ovanför strecket och ren handtagsövergång — 2026-12-06 (rapport 20261206-101831)

- Bara användarskriptet `~/.config/omacad/scripts/matmatt.py` (backup `.bak-20261206`), ingen appkod.
- **Orsak**: (1) Hällpipen byggdes med tre `.hull()`-skivor och `z_spout_start = min(..., z_rim * 0.55)` så den skar långt ner under mätstrecket med skarpa fasettkanter. (2) Handtagets `gusset` saknade XY-radien från `_handle_cross_section` (gav ett hack vid `handle_z_bot`), nådde `cup_inner` och skapade en koplanär rektangelyta på bägarens insida, och handtagets vassa ovankant mötte den rundade kanten med ett steg.
- **Fix**: `_build_cup_with_spout` deformerar bägarens rotationsnät mjukt i vinkel (`0.5*(1+cos(pi*u))`) och med separat Z-start för insida/utsida: insidans ränna startar ovanför mätstrecket när säkerhetsmarginalen räcker (`>= 2,5 mm`), medan utsidan lutar linjärt i 45° (`z_top_arc_start - spout_length`) för utskrift utan support. `_build_mark_ring` ger mätstrecket en mjuk rundad kant inåt och tonar mjukt bort det i pipens sektor så inget fångas upp vid hällning. Handtaget får rundad ovankant, `gusset` skärs av samma `h_cs` i XY och båda klipps mot `wall_stop` inne i väggen i stället för `cup_inner`. Kontroll: `check_report` OK på alla 6 förval (1–200 ml) + kantfall samt offscreen-rendering av 200 ml.

## Stjärnkula i fyra delar — 2026-12-04

- Bara användarskriptet `~/.config/omacad/scripts/stjarnkula.py` (backup `.bak-fyradelar`), ingen appkod. Nytt val `split = "Fyra delar"`: vågrät skarv (ekvatorn) + lodrät skarv (x = 0) med var sin limlist (`seam_parts`, den lodräta roterad (0, 90, 0) och klippt mot klotet/halsöppningen som i lodrätt-läget). Delar: `övre/undre` × `höger/vänster` = `shell ^ seam_above` / `- seam_above.translate(-gap)` kombinerat för båda skarvarna. `star_tools(axis=...)` tar nu en tupel axlar så stjärnfria band hålls runt båda skarvarna. Kontroll: `--check-script` på 250 mm (löstagbar hals) och 120 mm (fast hals) → RESULT OK, 4 delar.

## Negativa offsetplan och upprätta skissaxlar på baksidor — 2026-11-29 (0.9.9.80.266, rapport 20261129-102450)

- Orsak: `Document.add_construction_plane` behöll alltid basplanets normal även vid negativt `distance`, så motriktade plan (t.ex. från `XZ`/"front" eller `YZ`) pekade åt samma håll och vred kameran till samma sida vid skissning. Dessutom gav `SketchPlane.from_face` nedåtvänd `v_axis` (`[0, 0, -1]`) för `-X` och `+Y` (baksida/vänstersida).
- Fix: `add_construction_plane` (`omacad/model/document.py`) vänder normalen (`n = -n`) när `distance < 0`, och `SketchPlane.from_face` (`omacad/model/sketch_entities.py`) beräknar horisontell `u = normalize([0, 0, 1] x n)` (när `|n_z| < 0.999`) så `v = n x u` alltid pekar uppåt. Regression: `tests/test_plane.py::test_opposite_offset_planes_from_front_face_opposite_ways_and_stay_upright` och `tests/test_plane_ui.py::test_opposite_offset_planes_align_to_opposite_views`.

## Emboss över skarpa hörn utan fnas — 2026-11-29 (0.9.9.80.265, rapport 20261129-101248)

- Orsak: `wrap_extruded_contour` (`omacad/model/features/emboss_contour.py`) försköt hörn längs segmentnormalen `normals[i]` som hoppar diskontinuerligt vid skarpa konturhörn. Trianglar i `prism` som korsade hörnet fick sina hörn förskjutna i olika riktningar och bildade ett sicksack-mönster av skarpa kanter ("fnas") längs hörnet.
- Fix: skarpa hörn (`SHARP_CORNER_RAD = 12°`) inom skissens `x`-intervall delar `prism` med `split_by_plane((1, 0, 0), x_c)` (obs: `split_by_plane` returnerar `(>=, <=)`), varje del kläms till sitt eget segmentintervall och vinkelgapet fylls med en sektor med konstant djup (`_corner_wedges`). Regression: `tests/test_emboss_contour.py::test_sharp_corner_contour_has_no_zigzag_slivers` (`tests/data/emboss_sharp_corner_contour.omacad`) och `test_wrap_across_90_degree_box_corner`.

## Emboss på fram-/baksida och sammansatta konturer — 2026-11-29 (0.9.9.80.264, rapport 20261129-090455)

- Orsak: ytsökningen antog att kroppen låg bakom skissnormalen. Sammanhängande bågar med olika radier kunde inte passas som en cylinder; en enstaka fasett vid bågens topp misstogs dessutom för en hel plan vägg. Resultatet blev flytande text eller en platt remsa.
- Fix: `EmbossFeature.build_solid` vänder vid behov arbetsramens u/normal och speglar profilens u så världsläget bevaras. `emboss_contour.wrap_extruded_contour` kontrollerar väggen under texten vid dess botten, mitt och topp (relief på motsatt sida påverkar inte kontrollen) och mappar textens bredd till båglängd med djup längs väggnormalen. Befintlig cylinder-/vasväg och projektionsreserv behålls. Dolda kroppar hoppas över i ytsökningen.
- Regression: `tests/test_emboss_contour.py`, rapportens lilla dokument i `tests/data/emboss_front_back_contour.omacad`: båda sidor, positivt/negativt djup, varje bokstav ansluten, volym och höjd; cylinder från båda sidor med inåt-/utåtriktat plan. Den äldre hörnregressionen kontrollerar nu wrap runt siluetten i stället för klippning vid den.
