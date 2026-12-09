<p align="center">
  <img src="docs/captures/banniere.svg" alt="Mind Mapper: plan, run and close your infrastructure interventions" width="100%">
</p>

<p align="center">
  <a href="https://github.com/oolphin/mind-mapper/actions/workflows/ci.yml"><img src="https://github.com/oolphin/mind-mapper/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/version-0.1-ff2e7e" alt="Version 0.1">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black" alt="React and TypeScript">
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/install-native%2C%20no%20Docker-0d3346" alt="Native install, no Docker">
  <img src="https://img.shields.io/badge/licence-AGPL--3.0-blue" alt="AGPL-3.0 licence">
  <img src="https://img.shields.io/badge/interface-English%20%7C%20fran%C3%A7ais-0055A4" alt="English and French interface">
</p>

<p align="center"><a href="README.md">Français</a> · <b>English</b></p>

<p align="center">
  <a href="#what-it-changes">What it changes</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#try-it-in-five-minutes">Try it</a> ·
  <a href="#install-on-a-server">Install</a> ·
  <a href="https://github.com/oolphin/mind-mapper/wiki/English">Documentation</a> ·
  <a href="#get-involved">Get involved</a>
</p>

---

A datacenter migration is usually prepared in a spreadsheet, a pile of emails and three meetings. On cutover night, nobody is quite sure which checklist is the current one, who is handling the firewall, or whether the ERP server's new IP was ever checked.

**Mind Mapper puts the whole intervention on a single map.** Phases, tasks, who does what, what waits for what, the checks to tick and the addressing plan. The team sees the same thing at the same time, and the report almost writes itself.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/carte-animee.gif"><img src="docs/captures/clair/carte-animee.gif" alt="Dragging a person onto a task, moving a tile, opening the task and ticking a check" width="100%"></picture>
</p>

Built for integrators, infrastructure and network teams, IT departments and service providers who handle, one after the other:

- full company or IT migrations (merger, acquisition, new information system);
- site or datacenter moves;
- server, switch, router and firewall migrations;
- Wi-Fi rollouts, workstation refreshes, network segmentation, re-IP.

## What it changes

- 🗺️ **A map you can work with.** Phases, milestones and tasks as a mind map: drag, attach, draw a dependency, and Ctrl+Z undoes it all.
- 🗂️ **One plan, seven ways to read it.** Map, tree, list, board, calendar, workload and timeline, with free reordering of tasks and a home page that tells you where to start.
- ✅ **Checklists that hold up in the field.** Pasted from Excel, ticked on the map or in the tree, list, board and My tasks views, and even checked on their own (ping, port, web page, DNS).
- 🕒 **Cut-over night under control.** Change request approved by the CAB, maintenance windows and freeze periods, critical path, point of no return, rollback plan and a D-Day screen for time and progress.
- 🧭 **Thirty-eight diagrams.** PERT, planned vs actual Gantt, burndown, S-curve, Ishikawa, risk matrix, SWOT… all rebuilt from the map.
- 📄 **Your Excel schedule becomes a map.** Excel, Word, PDF or CSV, with no outside service, and a preview to fix before creating.
- 🧾 **The report, the sign-off and the steering committee in one click.** A PDF report in your colours for the client, the architecture document, operations handbook and rollback procedure filled from the intervention and delivered as PDF or Word, acceptance per task, phase or intervention (with reserves) and its record to sign, and in every view an Excel (pivot table, summaries, charts), PDF or PowerPoint export for the steering committee.
- 💶 **Projects too, if you want.** Costs (budget, planned, actual, labour at hourly rates, forecast) and a project portfolio with health indicators, as optional modules: switched off, they leave no trace.
- 🔒 **Serious about security.** Enforceable TOTP, brute-force protection, leaked passwords refused offline, unusual sign-in alerts, RADIUS for domain accounts, append-only audit log, a Logs tab with export and syslog/SIEM forwarding, adjustable account lockout, weekly CVE scans, break-glass access for root on the server only.
- 📦 **Up and running in minutes.** One file, three questions, no Docker, in English or French, light or dark.

