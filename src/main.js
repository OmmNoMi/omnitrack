import * as Vue from "vue";
import { createApp, reactive, h } from "vue";
import { FrappeUI } from "frappe-ui";
import { registerFrappeUIComponents, FRAPPE_UI_OPTIONS } from "./frappeUiComponents.js";
import { io } from "socket.io-client";
import "frappe-ui/style.css";
import "./styles/main.css";
import App from "./App.vue";
import SessionBox from "./session/SessionBox.vue";
import FDialog from "./components/common/FDialog.vue";
import { quietReopenOnEscape } from "./utils/popover.js";
import PlanWorkBlockDialog from "./components/dialogs/PlanWorkBlockDialog.vue";
import InactivityGovernorModal from "./components/dialogs/InactivityGovernorModal.vue";
import SessionEndedModal from "./components/dialogs/SessionEndedModal.vue";
import StartTimeChoiceModal from "./components/dialogs/StartTimeChoiceModal.vue";
import EODWrapUpModal from "./components/dialogs/EODWrapUpModal.vue";
import WrapAndStartNextModal from "./components/dialogs/WrapAndStartNextModal.vue";
import CancelWorkBlockModal from "./components/dialogs/CancelWorkBlockModal.vue";
import WorkSessionEntry from "./components/dialogs/WorkSessionEntry.vue";
import TaskFormDialog from "./components/dialogs/TaskFormDialog.vue";
import DeleteEntryDialog from "./components/dialogs/DeleteEntryDialog.vue";
import TaskDetailDrawer from "./drawers/TaskDetailDrawer.vue";
import BlockDetailDrawer from "./drawers/BlockDetailDrawer.vue";
import SessionDetailDrawer from "./drawers/SessionDetailDrawer.vue";
import RavenCollaborationDrawer from "./drawers/RavenCollaborationDrawer.vue";
import DashboardView from "./views/DashboardView.vue";
import CalendarView from "./views/CalendarView.vue";
import ProjectsView from "./views/ProjectsView.vue";
import TasksView from "./views/TasksView.vue";
import TimesheetsView from "./views/TimesheetsView.vue";

import WorkstationHeader from "./components/layout/WorkstationHeader.vue";
import WorkstationBottomNav from "./components/layout/WorkstationBottomNav.vue";
import BlockHoverCard from "./components/common/BlockHoverCard.vue";
import SessionOverlay from "./components/layout/SessionOverlay.vue";
import CheckInCard from "./components/layout/CheckInCard.vue";
import DialogCoordinator from "./components/dialogs/DialogCoordinator.vue";
import DrawerCoordinator from "./drawers/DrawerCoordinator.vue";
import router from "./router/index.js";

// Escape closes a day calendar for good: its field does not open it again as focus comes back
quietReopenOnEscape();

// Expose Vue, Frappe UI, and Socket.io globally for zero-CDN workstation operation
if (typeof window !== "undefined") {
	window.Vue = Vue;
	window.FrappeUI = FrappeUI;
	window.io = io;
	window.OmniTrackComponents = {
		App,
		WorkstationHeader,
		WorkstationBottomNav,
		BlockHoverCard,
		SessionOverlay,
		CheckInCard,
		DialogCoordinator,
		DrawerCoordinator,
		SessionBox,
		FDialog,
		PlanWorkBlockDialog,
		InactivityGovernorModal,
		SessionEndedModal,
		StartTimeChoiceModal,
		EODWrapUpModal,
		WrapAndStartNextModal,
		CancelWorkBlockModal,
		WorkSessionEntry,
		BlockDetailDrawer,
		SessionDetailDrawer,
		RavenCollaborationDrawer,
		DashboardView,
		CalendarView,
		ProjectsView,
		TasksView,
		TimesheetsView
	};
}

let sessionBoxInstance = null;
let currentProps = null;
let spaAppInstance = null;

