# Changelog

All notable changes to **OmniTrack** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Joining a Meet records your time**: Join starts it, Leave or the Meet's end saves it as a Work Session on your own block (`omnitrack/api/meet_attendance.py`). Only minutes not already recorded are added, so a stopwatch running over the Meet is never counted twice. Someone who does not join gets no time.
- **A Meet can be cancelled** by its organiser, alone or with its later dates.
- **A Meet can be changed** by its organiser before it starts: title, time, people, guests, project, link and agenda, for this date or the later ones too. A new time asks everyone to reply again; any other change keeps the replies.
- **`scripts/smoke_meet_dialog.cjs`** (in `test:smoke`) uses the Meet dialog on the built bundle: tabs, form, replies, editing, Escape, and axe-core on each view.
- **Frappe Flow support** (`omnitrack/flow_tools.py`). On a site with Flow, OmniTrack adds four Flow Tools and an OmniTrack agent: `omnitrack_lookup` reads and runs without asking; `omnitrack_session`, `omnitrack_schedule` and `omnitrack_tasks` change data and show the person what will be saved, notes in full, before they run. They call the same functions as the FAC tools, so every rule holds. A refused write is rolled back to a savepoint, because Flow commits the request after a tool fails. Synced on install, migrate, when Flow is installed later and when its first model is enabled; removed on uninstall. Flow stays optional. FAC keeps working and will be retired later (docs/OMNITRACK_FLOW_INTEGRATION.md).
- **`omnitrack/tests/test_flow_tools.py`** (24 tests, in `test:fixtures`), **`scripts/check_flow_tools.mjs`** (in `test:static`) and 13 mutants in `run_mutation_tests.cjs`.

### Removed
- **Three public Workspaces that were never requested**: `My Workstation`, `Operations & Delivery Hub` and `OmniTrack Command Center`. Their fixtures are deleted and `install.py::_ensure_workspaces()` no longer creates them, so `after_migrate` cannot bring them back; the corresponding Workspace, Desktop Icon and Workspace Sidebar records were cleared from ommnomi.local.

### Fixed
- **The room's live event no longer lists who is in it.** It went to every desk user, project clients included. Each open page now asks the server, which answers only those who may see the room.
- **A block you planned yourself and called "Huddle: ..." is not cancelled** by the clean-up of unused huddles. Only blocks a huddle made are.
- **Room and huddle actions** accept POST only.
- **A dialog's buttons stay in sight.** On a laptop screen the Meet form ended above "Schedule Meet", with nothing to show there was more below. In every dialog the buttons now stay at the bottom while the form scrolls.
- **A Meet no longer assumes India time.** The time zone field was filled with `Asia/Kolkata` on every site, so elsewhere a block without its own zone showed the wrong hour when edited. It now uses the site's time zone.
- **Meet actions** (schedule, answer, personal link, copying time to others) accept POST only.
- **A Meet that was cancelled, or that you were taken out of, can no longer be accepted** from a page opened before.
- **The Start and End time boxes have a name** for screen readers, in every dialog that asks for a time.
- **Huddles stay alive and say what happened**: every poll restarted the heartbeat, so people dropped out of a huddle they were still in. The tab gets its own title back afterwards, and whoever invited hears when the invite is declined or runs out. A huddle past midnight is kept on both days.
- **Joining a Meet from two tabs, or at the same moment as a colleague**, failed with a server error on MariaDB 11.6 and later. The request is now tried again (`utils/clash_retry.py`).
- **Approving a day billed plans nobody worked**: a block without recorded time became an ERPNext Timesheet with its planned hours. Only worked blocks do now, and a Meet without recorded time never does.
- **Colleagues' hours by name**: the heatmap, plan adherence, block status, block creation, offline sync and Timesheet creation took any person's name over HTTP. Each now asks `permissions.require_user_access`.
- **Times at midnight**: a session starting at 00:00 was read as having no start (`utils/session_time.py`).
- **Huddle invites arrive at once**: the room listened on `frappe.realtime`, which the workstation page does not have, so every invite, decline, extension and ending waited for the next poll. It now uses the page's own socket, and the poll is a fallback every 60 s instead of 15 s.
- **Every meeting link must be a real one** (the room, huddles, Meets, and personal, project and client links): `https://meet.google.com`, or a site an admin lists under OmniTrack Settings, Other Meeting Sites Allowed. A project or client link is refused when it is saved, not skipped later. A link saved earlier on any other site is no longer offered until that site is listed.
- **Closing the tab leaves the room** at once instead of after three minutes. A reload or a second open tab keeps the person in.
- **Duplicate `OmniTrack` desktop tile**: the exported fixture still carried the pre-rename identity `OmniTrack Operations & Workforce Cockpit` while `install.py` ensured `OmniTrack`, so the site maintained one record and shipped the other. Fixture and `install.py` now agree on `OmniTrack`.

