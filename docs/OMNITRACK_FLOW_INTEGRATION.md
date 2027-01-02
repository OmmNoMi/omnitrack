# OmniTrack and Frappe Flow

Frappe Flow is the agent framework inside Frappe: a chat panel in Desk that runs tools on the site as the signed-in person, and asks before it changes anything. OmniTrack adds its own tools and an agent to it, so a person can plan blocks, run and log work sessions and move tasks by talking to it.

Flow is the only way an assistant reaches OmniTrack. There is no separate assistant app to install.

## What Frappe sets up

OmniTrack lists its tools under `flow_tools` and its agent under `flow_agents` in `hooks.py`. Frappe writes them to the site after every migrate and app install, so OmniTrack has no sync code of its own.

| Flow Tool | Changes data | Asks first | What it does |
| --- | --- | --- | --- |
| `omnitrack/lookup` | No | No | Today's workspace and log rules, assigned tasks, the running session, one block, analytics, the end-of-day check |
| `omnitrack/session` | Yes | Yes | Start, stop, switch, add a note, discard, log past work, adjust, delete |
| `omnitrack/schedule` | Yes | Yes | Plan, reschedule, extend, approve, update and cancel work blocks |
| `omnitrack/tasks` | Yes | Yes | Create a task, apply a workflow action, attach tasks to a block, tick a checklist item |

The agent is `omnitrack/assistant`, with those four tools and instructions on the rules below. Any other agent can use the tools too. Frappe locks the rows: in Desk an admin can switch the agent on or off and change its model, and switch a tool off, but cannot make a write tool run without asking.

Uninstalling OmniTrack takes its rows out (`install.py`, `_remove_flow_rows`). Frappe does not do that for an app, and a tool whose code is gone breaks every agent that has it.

## Turning it on

1. In Desk, add a Flow Provider with its key and a Flow Model, and enable the model.
2. Run `bench --site <site> migrate`. An agent needs a model, so `omnitrack/assistant` is added by the first migrate after one is enabled. The tools are there without it.
3. Open the Flow panel and pick the agent.

If a tool or the agent is missing, look in the Error Log for "Flow Tool … skipped" or the agent's own entry. Frappe logs a definition it cannot write and carries on with the migrate.

## Why reads and writes are separate tools

Flow asks the person only when the whole tool is marked `requires_confirmation`. A tool that both read and wrote would either ask before every read or never ask before a write. So every read is on `lookup`, which never asks, and every write is on a tool that always asks. The lookup refuses a write, and a write tool refuses a read with "use the lookup tool".

Before a write runs, Flow shows what will happen in plain words ("Stop the running session and save it", "Delete a logged session. This cannot be undone.") and every value the agent filled in, notes in full. The person sees the exact words that will be saved in their name, and approves or denies.

## The rules hold here too

The tools are thin wrappers over the dispatchers in `omnitrack/agent_actions.py`, which call the same `omnitrack/api` functions as the page. Every rule lives there, so none is copied:

- the log window (Settings, Log Days Back) and the payroll lock, for the signed-in person;
- a plan is for time still to come: not an earlier day, not a day on or before Payroll Closed Through, not a slot today that has already ended;
- nothing assumed: no start time, length, next task or cancel reason is filled in;
- notes are the person's own words, at least 15 words per session and 10 characters per log line unless Settings say otherwise;
- a session is saved as the page saves it, on the day it started; a refused stop or switch leaves it running;
- a session starts, or switches, only onto the person's own open block, on the day it is planned for;
- extend moves the block it is given, or the block being timed, and says so when there is neither;
- a block is cancelled only for one of its reasons, never in the past, never while a session records on it;
- a person sees and changes only their own work unless they are an OmniTrack manager.

When a tool refuses, Flow rolls the call back and gives the agent the reason, which it tells the person. One limit: some OmniTrack writes commit part-way through (stopwatch, planner, timesheet and task functions), and what was committed before a later refusal stays. The page has the same limit. It is tracked in ROADMAP.md.

## When a rule changes

Change the function in `omnitrack/api` or `agent_actions.py`, then the tool text in `flow_tools.py`, and this page. A new action goes on exactly one tool: a read in `LOOKUP_ACTIONS`, a write in one of the `*_WRITES` lists with its words in `_what`. `test_every_action_is_on_exactly_one_tool` fails until it is.

- `omnitrack/tests/test_flow_tools.py` (in `npm run test:fixtures`): the tools as Frappe's own objects, the read/write split, routing, the Approve text, the agent and the uninstall. No site needed.
- `scripts/check_flow_tools.mjs` (in `npm run test:static`): the hooks, Flow imported in one place, only the lookup runs without asking.
- `scripts/check_agent_actions.mjs` (in `npm run test:static`): the actions keep the page's rules and the texts tell them.

## Desktop apps and code editors

Claude Desktop, Cursor, Antigravity and similar apps connect to Frappe's own MCP server, not to Flow: `https://<site>/api/v2/mcp`, switched on by System Settings > Enable MCP, signed in as a person with the Desk User role. That server offers Frappe's general tools (documents, and calling a whitelisted method), and does not list the four OmniTrack tools. Its `call_method` can call the functions in `omnitrack/agent_actions.py`, for example `omnitrack.agent_actions.get_my_workspace`, and the rules above still hold because they are checked there.

Two differences from Flow: the Approve card is Flow's, so on this route asking first is up to the connected app; and the general document tools follow the person's Frappe permissions, not OmniTrack's action rules. This comes from reading Frappe's code and has not been tried with a connected app yet.
