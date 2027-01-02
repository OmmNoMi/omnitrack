app_logo_url = "/assets/omnitrack/icons/desktop_icons/solid/omnitrack.svg?v=shiva_eye_v1"
app_name = "omnitrack"
app_title = "OmniTrack"
app_publisher = "OmmNoMi Automation LLP"
app_description = "Universal Workforce, Task Sync & Split-Shift Engine"
app_email = "omnitrack@ommnomi.com"
app_license = "GNU General Public License v3.0"
app_home = "/desk/omnitrack"

add_to_apps_screen = [
	{
		"name": "omnitrack",
		"logo": "/assets/omnitrack/icons/desktop_icons/solid/omnitrack.svg",
		"title": "OmniTrack",
		"route": "/desk/omnitrack",
	}
]

# Includes in <head>
# ------------------
app_include_js = "omnitrack.bundle.js"
app_include_css = "omnitrack.bundle.css"

# Installation Hooks
# ------------------
after_install = "omnitrack.install.after_install"
after_migrate = "omnitrack.install.after_migrate"
before_uninstall = "omnitrack.install.before_uninstall"

# Document Events
# ---------------
doc_events = {
	"Task": {
		"validate": "omnitrack.api.validate_task_variance",
		"on_update": "omnitrack.notifications.on_task_update",
		"on_trash": "omnitrack.sync.on_task_trash"
	},
	"ToDo": {
		"validate": "omnitrack.api.validate_task_variance",
		"on_update": "omnitrack.notifications.on_task_update",
		"on_trash": "omnitrack.sync.on_task_trash"
	},
	"Employee Checkin": {
		"after_insert": "omnitrack.synthesizer.on_checkin_event",
		"on_update": "omnitrack.synthesizer.on_checkin_event"
	},
	"Timesheet": {
		"validate": "omnitrack.permissions.validate_timesheet_permission",
		"on_trash": "omnitrack.permissions.validate_timesheet_trash_event"
	}
}

# Permission Query Conditions
# ---------------------------
permission_query_conditions = {
	"Task": "omnitrack.permissions.get_task_permission_query_conditions",
	"ToDo": "omnitrack.permissions.get_todo_permission_query_conditions",
	"Planned Work Block": "omnitrack.permissions.get_work_block_permission_query_conditions"
}

has_permission = {
	"Planned Work Block": "omnitrack.permissions.has_work_block_permission"
}

# Document Timeline Hooks (Zero-Write Raven Live Stream)
# ------------------------------------------------------
additional_timeline_content = {
	# Raven is for Projects and their Tasks; a work block's talk is its own Frappe comments
	"Task": ["omnitrack.raven_bridge.get_task_raven_timeline_content"],
}

# Scheduled Tasks
# ---------------
scheduler_events = {
	"cron": {
		"* * * * *": [
			"omnitrack.notifications.check_active_timesheet_reminders",
			"omnitrack.notifications.check_upcoming_planned_block_reminders",
			"omnitrack.notifications.check_start_cues"
		]
	},
	"daily": [
		"omnitrack.synthesizer.synthesize_all_active_employees",
		"omnitrack.api.process_scheduled_timesheet_sync",
		"omnitrack.api.mark_past_unworked_blocks_missed"
	],
	"hourly": [
		"omnitrack.sync.process_queued_sync_events"
	]
}

commands = ["omnitrack.commands.commands"]

# Frappe Flow
# -----------
# Frappe writes these to the site after every migrate and app install: the tools for any agent to
# attach, and OmniTrack's own agent. See docs/OMNITRACK_FLOW_INTEGRATION.md.
flow_tools = [
	"omnitrack.flow_tools.lookup",
	"omnitrack.flow_tools.session",
	"omnitrack.flow_tools.schedule",
	"omnitrack.flow_tools.tasks",
]
flow_agents = ["omnitrack.flow_tools.agents"]