### Added
- **`omnitrack/tests/test_workspace_fixtures.py`**: filesystem-only invariants (no DB) asserting that the only public Workspace shipped is `OmniTrack`, that each fixture's identity matches its own folder, that `install.py` ensures exactly the shipped names, and that the pre-rename string is gone from the app.
- **`npm run test:fixtures` / `test:fast`** wired in `package.json`.

## [1.2.1] - 2026-09-17

### Fixed
- **Workstation Dropdown Keyboard Trap & Shielding**: Added WAI-ARIA 1.2 deterministic focus management to `FDropdownMenu` with circular arrow-key navigation (<kbd>ArrowDown</kbd>, <kbd>ArrowUp</kbd>, <kbd>Home</kbd>, <kbd>End</kbd>), `e.stopPropagation()` isolation, and focus restoration to the trigger button upon close or <kbd>Escape</kbd>.
- **Truncated Option Visibility**: Added native HTML `title` attributes on truncated dropdown menuitem labels, ensuring long task and workflow labels remain readable via browser tooltips without expanding menu bounds.
- **2D Roving Grid Keyboard Isolation**: Shielded the attention tasks table keyboard handler (`onAttentionGridKey`) so keystrokes inside open dropdowns or workflow triggers do not trigger unwanted row jumps.
- **Automated Interaction Regression Suite**: Added `scripts/test_workstation_interactions.cjs` validating spatial bounding, WAI-ARIA focus contracts, and event isolation across the Workstation interface.

## [1.2.0] - 2026-09-13

### Added
- **Frappe Assistant Core (FAC) Integration**: Exposes 6 domain tools (`omnitrack_get_my_workspace`, `omnitrack_plan_work_blocks`, `omnitrack_log_work_session`, `omnitrack_quick_create_task`, `omnitrack_quick_timer_action`, `omnitrack_get_eod_reconciliation`) via Model Context Protocol (MCP) and whitelisted Frappe API methods.
- **Generic Permission-Based Cross-User Management**: Authorized users (managers, administrators, or users granted Frappe User Permissions / reporting hierarchy) can manage workstations, schedule blocks, create tasks, and log timesheets on behalf of any employee within their permitted scope.
- **Defensive ERPNext Timesheet Synchronization**: Automatically resolves and maps `Employee` records from user accounts, fallbacks for `Activity Type` records (`Execution`, `Break`, `Leave / Absence`), and ensures proper `from_time`/`to_time` intervals so duration hours are reliably preserved by the ERPNext timesheet controller.
- **Work Session Source Tagging**: Added `AI Assistant` to the `OmniTrack Work Session` `logged_via` Select field options and introduced automatic normalization of external client source labels.

### Fixed
- **Workstation Permission Queries**: Purged legacy hardcoded username filtering from `get_workstation_data`, `permissions.py`, and `www/omnitrack.py` in favor of generic Frappe role and user permission scoping.
- **Workstation Task List Parsing**: Corrected dictionary extraction in `get_my_workspace` so task rows and attention items are cleanly mapped for assistant context.

## [1.1.0] - 2026-09-13

