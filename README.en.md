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

| | |
|---|---|
| 🗺️ **A map you can work with** | Phases, milestones and tasks as a mind map. Drop a tile onto another to attach it, draw a line to say "this one first". A task waiting on an unfinished step shows it on its own. Move a phase and its subtasks follow along, wobbling a little on the way (hold Alt to move it alone). |
| ↶ **Room for mistakes** | Ctrl+Z and Ctrl+Y across the whole map: deleted tile, overwritten title, wrong attachment, checklist. A deleted task comes back with its subtasks and people. Deleted interventions go to a bin and can be restored for 30 days (adjustable). Undo never overwrites a colleague's work. |
| ✅ **Checklists that hold up in the field** | Blocking items, reusable templates (switch, server, re-IP, cutover, acceptance), lists pasted from Excel or a text file, tick boxes right on the map tile, progress that rolls up to the phase. Technicians tick, the project lead sees it. |
| 📊 **Progress at a glance** | A coloured ring on every tile, worked out from subtasks and checklists at every level, with an adjustable weight per task. Overall progress for the whole intervention at the top of the map, and a list of what is left for each person, which you can highlight on the map. |
| ⚡ **Boxes that tick themselves** | After a re-IP, a ping, a TCP port, a web page or a DNS record checks the checklist item and ticks it once green. Checks run from the server, limited to the addressing plan's networks, and every run goes to the audit log. |
| ⌨️ **Ctrl+K to move fast** | A command palette finds a task, a tab or an intervention in a few keystrokes. And when a phase reaches 100%, the map celebrates, quietly. |
| 🕒 **Timeline and rollback** | A Gantt chart built from the dependencies on the map: durations, intervention window, critical path in red, tasks running past their due date. Every task has its rollback step, and the point of no return shows on the map as well as in the Gantt. The rollback plan reads in the order you run it, with the latest time to decide. |
| 🗂️ **Map, tree, list, board, calendar or workload** | The same plan reads as a mind map, a tree with columns (no., priority, %, planned, elapsed, due) and combinable filters, a list grouped by phase, a board by status (drag a card to move it forward, with a per-column task limit and swimlanes by person or by phase) a calendar where you drag a task onto another day, or a workload view: a tasks × people matrix that spots double bookings, with each person's load as a histogram. Tasks can be reordered freely in the tree, the list, the workload view and the timeline, by drag and drop or with the arrows (up, down, change level), and the map follows. Nothing is copied from one view to another, and Ctrl+Z works everywhere. The “My tasks” tab gathers everything assigned to you across all your interventions, sorted by date. |
| 🏠 **A home page that tells you where to start** | On sign-in: your upcoming, overdue and finished tasks, your recent interventions, the team's workload, the next windows and a notepad. Everyone shows, arranges and widens their own widgets. |
| 🧭 **The diagram you need** | Detailed, phase, people, milestone and planned vs actual Gantt charts, roadmap, burndown, burnup, S-curve and earned value, cumulative flow, workload histogram, Pareto, Eisenhower, risk matrix, stakeholder power / interest grid, SWOT, MoSCoW, ITIL change workflow, V-model, work breakdown chart (WBS), tree, radial tree, treemap, sunburst, flowchart, swimlanes, sequence, state diagram, PERT network, dependency graph, timeline, Ishikawa, RACI matrix, workload heatmap, phases × statuses matrix, donut, a network diagram of the addressing plan and an application dependency map. The registers (risks, stakeholders, SWOT, changes, applications) are filled in below the drawing. All drawn from the map, filterable, clickable, exportable as SVG or PNG. |
| 👥 **Several people per task** | Drag people's badges onto tiles, a star marks the task lead. The cabling contractor can be on the map without having an account. |
| 🌙 **D-Day mode** | A screen for the night of the intervention: the time, time elapsed, end of window and point of no return in large print, progress, what each person is working on and what comes next. A "Blocked" button asks for the reason and tells the project lead straight away. |
| 🔔 **Told at the right time** | A notification when a task is assigned to you, when the one you depend on is done, or when a task gets blocked. In the app out of the box, and by email, Teams or webhook once the administrator opens them. Nothing leaves the server otherwise. |
| 🌐 **An addressing plan that checks for you** | Old and new network, VLAN, gateway. Duplicates, out-of-range addresses, a device sitting on the gateway's address and overlapping networks are flagged straight away. All-or-nothing CSV import. |
| 📄 **Your Excel schedule becomes a map** | Drop an Excel, Word, PDF or CSV file: phases, tasks, owners, dates, checklists and the addressing plan are proposed. You review, fix, create. The analysis runs locally, with no AI and no outside service. |
| 🌍 **In English or in French** | Everyone picks their language in the top bar; on a first visit the application follows the browser. Messages, dates and the built-in templates all follow. What the team types stays as typed. |
| 🌗 **Light, dark or system** | Everyone switches mode with one click in the top bar, and « system » follows the computer, so it turns dark on its own in the evening. Contrast stays readable whatever colour you pick. |
| 🎨 **Your colours** | Name, logo, main colour, palette, fonts, density, state labels, intervention types and starting maps are all changed from the interface, with a live preview. |
| 🧾 **The report in one click** | A neat PDF in your colours, ready to hand to the client: progress, deviations spotted on their own, checklists with who ticked what, addressing plan, log and sign-off box. In English or French. |
| 📚 **A template library** | A successful intervention becomes a template in one click, and the next one starts from it, with due dates shifted to the new start. Teams share templates as files. |
| 🔁 **Export, re-import** | A whole intervention fits in one versioned JSON file that you can load on another installation. |
| 🏢 **Domain accounts over RADIUS** | Optional: teams sign in with their AD account through NPS, FreeRADIUS or privacyIDEA. PAP, CHAP, MS-CHAP v1 and v2, EAP-MD5, EAP-MSCHAPv2, the server's own second factor plus the app's TOTP, admin role taken from groups. A test screen shows the server's answer and attributes. Details (in French) in [docs/RADIUS.md](docs/RADIUS.md). |
| 🔒 **Serious about security** | Local accounts with argon2id, TOTP, per-intervention roles, append-only audit log, strict headers, hardened systemd service. Locked-out admin: break-glass command for root on the server only ([docs/ACCES-SECOURS.md](docs/ACCES-SECOURS.md), in French). Details in [SECURITY.md](SECURITY.md). |
| 📦 **Up and running in minutes** | One file, three questions, and everything else happens on its own: packages, database, Python, HTTPS, administrator account. Debian, Ubuntu, Fedora, RHEL, AlmaLinux, Rocky. No Docker. |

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