The full list is in the wiki: **[Features](https://github.com/oolphin/mind-mapper/wiki/Features)**.

## Screenshots

All screenshots come from the demo data set that ships with the code. Companies, people and addresses are made up. They show the French interface; the FR / EN buttons in the top bar switch it to English. They also follow your GitHub theme: switch GitHub to dark mode to see the other version.

<table>
  <tr>
    <td width="50%"><b>Light mode</b><img src="docs/captures/clair/carte-et-checklist.png" alt="The map in light mode"></td>
    <td width="50%"><b>Dark mode</b><img src="docs/captures/sombre/carte-et-checklist.png" alt="The map in dark mode"></td>
  </tr>
</table>

**The map and a task's details.** On the left, a datacenter move, phase by phase. On the right, the selected task, its people and its checklist.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/carte-et-checklist.png"><img src="docs/captures/clair/carte-et-checklist.png" alt="Mind map of a datacenter move, with a task's detail panel" width="100%"></picture>

**What is left, person by person.** Every tile carries its progress ring, and the whole intervention has its own at the top of the map. The “To do by person” list shows each person's remaining tasks and checklist items; here the map highlights only Camille’s tasks.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/a-faire-par-intervenant.png"><img src="docs/captures/clair/a-faire-par-intervenant.png" alt="List of what is left for each person, with the map filtered on one person" width="100%"></picture>

**Status in one click, and the whole task in view.** The coloured dot on a tile opens a small menu to move the task to “In progress”, “Done” or “Blocked” without opening the side panel. The arrow at the bottom of the tile (or a double-click) expands it to show everything the bottom line used to cut off: due date, what it waits for, rollback, critical path…

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/statut-et-tuile-agrandie.png"><img src="docs/captures/clair/statut-et-tuile-agrandie.png" alt="Status menu open on a tile, and two expanded tiles" width="640"></picture>

**Cut-over night as a timeline.** The critical path is outlined in red, the red line marks the point of no return, the dotted orange line the latest time to decide on a rollback. Phases fold into their summary bar, each name carries its percentage and people show at the end of their bars. Below, the rollback plan to run if you call it off.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/chronologie.png"><img src="docs/captures/clair/chronologie.png" alt="Timeline of the cut-over night with critical path, point of no return and rollback plan" width="100%"></picture>

**The same plan in the diagram of your choice.** Work breakdown chart, flowchart, swimlanes, sequence, PERT, timeline, Ishikawa, RACI matrix, workload heatmap, network diagram… thirty-eight types, including five Gantt charts, burndown, burnup, S-curve with earned value, cumulative flow, roadmap, Eisenhower, risk matrix, stakeholders, SWOT, MoSCoW, ITIL workflow and application map, all drawn from the map and exportable as SVG or PNG.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/diagramme-pert.png"><img src="docs/captures/clair/diagramme-pert.png" alt="PERT network of the cut-over night, critical path in red" width="100%"></picture>

**The same plan as a board.** One column per status, one swimlane per person: drag a card from one column to the next to move it forward, and the map follows. The list by phase, editable in place like a spreadsheet (tick, people, due date, priority, subtasks), the calendar, the “My tasks” tab and the widget home page read the same data.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/vue-tableau.png"><img src="docs/captures/clair/vue-tableau.png" alt="Task board by status, with one swimlane per person" width="100%"></picture>

<table>
  <tr>
    <td width="50%">
      <b>The tree, in your own order</b><br>
      Every task in a tree, with number, priority, planned and elapsed time. Drag a row to reorder it, or move it up, down and across levels with the arrows.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/reclasser.png"><img src="docs/captures/clair/reclasser.png" alt="Tree view, a task dragged above another"></picture>
    </td>
    <td width="50%">
      <b>Who is busy, and when</b><br>
      The workload view crosses tasks and people over the cut-over night: double bookings show in red, the histogram shows who is overloaded.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/vue-charge.png"><img src="docs/captures/clair/vue-charge.png" alt="Workload view: tasks by people matrix and load histogram"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>A home page to start the day</b><br>
      Your upcoming, overdue and finished tasks, recent interventions and the team, as widgets everyone arranges their own way.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/accueil.png"><img src="docs/captures/clair/accueil.png" alt="Home page with its widgets"></picture>
    </td>
    <td width="50%">
      <b>Locked-out admin? Root only</b><br>
      Lost password or TOTP: <code>sudo mind-mapper-secours</code> on the server restores access, with a way back at every question and an entry in the audit log.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/acces-secours-terminal.png"><img src="docs/captures/clair/acces-secours-terminal.png" alt="Break-glass assistant in a root terminal"></picture>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%">
      <b>The whole intervention at a glance</b><br>
      Full screen: progress of each phase, key points in pink, dependencies as dotted lines.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/carte-plein-ecran.png"><img src="docs/captures/clair/carte-plein-ecran.png" alt="The whole map in full screen"></picture>
    </td>
    <td width="50%">
      <b>Go / No go, up close</b><br>
      Blocking items stand out, the task lead is marked with a star.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/panneau-en-grand.png"><img src="docs/captures/clair/panneau-en-grand.png" alt="A task panel shown across the full width"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>The addressing plan</b><br>
      Fifteen devices, four networks. The firewall that took the gateway's address is caught.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/plan-adressage.png"><img src="docs/captures/clair/plan-adressage.png" alt="Addressing plan with address checks"></picture>
    </td>
    <td width="50%">
      <b>An Excel schedule becomes an intervention</b><br>
      Type detected, owners and dates picked up, the type's usual tasks added if you want them.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/import-document.png"><img src="docs/captures/clair/import-document.png" alt="Preview of an intervention built from an Excel file"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>Members and their role</b><br>
      Project lead, technician or viewer, intervention by intervention.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/membres.png"><img src="docs/captures/clair/membres.png" alt="Managing the members of an intervention"></picture>
    </td>
    <td width="50%">
      <b>Customisation</b><br>
      Name, logo, light and dark theme, task states, checklist templates, intervention types.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/personnalisation.png"><img src="docs/captures/clair/personnalisation.png" alt="Customisation tab"></picture>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%">
      <b>The PDF report, in your colours</b><br>
      Progress, deviations spotted on their own, checklists with who ticked what, addressing plan and log.
      <img src="docs/captures/clair/rapport-pdf.png" alt="First page of an intervention's PDF report">
    </td>
    <td width="50%">
      <b>The template library</b><br>
      A successful intervention becomes a template; the next one starts from it.
      <img src="docs/captures/clair/modeles.png" alt="Templates tab">
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>Export for the committee</b><br>
      Excel, PDF, PowerPoint or CSV, keeping the filters and columns of the view.
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/captures/sombre/export-menu.png"><img src="docs/captures/clair/export-menu.png" alt="Export menu in the filtered Tree view"></picture>
    </td>
    <td width="50%">
      <b>The steering workbook</b><br>
      Indicators, cross summaries, a pivot table, Gantt and workload, all recalculated by the spreadsheet.
      <img src="docs/captures/exports/classeur-synthese.png" alt="Summary sheet of the Excel workbook">
    </td>
  </tr>
</table>

## Try it in five minutes

You need Python 3.12 or later and Node 22.

```bash
git clone https://github.com/oolphin/mind-mapper.git && cd mind-mapper

# API, with the demo data used for the screenshots
cd api
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export MM_DATABASE_URL=sqlite+aiosqlite:///./demo.db MM_COOKIE_SECURE=false
python -m scripts.seed_vitrine "choose-a-password"
uvicorn app.main:app --reload
```

```bash
# Interface, in a second terminal
cd web && npm install && npm run dev
```

Open http://localhost:5173 and sign in with `camille.durand@demo.fr` and the password you chose. You land on four interventions that are already well under way: the Nantes datacenter move, the segmentation of the Lyon head office, the integration of an acquired company and a Wi-Fi rollout. The demo content itself is in French.

To see what each profile can do, also try `karim.benali@demo.fr` (technician), `sophie.martin@demo.fr` (read only) and `admin@demo.fr` (administrator).

Tests, checks and conventions are in [CONTRIBUTING.md](CONTRIBUTING.md) (in French).

## Install on a server

No Docker, no configuration file to write. Copy one file to a freshly installed Linux server (Debian, Ubuntu, Fedora, RHEL, AlmaLinux, Rocky), run it as root and answer three questions:

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

A few minutes later, a summary gives you the address, the login and a temporary password. Running the same file again updates the app, with a backup first and an automatic rollback if anything fails. The file is attached to every version on the Releases page.

Locked-out administrator (lost password or TOTP)? On the server, **as root or with sudo**: `sudo mind-mapper-secours`.

Every option is in the wiki: **[English overview](https://github.com/oolphin/mind-mapper/wiki/English)**, then [Installation](https://github.com/oolphin/mind-mapper/wiki/Installation) (in French).

> Mind Mapper holds network diagrams and addressing plans. Keep it behind a VPN or an identity-aware proxy rather than exposing it straight to the Internet.

## Documentation

Everything else is in the **[wiki](https://github.com/oolphin/mind-mapper/wiki/)**: start with the [English overview](https://github.com/oolphin/mind-mapper/wiki/English) and the [Features](https://github.com/oolphin/mind-mapper/wiki/Features) page. The detailed guide is written in French for now.

## Get involved

Mind Mapper is made by people from the field, for people in the field. Your feedback counts, even if you never write a line of code.

- **Found a bug?** Open an [issue](https://github.com/oolphin/mind-mapper/issues/new/choose) with the "Bug" template.
- **Missing something for your next migration?** That's what the "Idée" (idea) template is for. Tell us about the intervention, we'll take care of the feature.
- **Want to code?** Read [CONTRIBUTING.md](CONTRIBUTING.md): setup, conventions and how to propose a change. Issues and pull requests in English are welcome.
- **Security issue?** No public issue please, write to contact@thetekitpro.fr (see [SECURITY.md](SECURITY.md)).

If the tool helps you, a ⭐ on the repository helps other teams find it.

---

## Licence

Mind Mapper is free software, released under the [GNU AGPL-3.0](LICENSE) licence. You may use it, study it, change it and share it. If you offer a modified version to other people, including as a service reached over a network, you must give them access to the source code of that version, under the same licence.

If these terms don't fit your use, a commercial licence can be discussed: contact@thetekitpro.fr.

---

© 2026 Guy SOW / LAB-INF0. Contact: contact@thetekitpro.fr