### Added
- **Canonical Domain Model Codification**: Formally codified the 4-tier domain hierarchy (`Project` ──< `Task` ──< `Planned Work Block` ──< `OmniTrack Work Session`) grounded in the *"For Whom / What / When / Did"* operational taxonomy.
- **Dual-Mode Runtime Engine**: First-class support for both **Mode A (Pure Frappe Standalone)** using native Frappe `User`, `ToDo`, and `work_item`, and **Mode B (ERPNext Enterprise)** with bidirectional linkage to `tabProject`, `tabTask`, `tabTimesheet`, and `tabEmployee`.
- **2-Pane Focus Workstation (`/omnitrack`)**: Ergonomic split-interface featuring active session timer on the left and rapid progressive micro-line milestone logger on the right (<kbd>Enter</kbd> to log).
- **Full-Focus Elevation Mode (<kbd>Shift + S</kbd>)**: Elevates the running timer into a distraction-free modal dialog for deep-work focus.
- **Interval Union Overlap Algorithm**: Resolves overlapping calendar blocks via greedy interval union ($\mu \circ \bigcup$), ensuring aggregate daily commitment hours can never exceed 24.0h.
- **Official OmmNoMi Vector Branding**: Integrated official SVG vector lockups across documentation to guarantee crisp, theme-aware rendering on GitHub dark and light modes.
- **Spec-Compliant HTML5 Tree Verification**: Automated `scripts/check_www_html.py` using `html5lib` to prevent nested interactive controls from breaking Frappe in-DOM templates.

### Changed
- **De-Jargonized Human-Centric Terminology**: Replaced intimidating gaming/aerospace acronyms ("HUD") with "Focus Workstation", and replaced complex LaTeX formulas with intuitive "Promise vs. Reality" Plan Adherence scoring.
- **Positioning for Remote Teams & Multi-Client Agencies**: Redesigned README with clear persona value propositions for remote managers, multi-client agencies, freelancers, and clients demanding transparency.
- **Strict Plan vs. Actual Separation**: Unbound stopwatch sessions are authentically classified under `task_nature = 'Unplanned Work'`, eliminating retroactive plan fabrication.

### Fixed
- **Stop Button Resurrection Loop**: Fixed session stop state persistence in `api.py` and `omnitrack.html` by explicitly clearing user cache and default values upon session completion.
- **Child Session Enrichment**: Bulk-load `tabOmniTrack Work Session` child rows in `get_workstation_data`, ensuring the timeline accurately renders logged execution bars.
- **WHATWG HTML5 Parser Button Nesting**: Fixed button nesting in workstation filter dropdown trigger to prevent early tag ejection.

## [1.0.2] - 2026-09-13

### Added
- **Workstation Timesheet Adjust & Session Validation**: Added validation rules for session note entries and duration clamping.
- **Frappe UI Dialog Abstractions**: Native dialog wrappers for work block scheduling and cancellation.

### Changed
- **Cross-Device Sync Reliability**: Real-time event broadcasting over Frappe Socket.IO (`omnitrack_session_synced`) paired with explicit Redis cache eviction.

## [1.0.1] - 2026-09-04

### Added
- **GitHub Actions CI/CD Workflows**: Automated test runners, pull request labelers, release drafters, and issue templates.
- **Open-Source Governance & Community Guidelines**: Added `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md`, and `SUPPORT.md`.

## [1.0.0] - 2026-09-04

### Added
- **Initial Release**: Production release of OmniTrack (Universal Workforce, Task Sync & Split-Shift Engine).
- **Split-Shift Engine**: Discontinuous morning/evening shifts with automatic midnight boundary crossing.
- **Plan Adherence Index (PAI)**: Real-time execution tracking comparing planned calendar commitments against actual logged hours.
- **Anti-Fraud Temporal Governance**: 2-day user timesheet edit horizon and historical plan immutability.
- **Zero-Trust Cross-Site Sync**: Cryptographic HMAC-SHA256 signed replication between parent and branch Frappe sites.
- **Autonomous Attendance Synthesis**: Directly generates standard Frappe/ERPNext `Attendance` records from verified work sessions.
