# SpulenWicklerPCB

[![EAGLE Docu](https://github.com/ToGit09/SpulenWicklerPCB/actions/workflows/eagle-docu.yml/badge.svg)](https://github.com/ToGit09/SpulenWicklerPCB/actions/workflows/eagle-docu.yml)
[![Doku](https://img.shields.io/badge/Doku-GitHub%20Pages-2ea043?logo=github)](https://togit09.github.io/SpulenWicklerPCB/)

[📘 Online-Doku](https://togit09.github.io/SpulenWicklerPCB/) ·
[📂 Branch eagle-docs](https://github.com/ToGit09/SpulenWicklerPCB/tree/eagle-docs)

## Pipeline

Der Workflow [`.github/workflows/eagle-docu.yml`](.github/workflows/eagle-docu.yml) läuft bei jedem Push, Pull Request
und Tag und erzeugt aus allen `.sch`/`.brd`-Dateien im Repo (Skript [`scripts/eagle_render.py`](scripts/eagle_render.py)):

| Ausgabe | Pfad |
|---|---|
| Schaltplanseiten (SVG + PNG) | `renders/<Projekt>-sheet<N>.svg/png` |
| Board Ober-/Unterseite, Layout (SVG + PNG) | `renders/<Projekt>-top/bottom/layout.svg/png` |
| PDFs: Schaltplan, Board, Gesamt-Doku | `pdfs/<Projekt>-schematic/board/doku.pdf` |
| Interaktive BOM | `iBOM/<Projekt>_ibom.html` |
| Stückliste (CSV) | `bom/<Projekt>-bom.csv` |
| Prüfbericht (ERC-light, Schaltplan ↔ Board) | `checks/<Projekt>-checks.md` |

- **Jeder Lauf:** Ergebnis als Artefakt `docu-hosted` (bzw. `eagle-docu`) am Workflow-Run.
- **Branch `main`:** Veröffentlichung auf dem Branch `eagle-docs` und auf GitHub Pages.
- **Tags:** zusätzlich ZIP der Doku als Anhang am Release.

`.sch` und `.brd` eines Projekts müssen denselben Dateinamen haben (z. B. `SpulenWickler.sch` + `SpulenWickler.brd`).

### Einmalige Einrichtung

1. **Settings → Actions → General → Workflow permissions:** „Read and write permissions“ (für Branch `eagle-docs` und Releases).
2. **Settings → Pages → Source:** „GitHub Actions“. Solange Pages nicht aktiv ist, schlägt nur der Pages-Job fehl, der Workflow bleibt grün.
3. Optional: selbstgehosteter Runner mit `eagle-runner` (Label `eagle`) und Repo-Variable `EAGLE_RUNNER_ENABLED=true`
   für Renderings direkt aus EAGLE; HiRes über „Run workflow“ mit Option `hires`.
