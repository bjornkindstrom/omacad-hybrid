# Omacad Hybrid — Python/Qt + Rust i viewporten

**Skala kroppar** (0.9.9.80.312): *Modify > Scale* gör en kropp större eller mindre, med en faktor eller till ett mått i mm. Lika åt alla håll eller X, Y och Z var för sig.

**Runda där en linje möter en ellips eller cirkel** (0.9.9.80.309): skissens *Fillet* tar även punkten där en linje slutar på eller korsar en cirkel eller ellips. Kurvan förblir hel.

**Varianter** (0.9.9.80.308): *Modify > Variants* håller till exempel S, M och L av samma modell i en tabell. Byt variant i högerpanelen, eller exportera alla på en gång som 3MF, STL eller STEP.

**Mått direkt på modellen** (0.9.9.80.307): markera en kropp, ett hål eller en yta, klicka på måttet i vyn och skriv ett nytt värde, en formel eller ett parameternamn. Går att stänga av i *View > Model Dimensions*.

**Skrivarens byggplatta** (0.9.9.80.306): *View > Build Plate* visar plattan under modellen och ritar en röd ram runt kroppar som inte får plats. Ett klick på den röda texten öppnar *Split Body* med snittet färdigplacerat. Välj skrivare i *View > Printer*.

**Lugnare paneler** (0.9.9.80.305): verktygen visar bara fält som gäller, trädet visar stegens mått, och högerpanelen visar mått på det valda samt ungefärlig vikt och filamentåtgång.

**Dela stora modeller** (0.9.9.80.304): *Split Body* kan sätta tappar på ena halvan, lösa tappar eller en laxstjärt i snittet, så att delarna passar ihop efter utskriften.

**Ramval och ångra-historik** (0.9.9.80.303): `Ctrl`+drag (eller `B`) väljer många kanter, ytor, hål eller kroppar med en ruta, och `Ctrl+H` listar alla steg så att ett klick går direkt dit.

**Hitta och nå snabbare** (0.9.9.80.302): `S` söker kommandon vid pekaren, `.` upprepar det senaste verktyget, `N` vrider vyn rakt mot en yta, `Shift+I` isolerar det valda och `O` listar allt som ligger bakom pekaren.

**Utskriftshål och Markera liknande** (0.9.9.80.301): Hole > Made for fyller i måtten för M2–M5, för skruv eller värmeinsats, och liggande hål kan få droppform som går att skriva ut utan stöd. Select Similar markerar alla kanter eller ytor på kroppen som liknar den valda, så att till exempel `Q` ändrar alla lika hål på en gång.

**Smidigare 3D-läge** (0.9.9.80.300): hjulet zoomar mot markören och vyn roterar kring punkten under den. En klickad yta, kant, profil eller kropp får en rad med passande verktyg intill sig, och `Q` (Press Pull) drar i det som är valt. Kanter går att välja utan öppet verktyg.

**Tydligare skissläge** (0.9.9.80.299): det en snäppning visar hålls fast, även vid origo och axlarna. En rad vid markeringen visar bara relationer som passar, Auto Constrain föreslår resten, Shift låser riktningen och pilar visar vad som kan röra sig.

**Skissläge** (0.9.9.80.261): bågens förhandsvisning och placering använder samma vinkel; ogiltiga värden behåller ritningen för korrigering. Föregående/Nästa hittar öppna ändar. [Granskning och jämförelse med andra CAD-appar](docs/SKETCH_REVIEW.md).

**Make a lid** (0.9.9.80.239): välj en kropp och använd Create → Make a lid. Justera spel, tjocklek, överlapp och öppningsriktning; ett separat konturanpassat lock skapas. Locket har eget objekt med miniatyrbild och valbar Chamfer/Fillet på övre ytterkanten (0.9.9.80.240).

Ett separat testrepo för att behålla **hela Omacads befintliga gränssnitt och
CAD-arbetsflöde** och flytta en tung viewportberäkning till Rust.

