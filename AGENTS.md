# OmniTrack Developer & Agent Guidelines

These rules apply to all tasks and agents in the **`omnitrack`** repository.

## Brand Standards
- The company name MUST ALWAYS be written as **`OmmNoMi`** or **`OmmNoMi Automation LLP`** in footers.
- Brand Colors:
  - Blue (Ethical & Excellence): `#4285F4`
  - Green (Ecological & Equity): `#34A853`
  - Red (Entrepreneurial): `#EA4335`
  - Yellow (Enthusiasm): `#FBBC05`
  - Purple (Empowerment): `#673AB7`

## Git Attribution & Policy
- Follow strict OmmNoMi bench guidelines: do not include AI co-authorship trailers in git commits.
- Commits and pushes are strictly made on user instruction with author identity `OmmNoMi Automation <ommnomi.automation@gmail.com>`.
- Core branch flow: `develop` (active development), `feat/core-split-shift-engine` (feature work), `main` (production release).

## Domain Model (read this first)
- **`docs/DOMAIN_MODEL.md` is canonical** for what Project, Task, Planned Work Block and Work Session mean. Where code disagrees with it, the code is the bug.
- The four layers answer four different questions — **Project = for whom, Task = what, Planned Work Block = when, Work Session = did**. Never collapse Block and Session: a Block is a *commitment made before* the work, a Session is a *child row recording* the work. `quick_timer_punch` creating a Planned Work Block on Stop is the defect that motivated the document.
- Never write the word "timesheet" unqualified. Say **Work Session** (child row), **Planned Work Block** (commitment), or **ERPNext Timesheet** (billing doc, absent on `ommnomi.local`).

## Frappe Engineering Rules
- **Configuration changes behaviour, or it does not exist**: OmniTrack is one product configured per customer, for teams of any size and kind of work. A setting earns its place only if it changes what people see or what the app does. Today 15 of the 46 OmniTrack Settings fields are never read, and the 13 `enable_*` flags only feed `get_system_status`, which the app never calls (ROADMAP: "One app, configured per customer"). Never add a switch without the code that reads it. Prefer a few plain choices (how work is organised, who reviews time, whether clients see projects, where hours go) over many flags. Team size is never a setting: the app adapts to what it finds (managers get people pickers, a site with Projects gets the Projects page).
- **No customer is special in code**: who sees a project comes from `permissions.projects_for(user)`, never from a customer's name. `scripts/check_projects.mjs` fails on a customer name in `src/` or `omnitrack/`.
- **Zero Monkey Patching**: Standard hooks, DocEvents, and Permission Queries only.
- **REST & HMAC Security**: All inter-bench live sync endpoints must sign and verify payloads via SHA-256 HMAC.

## Deployment-Specific Gotchas (learned the hard way)
- **ERPNext and Frappe HR are optional.** `ommnomi.local` has ERPNext 16.50 (setup done, with demo data) and, since 2026-10-07, Frappe HR (`Employee Goal`, `Appraisal`, `Leave`). Other customer sites may have neither, and then assigned work comes from `ToDo` (ids carry a `todo:` prefix). Guard every optional-doctype reference with `frappe.db.exists("DocType", "<name>")` or the page 500s on one site while working on another. Never add them to `required_apps`. The boot's `has_projects` flag tells the app whether the Projects page exists. `scripts/check_optional_apps.mjs` guards the rules below.
- **`bench get-app` rewrites `sites/apps.txt`** from the `apps/` folder, so an app that is present but not installed (here `omniservey`) gets listed and every bench command fails importing it. Check `apps.txt` after any get-app.
- **ERPNext's asset build needs Node 24**, while the shell's default node is 18. OmniTrack's own `npm run build` works on 18. After `install-app`, restart the bench, or the running workers do not know the new app.
- **Adding a Project User sends a welcome email.** ERPNext's Project emails each new Project User whose `welcome_email_sent` is 0. When creating projects for a client from a script, set `welcome_email_sent=1` on each row unless the owner wants the invitation sent.
- **Frappe 16 `get_all` refuses an expression in `order_by`** ("Invalid field format in Order By"), for example `exp_end_date is null, exp_end_date asc`. Order by plain fields and sort in Python. `check_projects.mjs` guards it.
- **`Document._validate_links` runs before `validate`.** A controller cannot skip a link check from `validate` or `before_save`. A Link to a DocType the site lacks (Project, Task, Timesheet or Customer on a plain Frappe site) fails the save with "Options must be a valid DocType". Mix in `OptionalLinks` (`omnitrack/utils/optional_links.py`) before `Document` on any controller with such links.
- **Endpoints open to guests verify a signature first.** `receive_sync_event` accepts a payload only when an Active OmniTrack Remote Connection's HMAC secret signed it (`hmac.compare_digest`). There is no fallback secret. A whitelisted function that writes another person's records (`synthesize_employee_attendance`) checks the manager role itself, and internal callers use the unwrapped `_synthesize`.
- **A Time field keeps only the time of a date and time, with no error.** `start_time = "2026-10-08 10:45:00"` saves as 10:45 on the row's own `work_date`; the date is gone. Any hand parser that splits on ":" reads it as an hour of "2026-10-08 10" and fails, and `calculate_duration` used to swallow that and write 0.0. Read every incoming block time with `omnitrack/utils/block_slot.py` (`block_slot`, `split_stamp`, built on `frappe.utils` `get_time`/`get_datetime`/`getdate`), before any past-date check or write, and turn its `ValueError` into a `frappe.ValidationError`. Never write another parser (`time_math.pad_time`, `mins_of` and `time_str` use `get_time` too): `frappe.utils` already reads times, datetimes and the timedelta a Time field comes back as (`get_time(timedelta(days=1))` is midnight, MariaDB's 24:00:00).
- **Frappe's `assign_to.add` checks the caller, not the assignee, and it notifies.** It refuses only when the session user can't read the document; an assignee without access gets it shared (or a throw when document sharing is off), and Frappe sends an assignment notification. So never call it from a probe or a test on a real site. A planned block's person must be on its task: the Planned Work Block controller adds them with `assign_to.add` and refuses a block on someone else's to-do (`omnitrack/utils/task_parity.py`). Don't book blocks around it with `db_insert`.
- **`Project.actual_time` counts only ERPNext Timesheets.** OmniTrack's logged time lives in Planned Work Blocks, so the Projects page sums logged hours from blocks itself.
- **CSRF token on `www/` pages: never read `frappe.local.session.data.csrf_token` directly.** For Administrator / freshly-created sessions it is `None`, which renders as the literal string `"None"` (or `""`) into the page and makes client POSTs fail. Use `from frappe.sessions import get_csrf_token; ctx.csrf_token = get_csrf_token()` — it generates *and persists* a token so `X-Frappe-CSRF-Token` validates. (`omnitrack/www/omnitrack.py`.)
- **Frappe returns HTTP 417 for *any* server-side `frappe.throw` / `ValidationError`, not only CSRF failures.** When a whitelisted call 417s, read `response.exception` / `_server_messages` before assuming it is a token problem — it is usually a Select-field option mismatch or a validation error.
- **A saved desktop layout hides tiles added after it was saved (Frappe 16, upstream-bug candidate).** Once a user arranges `/desk` (Edit Layout, drag, folders), Frappe stores a `Desktop Layout` for them, and `frappe.desktop_utils.arrange_layout` (`desktop_icons.bundle.js`) draws only the icons in that saved list. A Desktop Icon created later, like OmniTrack's from `_ensure_desktop_icon`, exists, is not hidden and passes every permission check, yet never shows for that user, with no error. On ommnomi.local (no saved layouts) the tile shows. On ommnomi.in (2026-10-12) it was missing while OmniDesk and OmniQuery showed. The user fix: right-click an empty spot on `/desk` → Reset Layout (it deletes their `Desktop Layout`; their arrangement is lost). Don't work around it from OmniTrack by editing other users' layouts. The real fix is upstream: `arrange_layout` should append permitted boot icons that the layout doesn't mention.
- **Select-field option changes need `bench --site <site> migrate`.** Editing `options` in `planned_work_block.json` (e.g. adding `🌴 Leave` / `🤒 Absent` to `task_nature`) does nothing until migrate syncs the DocType; until then inserts with the new value throw "cannot be … It should be one of …".
- **To check a Frappe Cloud deploy, fetch the bundle with the page's `?v=`.** On ommnomi.in the bare `/assets/omnitrack/dist/omnitrack.bundle.js` is served from the proxy cache (`cache-control: immutable`, `x-proxy-cache: HIT`) and keeps the old code after a successful deploy. `www/omnitrack.html` loads it with a new `?v=` on each deploy, so people get the new code on their next page load. Read that `v` from the signed-in `/omnitrack` page (2026-11-09: 1794190151 before, 1794214695 after). A deploy with no DocType or patch change runs as a "Pull" site update, with no migrate.