<details>
<summary>Tests and checks</summary>

```bash
cd api && pytest -q && ruff check . && bandit -q -r app
cd web && npm run i18n:check && npm run build
```

The API documentation is at http://localhost:8000/api/docs, in development mode only.
</details>

## Install on a server

Nothing to prepare beforehand, no Docker, no configuration file to write. Copy one file to a freshly installed Linux server, run it, answer three questions:

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

1. the DNS name your team will use to reach the server;
2. the HTTPS port (443 by default; if it is already taken, the script says so and offers the next free one);
3. the first administrator's login, `admin@mind-map.local` by default, or any domain you prefer.

A summary shows up, you confirm, and the script handles the rest: system packages, PostgreSQL, Python and its virtual environment, API, interface, hardened systemd service, HTTPS reverse proxy (Caddy or nginx), daily backup, SELinux and firewalld. A few minutes later, a final summary gives you the address to open, the login and a random temporary password, shown only once.

On first sign-in, the administrator picks a password, then scans a QR code to turn on two-factor authentication. Two screens, and they land in the app, ready to create a first intervention or import an Excel schedule.

The file is attached to every version on the Releases page. Running the same file again updates the app without asking anything, with a database backup first and an automatic rollback if anything fails. For automated deployments, everything can also be passed as options (`--yes`) or environment variables.

Administrator lost their password or TOTP phone? On the server, **as root or with sudo**: `sudo mind-mapper-secours`. A step-by-step assistant restores access, and none of this can be done from the web ([docs/ACCES-SECOURS.md](docs/ACCES-SECOURS.md), in French).

| Distribution | Default proxy |
|---|---|
| Debian 13, Ubuntu 24.04 | Caddy |
| Fedora 44 and later | Caddy |
| RHEL 9 and 10, AlmaLinux, Rocky Linux | nginx |

The installer speaks French. Every option, updating, uninstalling, using a certificate from your own PKI and changing the port are described in **[docs/INSTALLATION.md](docs/INSTALLATION.md)** (in French).

> Mind Mapper holds network diagrams and addressing plans. Keep it behind a VPN or an identity-aware proxy rather than exposing it straight to the Internet.

## Where things stand

Version 0.1. What works today: accounts and permissions, interactive mind map, D-Day mode, notifications (in-app, email, Teams, webhook), timeline with critical path and rollback plan, checklists and templates, automatic checks, command palette, several people per task, checked addressing plan, creation from a document, PDF report, template library, export and import, customisation, English and French interface, audit log, native install with updates and automatic rollback.

What's next: monitoring, deliverables, OIDC sign-in, NetBox integration. The roadmap is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and the [mock-up](prototype/index.html), which opens in a browser without a server, already shows those screens.

## Get involved

Mind Mapper is made by people from the field, for people in the field. Your feedback counts, even if you never write a line of code.

- **Found a bug?** Open an [issue](https://github.com/oolphin/mind-mapper/issues/new/choose) with the "Bug" template.
- **Missing something for your next migration?** That's what the "Idée" (idea) template is for. Tell us about the intervention, we'll take care of the feature.
- **Want to code?** Read [CONTRIBUTING.md](CONTRIBUTING.md): setup, conventions and how to propose a change. Issues and pull requests in English are welcome.
- **Security issue?** No public issue please, write to contact@thetekitpro.fr (see [SECURITY.md](SECURITY.md)).

If the tool helps you, a ⭐ on the repository helps other teams find it.

## Layout

```
install.sh  Full installation in one file (and build of the standalone file)
api/        FastAPI API, SQLAlchemy model, Alembic migrations, tests
web/        React + TypeScript + Vite interface
docs/       Guide, installation, architecture, screenshots (in French)
prototype/  Standalone mock-up in a single HTML file
```

---

## Licence

Mind Mapper is free software, released under the [GNU AGPL-3.0](LICENSE) licence. You may use it, study it, change it and share it. If you offer a modified version to other people, including as a service reached over a network, you must give them access to the source code of that version, under the same licence.

If these terms don't fit your use, a commercial licence can be discussed: contact@thetekitpro.fr.

---

© 2026 Guy SOW / LAB-INF0. Contact: contact@thetekitpro.fr