Första försöket accelererar **kropps-/ytplockning och ocklusionstester för
kantplockning**. Rust bygger ett BVH-index över trianglarna och svarar på musens
stråltester. PySide6, OpenGL-renderingen, skisser, modellering, filer och ångra/gör
om körs fortsatt med Omacads Python-kod. Det är alltså inte en omskriven CAD-app.

I version 0.9.9.80.91 finns Control Point Spline i Sketch. Klicka kontrollpunkter
och avsluta med Enter, dubbelklick eller högerklick; markera kurvan för att flytta
punkterna. I **Settings → Interface → Fan menu text** kan du välja mellan böjd
text, läsbar böjd text även i nedre bågen och horisontell text. Valet sparas och
gäller direkt. [Jämför de tre varianterna](design/request-138/layoutforslag.pdf).
Control Point Spline finns även i högerklicksmenyn under Sketch → Create (0.9.9.80.93).
Ikonstorleken i solfjädermenyn kan ställas till 50–200 % under Settings → Interface (0.9.9.80.94).

**Snabb vy, exakt export** (0.9.9.80.153, Settings → Sketch & View, på som standard):
vyn bygger runda former med 72 bitar per cirkel och ritar dem utjämnade, så att
cylindrar, rundningar och kulor ser helt släta ut och ombyggnader går ca 30 %
snabbare. STL, STEP, skärmbilder och videor byggs om med full Curve smoothness först.

Utgångspunkt: Omacad `fdf4331` / `0.9.9.80.69`. Experimentet har eget Git-repo,
egen miljö och egen profil. Ursprungliga Omacad och omacad-rs påverkas inte.

## Köra

Linux, Python 3.14, Rust/Cargo, C/C++-kompilator och `uv` behövs.

```bash
./tools/setup_hybrid.sh
./run.sh --backend rust
```

På den här maskinen är miljön och Rust-modulen redan byggda. För jämförelse:

```bash
./run.sh --backend python
./run.sh --backend auto
```

Starta också via **Omacad Hybrid** i appmenyn, eller kommandot `omacad-hybrid`.
Menyikonen har ett blått **H** och startar Rust-läget. Installera om menyknappen
på en annan maskin med:

```bash
.venv/bin/python tools/install_launcher.py
```

Statusfältet visar den backend som faktiskt används. `auto` faller tillbaka till
Python om modulen saknas; `rust` kräver en fungerande modul. Bygg om Rust separat:

```bash
./tools/build_native.sh
```

Inställningar, sessioner, teman och cache ligger i `.state/` (ignoreras av Git); Windows-exen använder `%APPDATA%\Omacad Hybrid`.
Ingen automatisk omstart körs. Sparade ändringsrequests skickas i bakgrunden och
avbrutna uppladdningar återupptas vid start och var femte minut.

## Testa och mäta

```bash
cargo test --manifest-path native/Cargo.toml --lib
OMACAD_VIEWPORT_BACKEND=rust .venv/bin/python -m pytest \
  tests/test_viewport_native.py tests/test_hover_after_move.py \
  tests/test_fillet_face_pick.py tests/test_loop_edge_pick.py -q
OMACAD_VIEWPORT_BACKEND=python .venv/bin/python -m pytest \
  tests/test_hover_after_move.py tests/test_fillet_face_pick.py \
  tests/test_loop_edge_pick.py -q
OMACAD_VIEWPORT_BACKEND=rust .venv/bin/python tools/benchmark_viewport.py \
  --output benchmark-local.json
```

[Verifiering och bilder](docs/VALIDATION.md) samt [uppmätta tider](docs/benchmark-linux.json) skiljer på första indexbygget och
upprepade plockningar. Varje träff jämförs med NumPy innan en hastighetsvinst
rapporteras. Detta mäter **CPU-plockning**, inte FPS eller hela appens hastighet.

[Arkitektur, avgränsning och verifiering](docs/HYBRID.md) beskriver Python/Rust-
gränsen och cachelivslängden. [Ursprunglig Omacad-README](docs/UPSTREAM_README.md)
har resten av appens dokumentation.

![Omacads befintliga Qt-gränssnitt med Rust-plockning](docs/viewport-rust-window.png)