## Jinja2 & Vue.js 3 Template Rules
- **Escape Vue Mustache Syntax**: When building single-page applications or portals inside Frappe's `www/` directory (e.g., `omnitrack.html`), always wrap Vue 3 template tags in Jinja2 `{% raw %} ... {% endraw %}` blocks to prevent Jinja evaluation collisions and **Server Error 417**.
- **Responsive & Zero-Overflow UI**: All PWA UI components must use Vue 3 with responsive styling, Frappe UI design tokens, and no horizontal or vertical layout overflow.

## Historical Data Migration & Company Splitting
- **Company Splitting Cut-Off Date**: `2024-09-02`.
  - All timesheets, timelogs, and work blocks dated **before 2024-09-02** belong to company `Nomeshwer Sharma` (dynamically match `Nomeshwar Sharma` if needed).
  - All timesheets, timelogs, and work blocks dated **on or after 2024-09-02** belong to company `OmmNoMi Automation LLP`.
- **Native Project & Task Hierarchy**: Historical AppSheet phases are flattened and consolidated directly into native Frappe `Project` and `Task` documents. Do not create an intermediary `Phase` DocType.
- **Cryptographic Auditability**: All imported or synthesized `Planned Work Block` records must carry a SHA-256 hash in `cryptographic_hash`.

## Cloud & Production Migration Invariants
- **Desk File Manager Ingestion**: On Frappe Cloud, CSV files are uploaded via Desk File Manager (`/app/file`). Importers must resolve them from `frappe.get_site_path("private", "files")` without requiring SSH/root access.
- **System Console Sandbox (`safe_exec`)**: Whitelist methods with `@frappe.whitelist()` and execute via `frappe.call(...)` to avoid `__import__ not found` errors.
- **ERPNext Group Tasks**: Parent milestone/phase tasks must always have `is_group = 1` set before child tasks reference them.
- **Bulk Insert**: Use `frappe.db.bulk_insert()` for datasets >1,000 records to prevent 60-second Gunicorn/Nginx HTTP timeouts.
- **Clean Request Hooks**: Never place bare `print()` statements in `before_request` hooks to avoid fatal `BrokenPipeError: [Errno 32]`.

## Confidential Data Protection
- Never commit raw customer timesheet CSVs or personal timelog dumps to git. Strict `.gitignore` rules must remain active for all `.csv`, `Empire_NoMi*`, and `media_*` files.

## Temporal Governance & Workstation Invariants
1. **Which days time can be logged on** (OmniTrack Settings):
   - `log_days_back` (default 15): an employee logs, changes or deletes time on the last N days, today counted as day 1. A manager (`is_omnitrack_manager`: System Manager, HR Manager, OmniTrack Manager or Admin) reaches any day.
   - `payroll_closed_through` (permlevel 1, HR Manager and System Manager write it): HR sets it after running payroll, usually to the last day of last month. Nobody, managers included, logs, changes, moves or deletes time on or before that day. Payroll is checked before the manager exemption.
   - One rule, one place: `permissions.check_timesheet_date_permission`. The API calls it for the new day and, on an edit, the day a session leaves; a delete checks the session's own day. `PlannedWorkBlock.validate()` checks only added, changed or removed sessions, so a block on a closed day can still be approved. Timesheet DocEvents call it too, but skip `ignore_permissions` saves, which are OmniTrack's own API saves that already checked.
   - The client mirrors it in `logDayRefusal` (`src/utils/timesheetEntry.js`), fed by `log_days_back` and `payroll_closed_through` in the planner and system-status payloads. A refused day or a refused save is said inside the entry box (`entryRefusal`, `role="alert"`), never as a toast behind it.
   - Frappe reads an empty Date on a Single as `0001-01-01`, so `get_payroll_closed_through` treats year 1 as not set.
   - `scripts/check_log_window.mjs` and `omnitrack/tests/test_unit_governance.py` (in `npm run test:fixtures`, no site needed) guard it.

