<div align="center">

# 🧵 SpulenWicklerPCB

**Steuerplatine für einen Spulenwickler: Teensy 3.6, zwei Schrittmotortreiber und Touchdisplay**

Roboter-AG BZM · Bildungszentrum Markdorf

[![EAGLE Docu](https://github.com/ToGit09/SpulenWicklerPCB/actions/workflows/eagle-docu.yml/badge.svg)](https://github.com/ToGit09/SpulenWicklerPCB/actions/workflows/eagle-docu.yml)
[![Doku](https://img.shields.io/badge/Doku-GitHub%20Pages-2ea043?logo=github)](https://togit09.github.io/SpulenWicklerPCB/)
[![EAGLE](https://img.shields.io/badge/EAGLE-9.6-f26f21)](#pipeline)

[📘 Online-Doku](https://togit09.github.io/SpulenWicklerPCB/) ·
[🔍 iBOM](https://togit09.github.io/SpulenWicklerPCB/iBOM/SpulenwicklerInterface_ibom.html) ·
[✅ Prüfbericht](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/SpulenwicklerInterface-checks.md)

</div>

---

## Überblick

| Board | Funktion |
|---|---|
| **Spulenwickler Interface** | Teensy 3.6 als Steuerung, 2 × Pololu-A4988-Schrittmotortreiber für zwei Achsen und ein 2,4"-TFT-Touchdisplay am SPI-Bus zur Bedienung |

### Stückliste

| Bauteil | Wert | Bibliothek |
|---|---|---|
| MOD1 | Teensy 3.6 | 1_Robo-Modul |
| IC1, IC2 | Pololu A4988 (1182) | pololu-stepper-driver |
| DISPLAY1 | 2,4" TFT-Touchdisplay | 1_Robo-Modul |

### Dokumente

| | Spulenwickler Interface |
|---|---|
| 📕 Gesamt-Doku (PDF) | [SpulenwicklerInterface-doku.pdf](https://github.com/ToGit09/SpulenWicklerPCB/raw/eagle-docs/pdfs/SpulenwicklerInterface-doku.pdf) |
| 📐 Schaltplan (PDF) | [SpulenwicklerInterface-schematic.pdf](https://github.com/ToGit09/SpulenWicklerPCB/raw/eagle-docs/pdfs/SpulenwicklerInterface-schematic.pdf) |
| 🟩 Board (PDF) | [SpulenwicklerInterface-board.pdf](https://github.com/ToGit09/SpulenWicklerPCB/raw/eagle-docs/pdfs/SpulenwicklerInterface-board.pdf) |
| 🔍 Interaktive BOM | [öffnen](https://togit09.github.io/SpulenWicklerPCB/iBOM/SpulenwicklerInterface_ibom.html) · [Alternative](https://raw.githack.com/ToGit09/SpulenWicklerPCB/eagle-docs/iBOM/SpulenwicklerInterface_ibom.html) |
| 📋 Stückliste (CSV) | [SpulenwicklerInterface-bom.csv](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/bom/SpulenwicklerInterface-bom.csv) |
| ✅ Prüfbericht | [SpulenwicklerInterface-checks.md](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/SpulenwicklerInterface-checks.md) |

> [!NOTE]
> Das Board ist noch in Arbeit: Die A4988-Treiber sind im Schaltplan noch nicht verdrahtet, das Layout ist nicht
> geroutet. Den aktuellen Stand zeigt der automatische
> [Prüfbericht](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/SpulenwicklerInterface-checks.md).

---

## Spulenwickler Interface

| Oberseite | Unterseite |
|:---:|:---:|
| [![SpulenwicklerInterface Oberseite](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/SpulenwicklerInterface-top.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/SpulenwicklerInterface-top.svg) | [![SpulenwicklerInterface Unterseite](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/SpulenwicklerInterface-bottom.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/SpulenwicklerInterface-bottom.svg) |

<details>
<summary><b>Schaltplan</b></summary>

**Blatt 1 – Teensy 3.6, Touchdisplay (SPI) und Schrittmotortreiber**
[![SpulenwicklerInterface Blatt 1](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/SpulenwicklerInterface-sheet1.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/SpulenwicklerInterface-sheet1.svg)

</details>

<details>
<summary><b>Layout</b> (alle Lagen, Luftlinien)</summary>

[![SpulenwicklerInterface Layout](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/SpulenwicklerInterface-layout.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/SpulenwicklerInterface-layout.svg)

</details>

---

## Pipeline

Der Workflow [`eagle-docu.yml`](.github/workflows/eagle-docu.yml) läuft bei jedem Push, Pull Request und Tag. Er erzeugt
mit [`scripts/eagle_render.py`](scripts/eagle_render.py) und
[InteractiveHtmlBom](https://github.com/openscopeproject/InteractiveHtmlBom) aus allen `.sch`/`.brd`-Dateien:

| Ausgabe | Pfad im Branch `eagle-docs` |
|---|---|
| Schaltplanseiten (SVG + PNG) | `renders/<Projekt>-sheet<N>.svg/png` |
| Board Ober-/Unterseite, Layout (SVG + PNG) | `renders/<Projekt>-top/bottom/layout.svg/png` |
| PDFs: Schaltplan, Board, Gesamt-Doku | `pdfs/<Projekt>-schematic/board/doku.pdf` |
| Interaktive BOM | `iBOM/<Projekt>_ibom.html` |
| Stückliste (CSV) | `bom/<Projekt>-bom.csv` |
| Prüfbericht (ERC-light, Schaltplan ↔ Board) | `checks/<Projekt>-checks.md` |

- **Jeder Lauf:** Ergebnis als Artefakt am Workflow-Run.
- **Branch `main`:** Veröffentlichung auf dem Branch [`eagle-docs`](https://github.com/ToGit09/SpulenWicklerPCB/tree/eagle-docs)
  und auf [GitHub Pages](https://togit09.github.io/SpulenWicklerPCB/).
- **Tags:** zusätzlich ZIP der Doku als Anhang am Release.

`.sch` und `.brd` eines Projekts müssen denselben Dateinamen haben. Optional rendert ein selbstgehosteter Runner mit
`eagle-runner` (Label `eagle`, Repo-Variable `EAGLE_RUNNER_ENABLED=true`) direkt aus EAGLE; HiRes über
„Run workflow“ mit der Option `hires`.
