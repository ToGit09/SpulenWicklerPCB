<div align="center">

# 🧵 SpulenWicklerPCB

**Steuerplatine für einen Spulenwickler: Raspberry Pi Pico, zwei Schrittmotortreiber und Touchdisplay**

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
| **Spulenwickler Interface** | Raspberry Pi Pico als Steuerung, 2 × Pololu-A4988-Schrittmotortreiber für zwei Achsen, ein 2,4"-TFT-Touchdisplay am SPI-Bus, 3 Taster und 2 Schalter zur Bedienung, 2 Endschalter-Eingänge, Versorgung aus einem 3S-Akku |

### Stückliste

| Bauteil | Wert | Bibliothek |
|---|---|---|
| U$1 | Raspberry Pi Pico | RaspberryPi_Pico |
| IC1, IC2 | Pololu A4988 (1182) | pololu-stepper-driver |
| IC3 | TSR 1-2450 (5-V-Schaltregler) | 1_Robo-IC |
| DISPLAY1 | 2,4" TFT-Touchdisplay | 1_Robo-Modul |
| J1, J2 | PSS 4-polig, Motoren | 1_Robo-Connect |
| J3, J4 | PSS 2-polig, Endschalter ENDMAX und ENDMIN | 1_Robo-Connect |
| J5, J6 | USB-B (Programmierung), PSS 2-polig (USB-Daten) | 1_Robo-Connect |
| J7 | XT60, Akku 3S | 1_Robo-Connect |
| SW1–SW3 | Taster | 1_Robo-Switch |
| SW4, SW5 | Schiebeschalter MS-611A | 1_Robo-Switch |

Widerstände, Kondensatoren und LEDs stehen in der vollständigen Stückliste (CSV, siehe unten).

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
> Schaltplan und Layout sind vollständig verdrahtet und geroutet, das Board wurde aber noch nicht gefertigt und
> getestet. Den aktuellen Stand zeigt der automatische
> [Prüfbericht](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/checks/SpulenwicklerInterface-checks.md).

---

## Spulenwickler Interface

| Oberseite | Unterseite |
|:---:|:---:|
| [![SpulenwicklerInterface Oberseite](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/SpulenwicklerInterface-top.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/SpulenwicklerInterface-top.svg) | [![SpulenwicklerInterface Unterseite](https://raw.githubusercontent.com/ToGit09/SpulenWicklerPCB/eagle-docs/renders/SpulenwicklerInterface-bottom.png)](https://github.com/ToGit09/SpulenWicklerPCB/blob/eagle-docs/renders/SpulenwicklerInterface-bottom.svg) |

<details>
<summary><b>Schaltplan</b></summary>

**Blatt 1 – Raspberry Pi Pico, Touchdisplay (SPI), Schrittmotortreiber, Bedienelemente und Versorgung**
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
