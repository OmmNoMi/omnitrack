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
# Frappe Flow installed after OmniTrack: add OmniTrack's tools to it straight away
after_app_install = "omnitrack.flow_tools.after_app_install"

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
	},
	"Planned Work Block": {
		"after_insert": "omnitrack.api.streak.clear_nomi_streak_cache",
		"on_update": "omnitrack.api.streak.clear_nomi_streak_cache",
		"on_trash": "omnitrack.api.streak.clear_nomi_streak_cache"
	},
	"Leave Application": {
		"on_submit": "omnitrack.api.streak.clear_streak_cache_for_leave",
		"on_cancel": "omnitrack.api.streak.clear_streak_cache_for_leave",
		"on_update_after_submit": "omnitrack.api.streak.clear_streak_cache_for_leave"
	},
	"Holiday List": {
		"on_update": "omnitrack.api.streak.clear_all_streak_caches",
		"on_trash": "omnitrack.api.streak.clear_all_streak_caches"
	},
	# Frappe Flow (optional): the first enabled model is when the OmniTrack agent can exist
	"Flow Model": {
		"on_update": "omnitrack.flow_tools.on_flow_model_update"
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
			"omnitrack.notifications.check_upcoming_planned_block_reminders"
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

# Frappe Assistant Core (FAC) MCP Tools Integration
# -------------------------------------------------
# Being replaced by Frappe Flow (omnitrack/flow_tools.py); kept until FAC is removed.
# A change to a tool goes into both. See docs/OMNITRACK_FLOW_INTEGRATION.md.
assistant_tools = [
	"omnitrack.fac.OmniTrackGetMyWorkspaceTool",
	"omnitrack.fac.OmniTrackPlanWorkBlocksTool",
	"omnitrack.fac.OmniTrackLogWorkSessionTool",
	"omnitrack.fac.OmniTrackQuickCreateTaskTool",
	"omnitrack.fac.OmniTrackQuickTimerActionTool",
	"omnitrack.fac.OmniTrackStartTimerTool",
	"omnitrack.fac.OmniTrackStopTimerTool",
	"omnitrack.fac.OmniTrackDiscardTimerTool",
	"omnitrack.fac.OmniTrackGetTimerStatusTool",
	"omnitrack.fac.OmniTrackGetEODReconciliationTool",
	"omnitrack.fac.OmniTrackSwitchTimerTool",
	"omnitrack.fac.OmniTrackRescheduleBlockTool",
	"omnitrack.fac.OmniTrackExtendActiveBlockTool",
	"omnitrack.fac.OmniTrackAdjustWorkSessionTool",
	"omnitrack.fac.OmniTrackDeleteWorkSessionTool",
	"omnitrack.fac.OmniTrackGetAssignedTasksTool",
	"omnitrack.fac.OmniTrackExecuteTaskWorkflowTool",
	"omnitrack.fac.OmniTrackAttachTasksToBlockTool",
	"omnitrack.fac.OmniTrackCompleteBlockTaskTool",
	"omnitrack.fac.OmniTrackGetPlanVsActualTool",
	"omnitrack.fac.OmniTrackApproveWorkBlocksTool",
	"omnitrack.fac.OmniTrackCancelWorkBlockTool",
]
fac_tools = "omnitrack.fac.get_fac_tools"
