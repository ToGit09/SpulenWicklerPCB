<div align="center">

# 🧵 SpulenWicklerPCB

**Steuerplatine für einen Spulenwickler: Teensy 3.6, zwei Schrittmotortreiber und Touchdisplay**

Roboter-AG BZM · Bildungszentrum Markdorf

[![EAGLE Docu](https://github.com/ToGit09/SpulenWicklerPCB/actions/workflows/eagle-docu.yml/badge.svg)](https://github.com/ToGit09/SpulenWicklerPCB/actions/workflows/eagle-docu.yml)
[![Doku](https://img.shields.io/badge/Doku-GitHub%20Pages-2ea043?logo=github)](https://togit09.github.io/SpulenWicklerPCB/)
[![EAGLE](https://img.shields.io/badge/EAGLE-9.6-f26f21)](#pipeline)

[📘 Online-Doku](https://togit09.github.io/SpulenWicklerPCB/) ·
[🔍 iBOM](https://togit09.github.io/SpulenWicklerPCB/iBOM/DasSwitchBoard_ibom.html) ·
[✅ Prüfbericht](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/DasSwitchBoard-checks.md)

</div>

---

## Überblick

| Board | Funktion |
|---|---|
| **DasSwitchBoard** | Teensy 3.6 als Steuerung, 2 × Pololu-A4988-Schrittmotortreiber für zwei Achsen und ein 2,4"-TFT-Touchdisplay am SPI-Bus zur Bedienung |

### Stückliste

| Bauteil | Wert | Bibliothek |
|---|---|---|
| MOD1 | Teensy 3.6 | 1_Robo-Modul |
| IC1, IC2 | Pololu A4988 (1182) | pololu-stepper-driver |
| DISPLAY1 | 2,4" TFT-Touchdisplay | 1_Robo-Modul |

### Dokumente

| | DasSwitchBoard |
|---|---|
| 📕 Gesamt-Doku (PDF) | [DasSwitchBoard-doku.pdf](https://github.com/ToGit09/SpulenWicklerPCB/raw/eagle-docs/pdfs/DasSwitchBoard-doku.pdf) |
| 📐 Schaltplan (PDF) | [DasSwitchBoard-schematic.pdf](https://github.com/ToGit09/SpulenWicklerPCB/raw/eagle-docs/pdfs/DasSwitchBoard-schematic.pdf) |
| 🟩 Board (PDF) | [DasSwitchBoard-board.pdf](https://github.com/ToGit09/SpulenWicklerPCB/raw/eagle-docs/pdfs/DasSwitchBoard-board.pdf) |
| 🔍 Interaktive BOM | [öffnen](https://togit09.github.io/SpulenWicklerPCB/iBOM/DasSwitchBoard_ibom.html) · [Alternative](https://raw.githack.com/ToGit09/SpulenWicklerPCB/eagle-docs/iBOM/DasSwitchBoard_ibom.html) |
| 📋 Stückliste (CSV) | [DasSwitchBoard-bom.csv](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/bom/DasSwitchBoard-bom.csv) |
| ✅ Prüfbericht | [DasSwitchBoard-checks.md](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/DasSwitchBoard-checks.md) |

> [!NOTE]
> Das Board ist noch in Arbeit: Die A4988-Treiber sind im Schaltplan noch nicht verdrahtet, das Layout ist nicht
> geroutet. Den aktuellen Stand zeigt der automatische
> [Prüfbericht](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/DasSwitchBoard-checks.md).

---

## DasSwitchBoard

| Oberseite | Unterseite |
|:---:|:---:|
| [![DasSwitchBoard Oberseite](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/DasSwitchBoard-top.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/DasSwitchBoard-top.svg) | [![DasSwitchBoard Unterseite](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/DasSwitchBoard-bottom.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/DasSwitchBoard-bottom.svg) |

<details>
<summary><b>Schaltplan</b></summary>

**Blatt 1 – Teensy 3.6, Touchdisplay (SPI) und Schrittmotortreiber**
[![DasSwitchBoard Blatt 1](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/DasSwitchBoard-sheet1.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/DasSwitchBoard-sheet1.svg)

</details>

<details>
<summary><b>Layout</b> (alle Lagen, Luftlinien)</summary>

[![DasSwitchBoard Layout](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/DasSwitchBoard-layout.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/DasSwitchBoard-layout.svg)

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
