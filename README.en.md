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
  <img src="https://img.shields.io/badge/install-offline%2C%20no%20Docker-0d3346" alt="Offline install, no Docker">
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
  <img src="docs/captures/carte-animee.gif" alt="Dragging a person onto a task, moving a tile, opening the task and ticking a check" width="100%">
</p>

Built for integrators, infrastructure and network teams, IT departments and service providers who handle, one after the other:

- full company or IT migrations (merger, acquisition, new information system);
- site or datacenter moves;
- server, switch, router and firewall migrations;
- Wi-Fi rollouts, workstation refreshes, network segmentation, re-IP.

## What it changes

| | |
|---|---|
| 🗺️ **A map you can work with** | Phases, milestones and tasks as a mind map. Drop a tile onto another to attach it, draw a line to say "this one first". A task waiting on an unfinished step shows it on its own. |
| ✅ **Checklists that hold up in the field** | Blocking items, reusable templates (switch, server, re-IP, cutover, acceptance), progress that rolls up to the phase. Technicians tick, the project lead sees it. |
| 👥 **Several people per task** | Drag people's badges onto tiles, a star marks the task lead. The cabling contractor can be on the map without having an account. |
| 🌐 **An addressing plan that checks for you** | Old and new network, VLAN, gateway. Duplicates, out-of-range addresses, a device sitting on the gateway's address and overlapping networks are flagged straight away. All-or-nothing CSV import. |
| 📄 **Your Excel schedule becomes a map** | Drop an Excel, Word, PDF or CSV file: phases, tasks, owners, dates, checklists and the addressing plan are proposed. You review, fix, create. The analysis runs locally, with no AI and no outside service. |
| 🌍 **In English or in French** | Everyone picks their language in the top bar; on a first visit the application follows the browser. Messages, dates and the built-in templates all follow. What the team types stays as typed. |
| 🎨 **Your colours** | Name, logo, colours, state labels, intervention types and starting maps are all changed from the interface. |
| 🔁 **Export, re-import** | A whole intervention fits in one versioned JSON file that you can load on another installation. |
| 🔒 **Serious about security** | Local accounts with argon2id, TOTP, per-intervention roles, append-only audit log, strict headers, hardened systemd service. Details in [SECURITY.md](SECURITY.md). |
| 📦 **One file to install it** | Debian, Ubuntu, Fedora, RHEL, AlmaLinux, Rocky. No Docker. An offline version exists for isolated networks. |

## Screenshots

All screenshots come from the demo data set that ships with the code. Companies, people and addresses are made up. They show the French interface; the FR / EN buttons in the top bar switch it to English.

**The map and a task's details.** On the left, a datacenter move, phase by phase. On the right, the selected task, its people and its checklist.

![Mind map of a datacenter move, with a task's detail panel](docs/captures/carte-et-checklist.png)

<table>
  <tr>
    <td width="50%">
      <b>The whole intervention at a glance</b><br>
      Full screen: progress of each phase, key points in pink, dependencies as dotted lines.
      <img src="docs/captures/carte-plein-ecran.png" alt="The whole map in full screen">
    </td>
    <td width="50%">
      <b>Go / No go, up close</b><br>
      Blocking items stand out, the task lead is marked with a star.
      <img src="docs/captures/panneau-en-grand.png" alt="A task panel shown across the full width">
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>The addressing plan</b><br>
      Fifteen devices, four networks. The firewall that took the gateway's address is caught.
      <img src="docs/captures/plan-adressage.png" alt="Addressing plan with address checks">
    </td>
    <td width="50%">
      <b>An Excel schedule becomes an intervention</b><br>
      Type detected, owners and dates picked up, the type's usual tasks added if you want them.
      <img src="docs/captures/import-document.png" alt="Preview of an intervention built from an Excel file">
    </td>
  </tr>
  <tr>
    <td width="50%">
      <b>Members and their role</b><br>
      Project lead, technician or viewer, intervention by intervention.
      <img src="docs/captures/membres.png" alt="Managing the members of an intervention">
    </td>
    <td width="50%">
      <b>Customisation</b><br>
      Name, logo, light and dark theme, task states, checklist templates, intervention types.
      <img src="docs/captures/personnalisation.png" alt="Customisation tab">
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

A single file does the whole installation: packages, PostgreSQL, service account, API, interface, hardened systemd service, HTTPS reverse proxy (Caddy or nginx), daily backup, SELinux and firewalld.

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

The file is attached to every version on the Releases page. There is also an offline version (about 800 MB) for servers with no Internet access. The same file handles updates, with a database backup first and an automatic rollback if anything fails.

| Distribution | Default proxy |
|---|---|
| Debian 13, Ubuntu 24.04 | Caddy |
| Fedora 44 and later | Caddy |
| RHEL 9 and 10, AlmaLinux, Rocky Linux | nginx |

The installer speaks French. Every option, updating, uninstalling, using a certificate from your own PKI and changing the port are described in **[docs/INSTALLATION.md](docs/INSTALLATION.md)** (in French).

> Mind Mapper holds network diagrams and addressing plans. Keep it behind a VPN or an identity-aware proxy rather than exposing it straight to the Internet.

## Where things stand

Version 0.1. What works today: accounts and permissions, interactive mind map, checklists and templates, several people per task, checked addressing plan, creation from a document, export and import, customisation, English and French interface, audit log, native install online and offline.

What's next: monitoring, deliverables, post-intervention PDF report, OIDC sign-in, NetBox integration. The roadmap is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and the [mock-up](prototype/index.html), which opens in a browser without a server, already shows those screens.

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
