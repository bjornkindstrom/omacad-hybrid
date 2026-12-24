# Skissläge: granskning och jämförelse

Granskat 2026-11-28 mot officiell dokumentation. Förslagen nedan är en bedömning för Omacad, inte ett försök att kopiera hela de andra apparna.

## Genomfört i 0.9.9.80.261

- Bågens signerade svep används gemensamt i förhandsvisning och placering, även vid ±359,99°. För små eller ogiltiga svep ger ett meddelande och behåller ritningen för korrigering.
- Ogiltiga bredder och degenererade former tappar inte startpunkt, andra punkt eller inmatad text. Avvisad placering lägger inte till ett ångrasteg.
- Tidigare stegs axel-/radielås överlever Esc i nästa steg. Förval visas direkt efter byte av ritsteg, även innan musen flyttas.
- Hjälptexten byggs färdig före paneluppdateringen. Samma snäppinformation ger inte två text-/höjdbyten varje bildruta.
- Verktygsbyte visar sifferfälten korrekt även när paletten redan är synlig. Panelen reserverar plats för radbruten hjälptext och den flytande paletten anpassar höjd/position när innehållet ändras.
- Föregående/Nästa navigerar öppna ändar. Slutna kurvor ingår nu som möjliga anslutningar; konstruktionsgeometri ignoreras fortfarande.

## Vad vi bör lägga till härnäst

| Prioritet | Förebild | Omacads nuläge | Rekommendation |
| --- | --- | --- | --- |
| 1 | [Onshape: Constraint manager](https://cad.onshape.com/help/Content/Sketch/working_with_constraints.htm) samlar relationer och mått med filtrering, markering och zoom. | Symboler i vyn, frihetsstatus och meny för avvisade konflikter finns. En samlad filtrerbar relationslista saknas. | Lägg en lista i befintlig sidopanel: vald geometri/hela skissen, relationstyp, hovring som markerar, zoom och borttagning med ångra. Återanvänd dokumentets befintliga ändringsvägar. |
| 2 | [Fusion: mått i skisser](https://help.autodesk.com/cloudhelp/ENU/Fusion-Sketch/files/SKT-SKETCH-CREATE-DIMENSIONS.htm) skiljer styrande mått från referensmått som följer geometrin. | `SketchDimension` lagrar styrande mått/formler men saknar ett separat läge för referensmått. Ett förvalslås under ritning är inte ett sådant läge. | Inför referensmått som räknas om efter lösning och visas inom parentes. De ska sparas/läsas, kunna ångras och aldrig skickas som villkor till lösaren. Börja med linjelängd och cirkel-/bågradie; koppling till parametrar kräver separat hantering av beroendecykler. |
| 3 | [SOLIDWORKS: Repair Sketch](https://help.solidworks.com/2021/english/SolidWorks/sldworks/HIDD_SKETCH_GEOM_DIAGNOSTICS.htm?id=31.15.21) hittar glapp, överlapp och problematiska knutpunkter, med navigering mellan träffar. | Omacad kan hitta och navigera öppna ändar. Detta är inte en fullständig kontroll av överlapp eller självskärningar. | Utöka med diagnostik för dubbla/överlappande linjer och korta segment. Visa vilken geometri som berörs och använd valbar tolerans. Reparation bör vara ett uttryckligt, förhandsvisat steg med ångra. |

Källan för SOLIDWORKS är den officiella 2021-hjälpen; den används som dokumenterad förebild, inte som bevis för detaljer i den senaste versionen.

## Ändringar vi bör undvika just nu

- Fler permanenta knappar i ritvyn innan befintliga felsökningsfunktioner samlats i sidopanelen. Paletten är redan smal.
- Att tolka varje öppen ände som ett fel eller automatiskt förena närmaste ändpar. Öppna profiler kan vara avsiktliga; närmaste ände behöver inte vara rätt partner.
- Att kalla låsta ritvärden för fullt definierad geometri. Frihetsstatusen ska fortsatt komma från lösaren.

## Verifiering och begränsningar

Regressionstester täcker bågens ändpunkter och radie, avvisad inmatning via mus/Enter, bibehållna ritsteg/lås, paneluppdateringar och navigering utan modelländring. Befintliga tester för bågar, ellipser, mått, flytt och profiler körs också.

Resultat: **113 tester passerade i 12 berörda testmoduler**, med `QT_QPA_PLATFORM=offscreen`. OpenGL-rendering och bilder av båge, ellips och navigering kontrollerades dessutom i isolerad Xvfb med GLX och mjukvarurendering. Inga testfönster öppnades på skrivbordet. Vid avslut skrev `manifold3d`/nanobind en varning om kvarvarande bindningsreferenser; testprocessen avslutades med kod 0. Den varningen är inte utredd i denna skissändring.

Öppna ändar söker mot kurvornas segmentrepresentation. Analytisk kontroll mot en godtycklig punkt på en böjd kurva är fortsatt en möjlig förbättring. De tre funktionerna i tabellen ovan har nu implementerats (relationslista i `omacad/ui/sketch_inspector.py`, referensmått i `omacad/model/sketch_reference.py` och geometridiagnostik i `omacad/model/sketch_diagnostics.py`), verifierade i `tests/test_sketch_relations_reference_diagnostics.py`.

## Uppföljning 0.9.9.80.299

| Förebild | Nu i Omacad |
| --- | --- |
| [SketchUp: Shift låser riktningen](https://blog.sketchup.com/diyer/sketchup-training-series-inference-locking) | Shift under ritning, med tjockare hjälplinje |
| [Shapr3D: bara relationer som passar](https://www.shapr3d.com/product/cad-constraints), [grönt när skissen är klar](https://www.shapr3d.com/content-library/introducing-fully-defined-sketches) | Raden vid markeringen, menyn och den gröna färgen |
| [Onshape: relationer vid markören](https://cad.onshape.com/help/Content/Sketch/working_with_constraints.htm) | Symboler som visar vad nästa klick håller fast |
| [Fusion: AutoConstrain](https://help.autodesk.com/cloudhelp/ENU/Fusion-Sketch/files/SKT-AUTO-CONSTRAIN.htm), [SOLIDWORKS: Fully Define Sketch](https://help.solidworks.com/2018/english/SolidWorks/sldworks/HIDD_FULLY_DEFINE_SKETCH.htm) | Auto Constrain med lista att bocka av |
| [Inventor: Relax Mode](https://help.autodesk.com/cloudhelp/2015/ENU/Inventor-Help/files/GUID-9BEDBEDE-044B-4B4A-88B1-7EBB3380A490.htm) | "Click to let go and move" efter en nekad dragning, aldrig av sig självt |
| Knepet "dra och se vad som rör sig" ([Onshape-forumet](https://forum.onshape.com/discussion/comment/17230/)) | Pilar när man pekar på statusraden |
