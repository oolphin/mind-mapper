Mind Mapper puts a whole infrastructure intervention on a single map: phases, tasks, who does what, checklists, timeline, rollback plan and the final report. It is built for integrators, infrastructure and network teams, IT departments and contractors who run datacenter moves, server, switch, router and firewall migrations, wifi roll-outs, workstation renewals and re-IP projects.

The interface is available in English and French. The detailed guide in this wiki is written in French for now; the [Features](Features) page gives the full picture in English.

## Install on a server

Copy one file to a freshly installed Linux server (Debian 13, Ubuntu 24.04, Fedora 44+, RHEL 9 and 10, AlmaLinux, Rocky Linux), check it and run it as root:

```bash
sha256sum -c mind-mapper-install.sh.sha256
sudo bash mind-mapper-install.sh
```

Three questions (DNS name, HTTPS port, first administrator), a summary to confirm, and the script does the rest: packages, PostgreSQL, Python virtual environment, API, interface, hardened systemd service, HTTPS reverse proxy, daily backup, SELinux and firewalld. The final summary shows the address, the login and a temporary password, once. Running the same file again updates the app, with a backup first and an automatic rollback if anything fails. Every option is described on the [Installation](Installation) page (in French).

## Locked-out administrator

Lost password, lost TOTP phone or a locked account, and no other administrator to help: on the server, **as root or with sudo**, run

```bash
sudo mind-mapper-secours
```

A step-by-step assistant picks the account, sets a generated or typed password (never shown), removes the TOTP if needed, lifts the brute-force lock and closes sessions. Type `<` to go back to the previous question, `q` to quit without changing anything. Each use is written to the audit log. None of this can be done from the web. Details on [Accès de secours](Accès-de-secours) (in French).

## Pages of this wiki

| Page | What it covers |
|---|---|
| [Premiers pas](Premiers-pas) | first sign-in, first intervention, creating one from a document, export and import |
| [La carte](La-carte) | the mind map: tiles, links, dependencies, status, progress, undo |
| [Check-lists](Check-lists) | pasted lists, ticking on the map and in the tree, list, board, workload and My tasks views, automatic checks |
| [Chronologie et retour arrière](Chronologie-et-retour-arrière) | Gantt, critical path, point of no return |
| [Les vues](Les-vues) | tree, list, board, calendar, workload, home page, my tasks, reordering |
| [Équipes](Équipes) | teams, managers, field workers, shared tasks, member profile |
| [Disponibilités et temps passé](Disponibilités-et-temps-passé) | leave, on-call duty and part-time in the workload view, timesheet (the only source of time spent, also read by the cost module), planned vs actual, exports |
| [Diagrammes](Diagrammes) | the 38 diagram types and governance registers |
| [Plan d'adressage](Plan-d'adressage) | addressing plan and checks |
| [Jour J](Jour-J) | D-Day screen |
| [Notifications](Notifications) | bell, email, Teams, webhooks |
| [Commentaires](Commentaires) | comment thread on each task, @ mentions, checked attachments |
| [Rapports planifiés](Rapports-planifiés) | scheduled reports by email, Teams or webhook, with the steering files attached |
| [Agenda](Agenda) | subscribe Outlook or Google Calendar to your tasks or to an intervention |
| [Rapport et modèles](Rapport-et-modèles) | PDF report and template library |
| [Couleurs](Couleurs) | colour coding of phases, tasks and interventions, shown in every view and export |
| [Recette](Recette) | acceptance sign-off for a task, a phase or the whole intervention, reserves to lift, PDF acceptance record |
| [Portail client](Portail-client) | client portal: read-only page per guest with progress, milestones, published documents, and acceptance sign-off |
| [Demandes de changement](Demandes-de-changement) | change requests (RFC) with an approval board, maintenance windows, freeze periods and a change calendar |
| [Livrables](Livrables) | deliverables: technical architecture document, operations handbook, rollback procedure and change form, filled from the intervention and exported to PDF or Word |
| [Exports de pilotage](Exports-de-pilotage) | steering exports: Excel workbook with pivot table and charts, PDF pack, PowerPoint slides, CSV |
| [Thèmes des exports](Thèmes-des-exports) | themes for exported files: solid, gradient, band or diagonal backgrounds in your own colours, readable text guaranteed |
| [Modèles PowerPoint](Modèles-PowerPoint) | import your company's own PowerPoint template (.potx or .pptx, macros rejected); exported presentations are built on its masters, logo and fonts |
| [Comptes et personnalisation](Comptes-et-personnalisation) | accounts, language, theme, labels |
| [Sécurité](Sécurité) | brute force, passwords, two-factor, sessions and alerts, CVE scans, HTTPS certificates |
| [RADIUS](RADIUS) | domain accounts over RADIUS |
| [SSO](SSO) | single sign-on with OpenID Connect (Entra ID, Keycloak, Google…) or SAML 2.0 (ADFS…), groups mapped to roles and teams, test from the admin screen |
| [Architecture](Architecture) | how it is built, data model, roadmap |