function mountApp(target = "#app") {
	const container = typeof target === "string" ? document.querySelector(target) : target;
	if (!container) {
		console.warn("[OmniTrack] App container not found:", target);
		return null;
	}

	if (spaAppInstance) {
		spaAppInstance.unmount();
	}

	container.innerHTML = "";
	const app = createApp(App);
	app.use(FrappeUI, FRAPPE_UI_OPTIONS);
	registerFrappeUIComponents(app);
	app.use(router);
	app.component("FDialog", FDialog);
	app.component("f-dialog", FDialog);
	app.component("SessionBox", SessionBox);
	app.component("PlanWorkBlockDialog", PlanWorkBlockDialog);
	app.component("InactivityGovernorModal", InactivityGovernorModal);
	app.component("SessionEndedModal", SessionEndedModal);
	app.component("StartTimeChoiceModal", StartTimeChoiceModal);
	app.component("EODWrapUpModal", EODWrapUpModal);
	app.component("WrapAndStartNextModal", WrapAndStartNextModal);
	app.component("CancelWorkBlockModal", CancelWorkBlockModal);
	app.component("WorkSessionEntry", WorkSessionEntry);
	app.component("TaskFormDialog", TaskFormDialog);
	app.component("DeleteEntryDialog", DeleteEntryDialog);
	app.component("TaskDetailDrawer", TaskDetailDrawer);
	app.component("BlockDetailDrawer", BlockDetailDrawer);
	app.component("SessionDetailDrawer", SessionDetailDrawer);
	app.component("RavenCollaborationDrawer", RavenCollaborationDrawer);
	app.component("WorkstationHeader", WorkstationHeader);
	app.component("WorkstationBottomNav", WorkstationBottomNav);
	app.component("BlockHoverCard", BlockHoverCard);
	app.component("SessionOverlay", SessionOverlay);
	app.component("CheckInCard", CheckInCard);
	app.component("DialogCoordinator", DialogCoordinator);
	app.component("DrawerCoordinator", DrawerCoordinator);
	app.component("DashboardView", DashboardView);
	app.component("CalendarView", CalendarView);
	app.component("ProjectsView", ProjectsView);
	app.component("TasksView", TasksView);
	app.component("TimesheetsView", TimesheetsView);

	// The root proxy is exposed so the smoke test can drive tabs and dialogs.
	app.rootProxy = app.mount(container);
	spaAppInstance = app;
	return app;
}

function mountSessionBox(target, props = {}) {
	const container = typeof target === "string" ? document.querySelector(target) : target;
	if (!container) {
		console.error("[OmniTrackSessionBox] Container not found:", target);
		return null;
	}

	if (sessionBoxInstance) {
		unmountSessionBox();
	}

	container.innerHTML = "";
	const root = document.createElement("div");
	root.id = "omnitrack-session-box-root";
	container.appendChild(root);

	currentProps = reactive({ ...props });

	const app = createApp({
		render() {
			return h(SessionBox, {
				...currentProps,
				onStop: (payload) => props.onStop && props.onStop(payload),
				onAdjust: (payload) => props.onAdjust && props.onAdjust(payload),
				onDiscard: () => props.onDiscard && props.onDiscard(),
				onAddLine: (text) => props.onAddLine && props.onAddLine(text),
				onRemoveLine: (idx) => props.onRemoveLine && props.onRemoveLine(idx),
				"onUpdate:notes": (val) => props["onUpdate:notes"] && props["onUpdate:notes"](val),
				"onUpdate:project": (val) => props["onUpdate:project"] && props["onUpdate:project"](val),
				"onUpdate:nature": (val) => props["onUpdate:nature"] && props["onUpdate:nature"](val),
				onBindBlock: (b) => props.onBindBlock && props.onBindBlock(b),
				onUnbindBlock: () => props.onUnbindBlock && props.onUnbindBlock(),
				onToggleElevate: () => props.onToggleElevate && props.onToggleElevate(),
			});
		},
	});

	app.use(FrappeUI, FRAPPE_UI_OPTIONS);
	registerFrappeUIComponents(app);
	app.mount(root);
	sessionBoxInstance = app;

	return {
		app,
		update: updateSessionBox,
	};
}

function updateSessionBox(newProps) {
	if (currentProps) {
		Object.assign(currentProps, newProps);
	}
}

function unmountSessionBox() {
	if (sessionBoxInstance) {
		sessionBoxInstance.unmount();
	}
	sessionBoxInstance = null;
	currentProps = null;
}

const OmniTrackSessionBox = {
	mount: mountSessionBox,
	update: updateSessionBox,
	unmount: unmountSessionBox,
};

if (typeof window !== "undefined") {
	window.OmniTrackSessionBox = OmniTrackSessionBox;
	window.OmniTrack = {
		mountApp,
		App,
		SessionBox
	};

	// Auto-mount SPA if empty shell container #app is detected
	if (typeof document !== "undefined") {
		const autoInit = () => {
			const el = document.getElementById("app");
			if (el && el.children.length === 0 && window.omnitrack_boot && !window.__omnitrack_spa_mounted__) {
				window.__omnitrack_spa_mounted__ = true;
				mountApp(el);
			}
		};
		if (document.readyState === "loading") {
			document.addEventListener("DOMContentLoaded", autoInit);
		} else {
			autoInit();
		}
	}
}

export { Vue, FrappeUI, io, OmniTrackSessionBox, SessionBox, App, mountApp };
export default OmniTrackSessionBox;
