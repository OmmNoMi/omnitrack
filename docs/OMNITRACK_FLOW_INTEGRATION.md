# OmniTrack and Frappe Flow

Frappe Flow is the agent Frappe ships for Desk: a chat panel that runs tools on the site, as the signed-in person, and asks before it changes anything. OmniTrack adds its own tools and an "OmniTrack" agent to it, so a person can plan blocks, run and log work sessions and move tasks by talking to it.

Flow is replacing Frappe Assistant Core (FAC) as the way an assistant reaches OmniTrack. Both work today and both run the same functions. FAC will be removed once Flow has been in use for a while (see "Retiring FAC" below).

## What gets set up

Nothing to configure. When Flow and OmniTrack are on the same site, OmniTrack adds:

| Flow Tool | Changes data | Asks first | What it does |
| --- | --- | --- | --- |
| `omnitrack_lookup` | No | No | Today's workspace and log rules, assigned tasks, the running session, one block, analytics, the end-of-day check |
| `omnitrack_session` | Yes | Yes | Start, stop, switch, add a note, discard, log past work, adjust, delete |
| `omnitrack_schedule` | Yes | Yes | Plan, reschedule, extend, approve, update and cancel work blocks |
| `omnitrack_tasks` | Yes | Yes | Create a task, apply a workflow action, attach tasks to a block, tick a checklist item |

and a Flow Agent called **OmniTrack** with those four tools and instructions on the rules below. The agent needs a model, so it is made once an enabled Flow Model exists. If Flow has no model yet, enabling the first one creates the agent.

This happens:
- on `bench migrate` and on install, when Flow is already there;
- when Flow is installed after OmniTrack (`after_app_install`);
- when the first Flow Model is enabled (the `Flow Model` `on_update` hook).

Uninstalling OmniTrack takes out its four tools, and the OmniTrack agent if OmniTrack made it. An agent someone else made with the same name is left alone, and so is Flow's own agent.

## Why reads and writes are separate tools

Flow asks the person before a tool runs only when the whole tool is marked "requires confirmation". A tool that both read and wrote would either ask before every read or never ask before a write. So every read is on `omnitrack_lookup`, which never asks, and every write is on a tool that always asks. The lookup refuses a write action, and a write tool refuses a read with "use omnitrack_lookup".

Before a write runs, Flow shows the person what will happen in plain words ("Stop the running session and save it", "Delete a logged session. This cannot be undone.") and every value the agent filled in, notes in full. The person sees the exact words that will be saved in their name, and approves or denies.

Flow reads "requires confirmation" from the Flow Tool row, not from the code. Each migrate sets it back on the three write tools, so a write tool cannot be switched to run without asking. An admin can still disable a tool; migrate leaves the Enabled box alone.

## The rules hold here too

The Flow tools are thin wrappers over the same functions the FAC tools and the page use (`omnitrack/fac.py`, then the `omnitrack/api` modules). Every rule lives in those functions, so none of it is copied:

- the log window (Settings, Log Days Back) and the payroll lock, for the signed-in person;
- nothing assumed: no start time, length, next task or cancel reason is filled in;
- a session is saved as the page saves it, on the day it started;
- a block is cancelled only for one of its reasons, never in the past, never while a session records on it;
- a person sees and changes only their own work unless they are an OmniTrack manager.

Schemas and tool descriptions come from the FAC tool classes for the same reason, so a change to a rule in `fac.py` reaches both.

## A refusal saves nothing

Flow catches a tool's error and gives its text to the model, and the request then goes on and commits. Without care, a write refused halfway through would keep whatever it had written before the refusal. Each write therefore runs inside a savepoint and is rolled back to it when it fails. The refusal's text goes to the agent, which tells the person; it is not also shown as an error box on the page.

Known limit: some OmniTrack writes commit part-way through (stopwatch, planner, timesheet and task functions). Once one of those has committed, the savepoint is gone and earlier writes in the same call cannot be undone. This is the same as on the page and through FAC today, and is tracked in ROADMAP.md.

## Turning it on

1. Install Flow on the site and add a Flow Model (provider, model and API key) in Flow's settings.
2. Run `bench --site <site> migrate`, or just enable the model: the OmniTrack agent appears.
3. In Desk, open the Flow panel and pick the OmniTrack agent.

If the tools or agent do not appear, check the Error Log for "OmniTrack: Frappe Flow sync failed". A failed sync is logged and never stops a migrate.

## When a rule changes

Change the function in `omnitrack/api` (or `fac.py`), the FAC tool text, and if the change adds or renames an action, the action lists at the top of `omnitrack/flow_tools.py`. The test `test_every_fac_action_is_on_exactly_one_flow_tool` fails until every FAC action is on exactly one Flow tool.

Tests and guards:
- `omnitrack/tests/test_flow_tools.py` (in `npm run test:fixtures`): routing, the read/write split, rollback, the Approve text, the Flow rows and the agent. It runs without Flow installed.
- `scripts/check_flow_tools.mjs` (in `npm run test:static`): Flow stays optional, the hooks are wired, only the lookup runs without asking, a refusal is rolled back.
- `scripts/run_mutation_tests.cjs`: 13 mutants for the above.

## Retiring FAC

1. Ship Flow support (this) and use it side by side with FAC.
2. Once people have moved, drop the `assistant_tools` and `fac_tools` hooks and the FAC tool classes. Keep the three dispatchers (`omnitrack_session`, `omnitrack_schedule`, `omnitrack_workspace`) and the helpers they call, since the Flow tools run them. Move them out of `fac.py` into a module with a neutral name.
3. Move the schemas and descriptions from the FAC classes into `flow_tools.py`, and retire `check_fac_tools.mjs` into `check_flow_tools.mjs`.
4. Remove `docs/OMNITRACK_FAC_INTEGRATION.md`.

## Not yet checked against a live Flow

This was built from Flow's source, with its `Tool` type stood in by the tests. It has not been run on a site with Flow installed. Before release: install Flow on a throwaway site, migrate, and check that the agent appears, a lookup runs without asking, a stop shows the Approve text and saves, and a refused log (outside the window) saves nothing.