2. **A plan is for time still to come**:
   - Nobody (managers and Administrator included) plans or moves a block to an earlier day, to a day on or before `payroll_closed_through`, or, today, to a slot that has already ended (an end at or before its start is the next morning). Time already worked is logged, not planned.
   - One rule, one place: `permissions.plan_refusal` says why (or None), `check_plan_date` throws it. It runs in `book_work_block`, `create_planned_work_block`, `update_work_block` (when the day or times change), `reschedule_work_block` (on where the block goes, so a missed block can still be moved forward) and `tasks.reschedule_unfinished_tasks` (whose default day falls to tomorrow when today's slot is over).
   - The client mirrors it in `planRefusal` (`src/utils/planWindow.js`), with the same words: the Plan and Reschedule dialogs say why in a `role="alert"` line and hold Save / Move block, `submitBooking` refuses before it posts, a planner drag onto a refused slot springs back with a toast, and Plan opened on a past day starts on today.
   - The one exception is a block made to hold time already logged: `fac.log_work_session` sets `frappe.flags.omnitrack_block_for_logged_time` around its own `book_work_block` call, in `try`/`finally`. Flags are request-local, so no caller can send it. Set it nowhere else.
   - A block whose day has passed stays locked as before: `delete_work_block`, `PlannedWorkBlock.validate()` and `PlannedWorkBlock.on_trash()`.
   - `scripts/check_plan_window.mjs` and `test_unit_governance.TestPlanWindow` guard it.

3. **Workstation Session Terminology & UX Protocol**:
   - Action terminology for starting a timesheet session against a task/block is strictly **"Start Session"** with a play icon (FeatherIcon `play`, never a glyph). Never use meeting/video metaphors such as "Join Focus Session".
   - A session started by mistake or abandoned can be thrown away without creating an empty timesheet using the 2-step **Discard** action.
   - Stopping a session with an empty line log must prompt for confirmation (`Stop anyway`) to prevent accidental blank timesheets.
   - On session stop, immediately snapshot elapsed time and reset the live stopwatch display to `00:00:00` so a standby HUD is never mistaken for an active running session.

4. **Web & Template Cache Clearing**:
   - Whenever editing Frappe portal/web views (`www/*.html`), always clear the site cache (`bench --site [sitename] clear-cache`) and re-verify before claiming fixes.



## Gotcha: the session HUD is NOT in `www/omnitrack.html`

The live "Current Session" card is `src/timesheet_session/SessionBox.vue`, built by
`yarn build` into `omnitrack/public/dist/timesheet_session_box.bundle.{js,css}`.
Editing the matching-looking markup in `www/omnitrack.html` changes nothing.
`www/omnitrack.html` owns only the chrome around it (the elevated popup shell,
the FAB, the page app).

## Gotcha: Jinja inside `{% raw %}` is not substituted

`www/omnitrack.html` wraps its whole body in `{% raw %}` (line ~106 to ~6663).
Any `{{ ... }}` inside reaches the browser literally. Two live bugs came from this:

* `<script src=".../timesheet_session_box.bundle.js?v={{ ... }}">` — the src was a
  fixed literal string, so the browser cached the bundle forever and rebuilt HUD
  code never shipped. Now the tag steps out with `{% endraw %}...{% raw %}` and
  uses `asset_bust` (the bundle's mtime, set in `www/omnitrack.py`).
* `const socketPort = {{ frappe.conf.socketio_port or 9003 }};` — the literal
  braces were a `SyntaxError` that killed the entire inline script and blanked
  the page.

## Gotcha: Vue inline handlers must be expressions

`@click="if (x) y = false"` is compiled as `$event => (if ...)` — a template
compile error that renders an empty `#app` with no useful console message. Use
`@click="x && (y = false)"`.

## Gotcha: `watch()` evaluates its source once at creation

Even a getter source (`() => dayTimeline.value`) throws if the ref is declared
later in `setup()`. Register such watches inside `onMounted()`.

## Gotcha: frappe-ui Button names and icons (0.1.278)

* Button binds `:aria-label="label"` *after* `$attrs`, so a passed `aria-label` is replaced by `undefined`. Always name a Button with the `label` prop.
* With no default-slot text and no `icon` prop or `#icon` slot, Button renders `label` as **visible** text. An icon drawn only in `#prefix` therefore shows a truncated "P…" beside it. Icon-only Buttons use `icon="feather-name"`, which makes the label screen-reader-only. Test 1 guards this.
* `data-*` attributes keep their values (the older note saying they were dropped is wrong for 0.1.278).
* The `tooltip` prop is for a few words plus a shortcut. Never repeat the visible text.
* Blue fails contrast: subtle blue is about 4.1:1 and solid blue under white text about 3.5:1. A primary Button is `variant="solid" theme="blue" class="!bg-blue-700 hover:!bg-blue-800"`.
* frappe-ui's type scale is a step smaller than Tailwind's: `text-xs` 12px, `text-sm` 13px, `text-base` 14px. Card titles want `text-lg`.

## Gotcha: no emojis or glyphs, and old ones stay readable
`scripts/check_no_glyphs.cjs` fails on any emoji or pictograph in user-facing code (comments and docstrings are skipped). Older Raven recaps start with an emoji, so `collaborationStore` matches them through an escape (`'\u23F1'`), which the check does not see. Read legacy values that way; never write a new one.

## Gotcha: Dropdown vs Combobox

`Dropdown` has no search box. Use it only for short, fixed action menus (the `SHORT_MENUS` allow-list in `scripts/test_workstation_interactions.cjs`). Any list built from data (teammates, projects, activity types, tasks) must be a searchable `Combobox`.

A `Combobox` bound with `:model-value` + `@update:model-value` can emit its display text instead of an option value. Validate the emitted value against the options before acting on it (see `setSelectedEmployee`).

Every frappe-ui component a template uses, `FeatherIcon` included, must be listed in `src/frappeUiComponents.js`.

## Gotcha: tests must never leave data on ommnomi.local

ommnomi.local is the owner's shared, working site. Python tests that insert Planned Work Blocks, ToDos or Users must clean up in `tearDown` and must not commit. Run them on a throwaway site. Past runs left 147 test blocks and 255 test ToDos there. They were deleted on 2026-10-07 (see ROADMAP); do not refill it. A test that deletes a block must use `delete_doc` so its child rows go too. Raw deletes left 28 orphan Work Session rows.

On this bench, ommnomi.local is the only site with OmniTrack installed (2026-10-12), so there is no throwaway site to run them on yet; make one (`bench new-site` + `install-app omnitrack`) with the owner's OK rather than running them here. `test_stopwatch.py` is doubly unsafe on a live site: `setUp` deletes Administrator's active session from Redis (`frappe.cache.hdel`), which no rollback undoes, so a real running session on that account would vanish.

## Gotcha: `switch_active_session` saved only sessions on a block

Until 2026-10-12 it logged the ending session only when it had a `trackerBlockName`. A session on no block was overwritten by the next one with nothing saved, while the dialog said "Ends now and is saved". It now saves that session through `quick_timer_punch`, as Stop does. It also used to invent a note ("Session completed before switching to …") when the person wrote nothing; now a short log refuses the switch and the session keeps running. Any new "end this session" path must save in both cases and in the person's words.

## Workflow

After editing `www/*.html`: `bench --site <site> clear-website-cache`, then reload
with a cache-busting query. After editing anything under `src/`: `yarn build` first.

## Gotcha: in-DOM templates are parsed by the browser, not by Vue

Everything under `omnitrack/www/*.html` is an in-DOM template. The browser's HTML
parser sees it first, so two things an SFC tolerates silently destroy the page:

* self-closing a non-void element (`<f-dropdown … />`) — the browser keeps it
  open and it swallows the rest of the document;
* nesting a control in a control (`<button>` inside `<button>`) — the parser
  closes the outer one early, every following `</div>` lands on the wrong
  element, and the close walks up through `<main>` and `#app`.

The symptom is not an error: `#app` ends up holding only HEADER/NAV/MAIN, the
rest of the markup spills into `<body>`, and raw `{{ mustaches }}` render.

Run `env/bin/python scripts/check_www_html.py` before shipping any `www/*.html`
edit. It parses with html5lib and fails on exactly those structural errors;
regex balancers and Python's `html.parser` both report these files as balanced.

## Gotcha: `restoreActiveSession` must carry the stop guard itself

`fetchWorkstationData` restored the server's `active_session` with no stop guard,
and the stop path calls it right after `sync_active_session(null)` — which is
fire-and-forget. The refresh raced the clear, found the row still active and put
the session straight back, so **Stop looked like it did nothing at all**. Guards
belong in `restoreActiveSession`, the one choke point every caller passes
through, not in each caller. The ended-session set is mirrored into
`localStorage` (`omnitrack_ended_sessions`) so a second tab cannot push a
stopped session back either.

## Gotcha: lock the page on `<html>` only, never write `body` overflow

`document.scrollingElement` here is `<html>`, so `overflow:hidden` on
`documentElement` locks the page. Never write `body.style.overflow`: frappe-ui
dialogs (reka) lock `<body>` themselves and, on close, restore whatever
`body.style.overflow` was when they opened. If our code had already set it to
`hidden`, reka saves that as the "original" and puts it back after we unlock.
The page then stays frozen: with `<html>` visible, body's `hidden` propagates to
the viewport. This happened on every f-dialog close, and the user hit it after Stop
in the 30-minute reminder. All page locking goes through
`setScrollLock(owner, open)` in `src/utils/scrollLock.js`, counted per owner;
`scripts/check_scroll_lock.mjs` enforces it. Scripted `window.scrollTo` still
moves an `overflow:hidden` page, so verify with the inline styles and
`getComputedStyle(document.scrollingElement).overflowY`, not by scripting a scroll.

## Gotcha: Dropdown keyboard navigation leaks into grid shortcuts

When an attention grid or list view listens to keyboard events (`ArrowUp`, `ArrowDown`, `Home`, `End`), opening a dropdown menu inside a cell can cause keystrokes to bleed into the grid handler, moving rows in the background.

Two defensive layers are mandatory:
1. **Grid Shielding**: Global/grid keydown listeners MUST immediately return if the event originated inside an active menu:
   ```javascript
   if (ev.target && (ev.target.closest('[role="menu"]') || ev.target.closest('[data-f-dropdown-menu] [role="menu"]'))) {
     return;
   }
   ```
2. **Menu Event Containment**: The dropdown component must call `e.stopPropagation()` on all internal menu navigation keys (`ArrowDown`, `ArrowUp`, `Home`, `End`, `Escape`, `Enter`).
3. **Deterministic Focus Restoration**: When closing via `Escape` or item selection, focus must restore back to the invoking trigger button (`_triggerEl.focus()`).

## Gotcha: Truncated option labels must carry native title tooltips

Long workflow action labels (e.g., *"Convert to Sales Invoice with Linked Delivery Note"*) and state transitions truncate with `.truncate`. Without `:title="item.label"`, users cannot inspect the full string on hover and must click blindly. Always bind `:title="item.label"` on truncated text elements and enforce responsive max-width bounds (`max-w-[min(30rem,calc(100vw-2rem))]`).


## 🏛️ World-Class Frappe Engineering, Reuse & Code Organization Invariants

### 1. Mandatory Reuse of Existing Built Functionality
* **Do Not Reinvent the Wheel**: Before introducing any new table, API endpoint, or UI modal, exhaustively inspect and reuse existing core structures:
  - Time Tracking & Plans: Always reuse `Planned Work Block`, `OmniTrack Work Session`, `OmniTrack Output Metric`, and standard `Timesheet`. Never create parallel data models.
  - UI Component Layer: Always reuse standardized workstation controls (frappe-ui `Dialog`, `Button`, `Combobox`, `Dropdown`, `TextInput`, registered in `src/frappeUiComponents.js`). Prohibit ad-hoc HTML native inputs that break WCAG 2.2 AA standards.
  - Work Session Logging: Consolidate all session logging through `log_work_session` and `quick_timer_punch`. Do not scatter divergent time-writing logic across different files.

### 2. Frappe Native, Efficient & Secure
* **Native ORM & Transaction Safety**: Always use Frappe document methods (`doc.append()`, `doc.save()`, `doc.insert()`) which automatically handle validation, timestamps, and database rollback on exceptions.
* **Strict Permission & Temporal Boundaries**:
  - Enforce `can_access_user_data()` and `check_timesheet_date_permission()` on every mutating endpoint.
  - Prohibit raw unparameterized SQL queries (`frappe.db.sql("... %s ...", (val,))`).
* **High-Performance Redis Caching**:
  - Store in-flight state (stopwatch ticks, heartbeats, pairing) in Redis cache (`frappe.cache.hget` / `frappe.cache.hset`) with graceful fallback to durable database persistence (`frappe.db.set_default`).
* **Realtime Pub/Sub**:
  - Broadcast multi-device events via native Frappe WebSocket rooms (`frappe.publish_realtime(...)`).

### 3. Clean Code Organization & Refactoring Invariants
* **Surgical Module Separation**:
  - Permissions and date rules belong strictly in `omnitrack/permissions.py`.
  - Notifications, push relays, and service worker bridges belong in `omnitrack/notifications.py`.
  - Core business logic, stopwatch APIs, and planner endpoints belong in `omnitrack/api.py`.
  - Background cron tasks belong in `omnitrack/tasks.py` / scheduled hooks.
* **Zero Debt Characterization**:
  - Every enhancement or refactor MUST include automated tests in `omnitrack/tests/` (Python backend) and `scripts/test_workstation_interactions.cjs` (Frontend & A11y).
  - Never accept changes that fail `check_www_html.py` (HTML5 spec parser) or `check_www_js.cjs` (VM compilation).



## Gotcha: an unregistered component is silent in production
A production Vue build renders an unregistered `<f-button>` as an inert custom element with no warning (this is how dialogs once rendered inline and buttons lost their styling). `scripts/check_component_registry.cjs` resolves every `_resolveComponent()` in every SFC template against `app.component(...)` in `src/main.js`, the SFC's `components`, and the frappe-ui globals. Register new shared components in `main.js` (Pascal and kebab names).

## Gotcha: views only see their own props and setup
Extracted SFC views get no access to the workstation. Declare dependencies with `useWorkstationContext([...names])`; `scripts/check_sfc_ctx.cjs` verifies the list covers every `_ctx.x` in the template. Also avoid passing values declared later in the facade into composable `opts` bags (const TDZ); pass functions.

## Gotcha: never take a calendar date from `toISOString()`
`new Date(ms).toISOString().split('T')[0]` is the **UTC** date. In IST, anything between 00:00 and 05:30 local comes out as yesterday. This made `restoreActiveSession` evict live sessions as "prior-day zombies". Use `getLocalTodayISO(date)` (useWorkstationShell) or build `YYYY-MM-DD` from `getFullYear/getMonth/getDate`.

## Gotcha: "today" and the running session both cross midnight
`todayDate` was set only when data loaded, so a page left open overnight kept yesterday as today, and the running bar was drawn only on "today" from its start time, so a session started at 6:00 pm fell off both days at 00:00. Anything that draws the running session on a day asks `liveSpanOn(day, startTime)` (`src/utils/liveSpan.js`) for the part on that day, never `startTime`'s hours alone; the now clock (`watch(nowMinute)` in `useWorkstationEod.js`) moves `todayDate` on at midnight. `scripts/check_live_across_midnight.mjs` guards both.

## Gotcha: the session box's two columns are a viewport breakpoint
`SessionBox.vue`'s grid is `lg:grid-cols-12`, a viewport media query, so even inside a narrower dialog it has two columns from 1024px. Anything placed by column count reads the same query (`tasksUnderLog`, `matchMedia('(min-width: 1024px)')`), not the box's width, and mounts one copy in the pane it shows in so the tab order follows what is seen.

## Gotcha: a held finger cannot switch off scrolling with touch-action
Setting `style.touchAction = 'none'` after a press-and-hold does nothing for that touch: browsers read `touch-action` when the finger lands, so the first move still scrolls and the pointer gets `pointercancel`. To let a held finger draw (calendar range, Day at a glance range, block move), keep a `@touchmove` listener on the scroller from the start (Vue's is not passive) that calls `preventDefault()` only while a drag is active (`onTimelineTouchMove`, `onPlannerTouchMove`). A listener added on `window` after the hold is too late: Chrome treats the touch as non-blocking when no blocking listener was there at touchstart. Never put `touch-none` or `touch-pan-x` on a lane that sits in a scrolling page; that takes the vertical scroll away. `scripts/check_drag_pick_range.mjs` guards it.

## Gotcha: frappe-ui dialogs have no z-index (0.1.278)
`.dialog-overlay` stacks only by DOM order, so anything positioned with a z-index (the sticky header z-40, the planner now-line and hovered blocks z-20) paints over an open dialog. `src/styles/main.css` lifts `.dialog-overlay` to z-50. Keep page chrome below 50.

Every frappe-ui popover (TimePicker list, DatePicker calendar, Dropdown, Combobox) is portalled to `<body>` in a `[data-reka-popper-content-wrapper]`. reka copies the content's own `z-index` (auto) **inline** onto that wrapper, so once the overlay is lifted the popovers open behind their dialog. `main.css` sets the wrapper to `z-index: 60 !important`, and the `!important` is required. `scripts/check_dialog_popovers.cjs` guards it.

## Gotcha: a document-level Escape handler must skip `defaultPrevented`
frappe-ui popovers close themselves on Escape and call `preventDefault()` (TimePicker uses `@keydown.esc.prevent`). A `document.addEventListener('keydown')` handler that closes dialogs on Escape (`onPlannerKeydown` in `useWorkstationEod.js`) therefore sees that same key too, and one Escape closes both the list and the dialog. Start every such handler with `if (e.defaultPrevented) return;`. Guarding the dialog component alone is not enough. That was the first fix tried, and it did nothing.

reka's Combobox and MultiSelect are the exception: they close on Escape **without** `preventDefault`, so `defaultPrevented` is false when a bubble-phase document handler runs. Also return when `popoverOpen()` (`src/utils/popover.js`) is true. At that moment the list's content is still rendered. `_slashFocus` (`useWorkstationShortcuts.js`, which minimizes the session popup) checks both, and so does `onPlannerKeydown`, through its capture-phase `notePopoverEscape`. Test with a real key press in the browser. A synthetic `dispatchEvent` from a script does not open the list first, so it proves nothing.

## Gotcha: TimePicker and Combobox attrs (frappe-ui 0.1.278)
* `TimePicker` drops every attr (its Popover has `inheritAttrs: false`), so `aria-label`, `class` and `id` passed to it do nothing. Style its input from a wrapper (`[&_input]:h-9`).
* `TimePicker` with `:options` shows the option's `label` in the list but formats the input itself ("1:45 pm").
* `TimePicker` (with `allowCustom`) selects its whole value on **every** click (`onClickInput` calls `selectAll()` after `nextTick`), and there is no prop to turn that off: `allowCustom: false` makes the input readonly. On a phone that means a tap can never place the caret. The browser also moves the caret only after the click handlers have run, so the selection read in a click handler is stale. `DayTimeFields.vue` notes the tap point on `pointerdown` (only when the field already had focus), then after the click places the caret with the browser's own `document.caretPositionFromPoint`, keeping a range the person dragged. Don't measure text yourself.
* `Combobox` puts `id` and any other attrs (`data-autofocus`) on its input, so `<label for="that-id">` names it and FDialog can focus it.
* `MultiSelect` never focuses the search box inside its list: it waits for an `openAutoFocus` event that reka's Combobox does not emit. Opened with the keyboard, typing goes nowhere and Enter shuts the list. Pass `@update:open="focusListSearch"` (`src/utils/popover.js`) and return it from `setup()`. `scripts/check_field_focus.mjs` guards it.
* `Combobox` accepts `variant` and `size` (they render as `data-variant`/`data-size` on its anchor). The anchor is `inline-flex`, so make it full width from a wrapper: `[&_div[data-variant]]:w-full`.

## Gotcha: a dialog owns the keyboard
The app's "is a dialog open" test is `document.querySelector('[role="dialog"][aria-modal="true"]')`; reuse it, don't write another. SessionOverlay sets `aria-modal` only while it is raised. Page shortcuts in `useWorkstationShortcuts.js` must stop at the top dialog: "/" goes to that dialog's own log (`[data-entry-line]`), and letter shortcuts do nothing. The running session's card is the one dialog whose log (`[data-session-input]`) the shortcuts already serve.

## Gotcha: the scroll lock follows what is shown
A dialog component can stay mounted while hidden. Locking the page because it is mounted left TimeLog impossible to scroll. Lock on the surface that is shown (`shown`), and guard it in `check_scroll_lock.mjs`.

## Gotcha: `bench run-tests` on ommnomi.local
It fails before any OmniTrack test runs, because ERPNext's test records need setup data this site does not have. Don't create that data on ommnomi.local to get past it (tests must leave nothing there). Add `--skip-before-tests` and name the module: `bench --site ommnomi.local run-tests --skip-before-tests --module omnitrack.omnitrack.doctype.planned_work_block.test_planned_work_block`.

## Gotcha: Raven's routes
`/app/raven` (→ `/desk/raven`) is Raven's Desk *workspace*, a list of DocTypes. The chat app is `/raven`. The OmniTrack Desk workspace is `/desk/omnitrack`.

## Activity (task_nature) is Work, Break or Away
Planned-ness is the block's `unplanned` Check, never an activity. Every stored, remembered or emitted value goes through `to_kind` (`omnitrack/utils/activity.py`) / `toKind` (`src/utils/activity.js`). Never patch a stored live-session default (`omnitrack_active_session`); normalise on read. `scripts/check_activity_kinds.cjs` keeps py, js and the DocType options in step.

## Gotcha: migrate syncs a DocType only when its JSON `modified` is newer
Editing a DocType JSON without bumping `modified` past the database's value is silently skipped by `bench migrate`. A JSON with no `modified` key at all (`omnitrack_settings.json`) is compared by `migration_hash` instead, so any content change syncs. Migrate's `dashboard_chart` rewrites only bump `modified`; revert them rather than commit them. A Single DocType has no table, so `frappe.db.has_column` throws on it.

## Gotcha: reka popovers read blurry
reka places `[data-reka-popper-content-wrapper]` with a fractional `translate()` and writes `will-change: transform` inline, so the list rasterises off the pixel grid. `main.css` sets `will-change: auto !important` on it; `check_dialog_popovers.cjs` guards it.

## Gotcha: focus after picking from a Dropdown
reka's DropdownMenu hands focus back to its trigger after the menu has closed, which is later than `nextTick` and later than `setTimeout(0)`. To move focus elsewhere after a pick, listen once for `focusin` on the trigger's wrapper and refocus from there (`TaskFormDialog.ask`).

## Gotcha: a dialog takes focus back after it closes
A frappe-ui (reka) Dialog remembers what had focus when it opened and focuses it again once its
close animation ends, later than `nextTick` and `setTimeout(0)`. A dialog answer that opens work
elsewhere ("Adjust times" opens the session box) lost its focus to the page behind (the week
strip). Use `handFocus(getTarget)` (`src/utils/focusHandOff.js`): it focuses the target and puts
focus back if it is taken without a press, then lets go. `check_live_adjust.mjs` guards it.

## Gotcha: DatePicker drops attrs and opens on focus (frappe-ui 0.1.278)
* `DatePicker` sets `inheritAttrs: false` and passes on only `class` and `style`: an `aria-label`,
  `aria-haspopup` or `label` on `<DatePicker>` never reaches its input. Wrap it in
  `<div v-input-attrs="{ 'aria-label': ..., 'aria-haspopup': 'dialog' }">` (`src/utils/popover.js`);
  `check_field_focus.mjs` fails on a bare one. TimePicker drops attrs the same way.
* Its input opens the calendar on focus and on click, and the calendar takes focus inside that
  focus handler, so `focusin` never reaches the field. To note the field, listen for `focus` in
  the capture phase (`@focus.capture`, `window.addEventListener("focus", ..., true)`).
* On Escape, reka gives focus back to the field, which opens the calendar again: from the
  keyboard it could never close. `quietReopenOnEscape` (installed in `main.js`) holds that focus
  back from the field, and gives the field focus back when a calendar or TimePicker leaves it on
  `<body>` (outside a dialog nothing else does). A calendar lets go of focus only after
  `setTimeout(0)`; wait for its `focusout`.
* A mouse click opens the calendar without focusing the input; note `pointerdown` too.
* TimePicker's list is a fixed `w-44` with `truncate` on each option; `main.css` lets it grow.

## Gotcha: TimePicker swallows every Escape (frappe-ui 0.1.278)
`TimePicker` has `@keydown.esc.prevent` and blurs its field on Escape, list open or not. A
container's bubble-phase Escape (which skips `defaultPrevented`) never closes anything, and focus
falls to `<body>`. Catch Escape in the capture phase on the container (`@keydown.esc.capture`),
let it through while `popoverOpen()`, and otherwise `preventDefault()` + `stopPropagation()`
before closing (`SessionControlsPane.onAdjustEscape`).

## Gotcha: Task chat is an ERPNext Task's only
`raven_bridge._resolve_task_doctype_and_id` calls any unknown id a Task, so a block's name or a
`todo:` ref sent as `task_id` reached `Raven Channel.insert` and failed on the link, with an Error
Log each time. `get_or_create_task_channel` now returns None unless the Task exists, and
`useSessionChat.connectedTaskId` is only ever a block's `task` or an assigned row with
`kind === 'Task'`. `check_task_chat.mjs` guards both ends.

## Gotcha: frappe-ui Tabs has no visible keyboard focus (0.1.278)
`Tabs` (reka TabsRoot/TabsList/TabsTrigger) gives roving focus and an animated indicator. Its default trigger, though, is a bare `<button>` with no focus style, and its list carries `p-1 px-5 gap-5`, which you cannot override from outside. Until that changes, the app's tab bars use the Material tab in `src/utils/materialTab.js` (`TAB`, `INDICATOR`, `COUNT`, `tabTone`, `countTone`), shared by the session pane and the Projects page. `check_dialog_popovers.cjs` fails if a view defines its own copy. On a tab, a focus ring must be **inset** (`focus-visible:ring-inset`) on a padded target. An outer ring on a bare label is clipped by the bar's underline into a broken box.

## Gotcha: there are two `planned_work_block.json` files
The DocType Frappe syncs is `omnitrack/omnitrack/doctype/planned_work_block/`. The top-level `omnitrack/doctype/` folder is a stale copy (it has a "Flagged" option the live one lacked, which is how Flag broke without anyone noticing). Edit only the inner one, bump `modified`, then migrate. `check_block_reminders.mjs` reads the inner one.

## Gotcha: an approval's undo lives in the cache
`approve_work_blocks` stores what each approval replaced under `omnitrack:undo-review:<block>` for `UNDO_REVIEW_SECONDS` (30 s; the toast offers 5). `undo_block_approval` reads it back. Do not widen the window into a general "unapprove". That is a separate product decision (ROADMAP).

## Gotcha: `data-cell` is used by more than one list
The live session popup's task checkboxes and the entry sheet's task list both use `data-cell="r:c"`. A browser probe must scope its query to the sheet (`[aria-labelledby="session-drawer-title"] [data-cell=...]`). An unscoped one focuses a checkbox outside the modal sheet. The sheet then closes on focus-out and the probe reports a roving bug that is not there.

## Gotcha: the entry sheet's task list
- `get_work_session` sends each task with `workflow`, `state` and `actions` (`_with_workflow`), only for tasks the viewer may read. The row's own `status` is a snapshot; the document is the truth.
- A move from the sheet calls `openTaskForm(task, { ask })`, which lands on that move's confirm step. Never call `execute_task_workflow_action` from a list.
- Task moves shown for an entry come from Version rows inside the session window. `frappe.db.set_value` writes no Version, so a move made that way does not show.

## Gotcha: bench console takes one line
`bench --site <site> console` reads stdin line by line, so multi-line Python breaks. Write the probe to a file and run `echo "exec(open('<file>').read())" | bench --site <site> console`.

The console is an IPython embed, so the exec'd file runs with locals separate from globals. Two traps follow:
- A flag typed before `exec` (`DELETE=1; exec(...)`) is not seen through `globals()`. Pass flags as environment variables (`echo "exec(...)" | FLAG=1 bench --site <site> console`).
- A comprehension or generator at the file's top level cannot see top-level variables (`NameError`). Put the probe's body in a `def main():` and call it.

`bench execute <method> --args '...'` reads `--args` with Python `eval`, not JSON. Write `None`, `True` and `False`. A JSON `null` raises `NameError`, and bench then quietly passes the whole string as one argument, so the call fails with "missing required positional arguments". It commits only when the call succeeds.

With piped stdin, the console exits by itself after the last line ("Do you really want to exit" needs no answer). It does not commit: a script that writes must call `frappe.db.commit()` itself, and one that raises halfway leaves the database unchanged.

## Gotcha: a block field must be added to every feed
The screens get Planned Work Blocks from five hand-written field lists: three in `api/workstation.py` (two SQL, one `get_all`), one in `api/planner.py` (the calendar) and one in `get_pending_approvals` in `api/timesheet.py`. A field missing from one of them is `undefined` on that screen only, with no error. This is how the calendar showed every logged block as awaiting approval. When a screen reads a new block field, add it to every list that feeds that screen. `check_block_reminders.mjs` guards `approval_status` and `approval_notes`.

## Gotcha: the agent's browser pane cannot reach socket.io
In the Claude desktop browser pane, `ws://ommnomi.local:9003/socket.io/` fails hundreds of times, and a `fetch` to port 9003 never leaves the page. The pane treats the second port as another origin. The server is fine: `curl -H "Origin: http://ommnomi.local:8003" "http://ommnomi.local:9003/socket.io/?EIO=4&transport=polling"` returns 200. Filter those errors out of console checks; do not debug them as an app bug.

## Gotcha: mutants must never touch the served files
`scripts/run_mutation_tests.cjs` used to rewrite real source files for a moment, the Python API files among them. `bench start` serves with the reloader, so each Python mutant restarted the web process, and pages loaded meanwhile came up as bare HTML. Mutant 1 also rebuilt the served bundle with a runtime-only Vue. The runner now copies the app to a temp directory (with `node_modules` symlinked), mutates and tests only there, and throws if a mutant names a file outside the copy. Build new mutants with `SRC(...)` or `path.resolve(omnitrackDir, ...)`, never `__dirname`. Side effect: you can keep editing `src/` while a run is going.

## Gotcha: a lazy `[\s\S]*?` in a guard runs past the code it means
`/log_work_session\([\s\S]*?notes=current_session_notes,/` passed with the call's `notes=` mutated, because the lazy match kept going into the next call (`quick_timer_punch`), which has the same line. Bound the match to the one call: `(?:(?!\n\t\t\))[\s\S])*?` stops at that call's closing paren. Every guard needs a mutant on the exact line it protects. A survivor in a file with repeated lines usually means this.

The old runs once left the web process broken, and reloading did not help. It cuts large responses off at random sizes, the stylesheet and sometimes the script, and logs `OSError: [Errno 9] Bad file descriptor` from `werkzeug/serving.py` `write` → `sendall` (Python 3.14, werkzeug threaded server). Every client sees it, not just the browser. To tell: `curl -o /dev/null -w "%{size_download}\n"` the bundle CSS ten times. Anything short of the size on disk means the process is broken, and only a full `bench start` restart fixes it. The extra 5 s on `http://ommnomi.local` URLs in curl is macOS trying mDNS for `.local` before `/etc/hosts`. It is unrelated, so use `--resolve ommnomi.local:8003:127.0.0.1` to skip it.

## Gotcha: `<component :is="'button'">` renders frappe-ui's Button
Vue resolves a string `is` through the registered components first, case-insensitively, and frappe-ui registers `Button` globally. So `<component :is="'button'">` becomes a frappe-ui Button with its padding, theme and slots, not a native button. Write the two elements out with `v-if`/`v-else`. `check_projects.mjs` guards ProjectsView.

## Gotcha: a page load must never end a running session
`restoreActiveSession` (`useWorkstationSessionSync.js`) used to evict a session that started on an earlier local day and had run 6 hours or more, and it deleted the server copy too. On 2026-10-07 an agent's verification reload at 04:29 erased the owner's session that had started at 20:39. Now a long or overnight session is restored, and the still-working dialog asks the person to keep it running or adjust its times (the session's own box, where it can be stopped or the start moved; Discard is on the session bar). `get_active_session` only reads. Only the person's choice or Stop clears the stored copy. `check_session_restore.mjs` guards this. Still check `omnitrack_active_session` read-only before reloading the owner's browser, and never start a session to test.

## Gotcha: a teleported dialog loses `event.currentTarget` across `nextTick`
`currentTarget` is only set while the event is being dispatched. A roving-focus handler that waits for `nextTick` and then reads `e.currentTarget` gets `null`. Inside a frappe-ui Dialog (teleported to `body`) there is no component root to search from either. Capture `const list = e.currentTarget.closest(...)` before the `await`.


## Gotcha: Vue drops a space at the edge of a `<template>`
In `<template v-if="x"><b>{{ who }}</b> </template>{{ what }}`, the space is a whitespace-only text node at the end of the template's children, so Vue's compiler removes it. The page then reads "Youadded a task". A space at the start of a template is dropped the same way. Write `{{ ' ' }}`. `check_doc_activity.mjs` fails on the pattern in any `.vue` file.

## Gotcha: a Work Session has no Activity of its own
A Work Session is a child row (`OmniTrack Work Session`) of its Planned Work Block. A Comment pointed at a child row is never shown in Desk, so a session's talk is its block's Activity, and the session sheet says so. The block drawer used to create a Raven channel just by being opened. Raven is now for Tasks only (`raven_bridge.get_or_create_task_channel`).

## Gotcha: a custom sheet must sit below z-60
frappe-ui's `Dialog` ignores its `zIndex` prop, the dialog overlay is z-50 and every popover wrapper is z-60 (`main.css`). A sheet with its own z-index must stay below 60, or its date and time lists open behind it. The sheets use z-45 (block, session) and z-47 (task); the work-session entry popup (`WorkSessionEntry`, scrim and panel) is z-49, above the sheets it can be opened from. Test 26 in `test_workstation_interactions.cjs` checks it.

## Gotcha: the mutation runner finds the app from `__dirname`
`scripts/run_mutation_tests.cjs` copies `path.resolve(__dirname, '..')`. A copy of the runner kept elsewhere (to run a subset) must hard-code the app path, or it copies the wrong folder. Pointing `TMPDIR` inside the app fails with "copy to a subdirectory of self". A mutator that changes nothing aborts the run.

## Work sessions are past only
A Work Session records time already worked. An entry that ends after now is refused in the entry (`useSessionEntry.js` `entryCanSave`, and the running session's Adjust box, `adjustAhead` in `SessionControlsPane.vue`), in `saveEditSession` and `stopAndLogSession`, and on the server (`timesheet._require_worked`, 5 minutes of slack). Time still ahead is logged by running a session. `check_entry_is_worked.mjs` guards all three.

Adding or editing a work session by hand is the timer's own session box: `WorkSessionEntry.vue` hosts `SessionBox mode="entry"`, so it reads as the session it becomes (Log lines, the block's tasks, Project and Activity). The running session is corrected in its own box (`liveAdjust`: Cancel, Keep running, Stop and log), and a Stop the log cannot carry is asked for in that box's Log, not a dialog. `TimesheetEntryDialog` was removed: a second form for the running session read as a work block's. Do not build one again. `check_live_adjust.mjs` guards it.

## Gotcha: clock minutes are not elapsed milliseconds
A span measured on the clock (`spanMins`, 23:00 to 04:00 = 300) must be added on the clock: `new Date(y, m-1, d, 0, toMin(from) + mins)`. Adding `mins * 60000` to midnight is an hour off on the night the clocks change. Test it by setting `process.env.TZ` (Node honours it at runtime) to a zone with a change that night, as `check_overnight_log.mjs` does.

## Gotcha: page activity must never answer a prompt
`recordUserActivity` runs on every pointerdown and keydown on the page (`useWorkstationEod`). It used to close the still-working dialog, so the click that went to "Stop at" closed the dialog first and the person's answer was lost. Activity listeners move the clock on and nothing else. The dialog also holds the moment it asked about (`idleSinceMs`), so what the person does while answering does not move "since 12:49 pm" or the suggested end. The dialog never stops the session itself: one press must not end a session that may still be running. `check_session_restore.mjs` guards all three.

## Gotcha: a component's `$el` is not something to focus
frappe-ui's Button (and any component whose root is a fragment or text) can have a `$el` that is a text node, so `this.$refs.btn.$el.focus()` throws "e.focus is not a function" inside `$nextTick` and focus falls to `<body>`. Give the target a `data-` attribute and focus what `querySelector` finds. `check_field_focus.mjs` refuses a focused `$el`.

## Gotcha: focus that falls to the dialog shell loses Escape
When a dialog swaps the focused button for another (`v-if`), focus drops to reka's DialogContent, outside our panel. An Escape there is not the panel's: `onPlannerKeydown` (document, bubble) closes the whole dialog instead of the step. Place focus by hand after the swap (`document.querySelector` in `$nextTick`; a Button ref's `$el` is not the button), and an FDialog `escBack` step calls `preventDefault` so the page handler skips it.

## Gotcha: dark mode is two switches
The app's own `dark:` classes follow Tailwind `darkMode: "class"` (`.dark` on `<html>`). frappe-ui's preset uses `darkMode: ['selector', '[data-theme="dark"]']`, and its colour tokens (ink, surface, outline) are CSS variables defined under `[data-theme=dark]`. Setting only `.dark` leaves every frappe-ui Button, Dialog close x and input on light tokens over a dark page: invisible icons, glaring fills, buttons that do not look pressable. `applyTheme` (`useWorkstationShell.js`) and the first-paint script in `www/omnitrack.html` set both. `check_contrast_tokens.cjs` guards both.

## Gotcha: a frappe-ui solid Button's text goes near-black in dark mode
In dark mode frappe-ui's solid Button flips to a light background with `text-ink-white`, which resolves to near-black (#0F0F0F). Override only the background (our `enabled:!bg-blue-700`) and the label is near-black on blue, at 3.8:1. Every `enabled:!bg-blue-700` also carries `enabled:!text-white`. `check_contrast_tokens.cjs` enforces this, and it also flags a `text-gray-500…900` with no `dark:` colour, and a dark grey in an `isDarkMode ? '…'` dark branch.

## Gotcha: a name missing from the workstation context renders nothing in production
`useWorkstationContext([...])` throws in `setup` when App.vue does not expose a name. In development that is a loud error; in the production bundle Vue swallows it and the component renders empty, with nothing in the console a person would notice. When a component asks for a new name, add it to App.vue's provide in the same change and open that component in the browser.

## Gotcha: a poll that copies the server's state over the page loses edits
The active session is kept in three places (the page, localStorage, the server) and every tab, plus the Desk page that loads the bundle, polls and pushes it. Copying whatever the server holds over the page, with no check of which copy is newer, let an older copy wipe lines written since; a session lost its log that way. Every copy carries `linesRev` (stamped on each local edit), the newer one wins on the page and on the server (`omnitrack/utils/session_lines.py`), and a page that kept the newer copy sends it back up. Any new shared state needs the same rule. Also: never clear the server copy before the save that ends it has succeeded.

## Gotcha: `npm test` reads the built bundle
`test_spa_smoke.cjs` checks `omnitrack/public/dist/omnitrack.bundle.js`, so a source change tested without `npm run build` first is tested against the old bundle. Build, then test.

## Gotcha: a misspelt prop is only a stray attribute
Vue takes a kebab binding that matches no declared prop as a fallthrough attribute: no warning in the production bundle, and the child gets its default. App.vue passed `:pending-block` to DialogCoordinator, whose prop is `pendingStartBlock`, so "When did you start?" never named its block. `check_app_bindings.cjs` compares every `:prop`, `v-model:x` and `@event` on App.vue's `<DialogCoordinator>` with the props and emits it declares. In the browser, a non-empty `instance.attrs` on a component that declares its props is the tell.

## Gotcha: a notification cannot take an answer
A desktop notification's `onclick` only brings the page forward (`window.focus()`). It used to call `confirmStillWorking`, so clicking "Are you still working?" to read it answered Keep working. A notification states what happened; any question it raises is asked by a dialog on the page, where the answers are buttons. The service worker's explicit `still_working` action button is a real answer and stays. `check_prompts.mjs` guards it.

## Gotcha: a hash-only navigate does not reload
`navigate` (or `location.href =`) to the same URL with only a `#/route` changes the hash; the page keeps running the old bundle. After `npm run build`, use `location.reload()` and check `performance.getEntriesByType('resource')` for the new bundle size before judging a fix.


## Gotcha: a dialog's refusal belongs to the dialog
A toast sits behind an open frappe-ui Dialog and is gone before anyone reads it, and the browser's `confirm()`/`alert()` freeze the page and cannot say which record. A dialog that sends something keeps an `error` string, cleared when it opens and on each try, set in the `catch` with `extractErrorMessage(e, 'Try again.')`, and shown as `<p v-if="error" role="alert">Not saved. {{ error }}</p>`. `submitReschedule` (useWorkstationFocusTasks) returns that string ('' on success) for RescheduleBlockDialog to show; it no longer emits up through the drawer. The store's `bookError` and `cancelError` do the same for Plan time and Cancel block. `check_dialog_refusals.mjs` refuses a toast in those catches and any `confirm(`/`alert(` in `src`.

## Gotcha: Cancel is never offered on a recording block
`isBlockCancellable` (App.vue) is false while the block records, so code in the cancel path that stops, discards or logs a session is dead. It was, and it wrote "Cancelled (reason)" into the person's log. Keep the cancel path to `update_work_block` only. Its reasons must match Planned Work Block's `cancel_reason` options exactly, or the server refuses them. The server holds the same rules for every caller (`planner._check_cancellable`): a reason from that list, not a past block, not one already cancelled or rescheduled, not one a session records on. The page hides Cancel in those cases; the FAC tools have no page, so the server is the guard.

## Gotcha: the FAC tools are a second set of buttons
`omnitrack/fac.py` lets an assistant (MCP via Frappe Assistant Core) do what the page does, through its own functions. Each rule the page keeps must be kept there too, or an assistant breaks it: a session is saved with `compose_wrap_note` (the Python twin of `composeWrapNote`; both read `tests/fixtures/wrap_notes.json`), on the day it started; starting over a running session is refused; a log line bumps `linesRev`; dates go through `check_timesheet_date_permission` for `frappe.session.user`; no time, length, next task or cancel reason is filled in for the person. Tool descriptions are what the assistant reads, so they state the rules and say "ask the person first" for delete, discard and cancel. When a page rule changes, change `fac.py`, its tool text and `docs/OMNITRACK_FAC_INTEGRATION.md` together. `check_fac_tools.mjs` guards them. Tool schemas are built at import with no site connected, so `CANCEL_REASONS` is read from the DocType JSON, not `frappe.get_meta`.

## Gotcha: Frappe Flow asks per tool, reads its rows, and commits after a failure
`omnitrack/flow_tools.py` puts OmniTrack into Frappe Flow, which is replacing FAC. Three things in Flow shape it:
- Flow asks the person before a tool runs only when the whole tool has `requires_confirmation`. So reads and writes are separate tools: `omnitrack_lookup` never asks and refuses writes; the three write tools always ask and refuse reads. Never put a write action on the lookup. `check_flow_tools.mjs` guards it.
- Flow builds the tool from the Flow Tool row (slug, description, `requires_confirmation`), not from the code. The sync sets those on every migrate. `FlowTool.validate` keeps `import_path` immutable, so an existing row takes `db.set_value`, as Flow's own builtins do. Leave the row's Enabled box alone; it is the admin's. Flow refuses to delete system rows through the document, so uninstall goes to the tables with `frappe.db.delete`.
- Flow catches a tool's exception, hands its text to the model, and the request commits. A refusal halfway through a write would keep its first writes, so `_run_write` wraps each write in a savepoint. `frappe.db.commit()` and a full `rollback()` end the transaction and the savepoint with it (and clear the other's callbacks), so `_run_write` watches `before_commit` and `before_rollback` and rolls back to the savepoint only when neither ran. Several OmniTrack writes commit part-way, which this cannot undo (ROADMAP).
`flow` is imported only in `flow_tools.py`, inside `try`; Flow is optional and never a required app. A new FAC action must go on exactly one Flow tool (`test_every_fac_action_is_on_exactly_one_flow_tool`). When a page rule changes, `fac.py`, both guides and the tool text change together.

## Gotcha: a poll must not restart a timer
`applyVirtualRoomPayload` runs on every poll. Clearing and setting an interval there puts its next tick off each time, so a 60 s heartbeat under a poll as frequent never fires. Keep a running one: `timer ||= setInterval(...)`. `scripts/check_huddle_countdown.mjs` checks it.

## Gotcha: MariaDB 11.6+ refuses a locking read of a row that just changed
With `innodb_snapshot_isolation` (on by default there), `for_update` on a row another request changed after this one's first read raises error 1020, a `QueryDeadlockError` and an HTTP 500. An endpoint two tabs or two people can press together carries `@retry_on_clash` (`utils/clash_retry.py`), under `@frappe.whitelist`, and must not commit. Do not put it on anything that may already have saved: the second try would save twice.

## Gotcha: joining a Meet records time only through `record_attendance`
`api/meet_attendance.py` is the one place a Meet becomes a Work Session. It holds the person's User row, reads their sessions with `for_update`, and adds only the minutes nothing else covers. While their stopwatch covers the Meet it waits, and fills in the rest after the stopwatch is saved. Never append a session to a Meet's block anywhere else.

## Gotcha: the workstation page has no `frappe.realtime`
`/omnitrack` is a www page, not Desk, so `window.frappe` is undefined there. A listener on `window.frappe.realtime` never runs and nothing complains; the smoke test stubs it, which hides that. Listen on the socket `useWorkstationEod.js` opens (`bindVirtualRoomLive(socket)` for the room).

## Gotcha: `pagehide` is also a reload
The browser sends the same event for a closed tab and a reload, and the person may have a second tab open. So a closing tab only marks the person as gone (`leave_virtual_room(tab_closed=1)`); the next heartbeat, sent as soon as a page loads, brings them back. That works for 30 seconds: opening the page later is not joining again.
