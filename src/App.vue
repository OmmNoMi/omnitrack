<template>
<div id="app" v-cloak class="min-h-screen flex flex-col flex-1 transition-colors duration-200" :class="[isDarkMode ? 'dark bg-[#121212] text-gray-100' : 'bg-[#F8F9FA] text-gray-900', activeTab === 'planner' ? 'lg:h-screen lg:max-h-screen lg:overflow-hidden' : '']">

  <!-- ========================================== -->
  <!-- FLOATING TOAST NOTIFICATION               -->
  <!-- ========================================== -->
  <transition enter-active-class="transform ease-out duration-200 transition" enter-from-class="translate-y-2 opacity-0 sm:translate-y-0 sm:translate-x-2" enter-to-class="translate-y-0 opacity-100 sm:translate-x-0" leave-active-class="transition ease-in duration-150" leave-from-class="opacity-100" leave-to-class="opacity-0">
    <div v-if="toast.show" role="status" aria-live="polite" class="fixed top-4 right-4 left-4 sm:left-auto z-[70] flex items-center gap-3 pl-4 pr-1.5 py-1.5 min-h-12 rounded-xl shadow-lg border text-sm sm:max-w-sm bg-white border-gray-200 text-gray-900 dark:bg-[#1E1F22] dark:border-gray-700 dark:text-gray-100" @mouseenter="holdToast" @mouseleave="releaseToast" @focusin="holdToast" @focusout="releaseToast">
      <FeatherIcon
        :name="toast.type === 'success' ? 'check-circle' : (toast.type === 'danger' ? 'alert-triangle' : (toast.type === 'warning' ? 'alert-circle' : 'info'))"
        class="w-5 h-5 shrink-0"
        :class="toast.type === 'success' ? 'text-green-700 dark:text-green-400' : (toast.type === 'danger' ? 'text-red-700 dark:text-red-400' : (toast.type === 'warning' ? 'text-orange-700 dark:text-orange-400' : 'text-blue-700 dark:text-blue-400'))"
        aria-hidden="true"
      />
      <span class="flex-1 py-1.5">{{ toast.message }}</span>
      <Button v-if="toast.action" variant="ghost" class="!text-blue-700 dark:!text-blue-300 font-medium" :label="toast.action.label" @click="runToastAction">{{ toast.action.label }}</Button>
      <Button variant="ghost" icon="x" label="Dismiss" @click="toast.show = false" />
    </div>
  </transition>

  <!-- ========================================== -->
  <!-- 1. TOP APP BAR                             -->
  <!-- ========================================== -->
  <WorkstationHeader
    :is-dark-mode="isDarkMode"
    :is-client="isClient"
    :is-tracking="isTracking"
    :is-session-elevated="isSessionElevated"
    :formatted-time="formattedTime"
    :notification-permission="notificationPermission"
    :header-menu-items="headerMenuItems"
    :virtual-room-count="virtualRoom.participants.length"
    :virtual-room-in-room="virtualRoom.is_in_room"
    :virtual-room-name="virtualRoom.room_name"
    :active-huddle-countdown="virtualRoom.active_huddle ? formatCountdown(huddleRemainingSeconds) : ''"
    :has-projects="hasProjects"
    @go-dashboard="activeTab = 'dashboard'"
    @navigate="activeTab = $event"
    @toggle-focus="toggleSessionFocus"
    @open-raven="openRavenApp"
    @enable-notifications="enableNotificationsUserGesture"
    @open-virtual-room="showVirtualRoomModal = true"
  />

  <!-- ========================================== -->
  <!-- 4. MAIN WORKSPACE CONTAINER                -->
  <!-- ========================================== -->
  <main 
    class="flex-1 max-w-7xl w-full mx-auto px-3 pt-3 pb-32 sm:px-6 sm:pt-6 sm:pb-44 space-y-4 sm:space-y-6 transition-all" 
    :class="[
      isDarkMode ? 'bg-[#121212]' : 'bg-[#F8F9FA]',
      activeTab === 'planner' ? 'lg:flex lg:flex-col lg:min-h-0 lg:max-h-full lg:overflow-hidden lg:pt-3.5 lg:pb-[72px] lg:space-y-0 xl:max-w-[1440px] 2xl:max-w-[1680px]' : ''
    ]"
  >

    <!-- Notification Permission Banner (Mobile & Desktop) -->
    <div
      v-if="showNotificationBanner && notificationPermission === 'default'"
      class="flex items-center justify-between gap-3 p-3.5 rounded-2xl bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900/60 shadow-xs shrink-0 lg:mb-3"
    >
      <div class="flex items-center gap-2.5 min-w-0">
        <FeatherIcon name="bell" class="w-4 h-4 shrink-0 text-blue-700 dark:text-blue-300" aria-hidden="true" />
        <div class="text-sm text-blue-900 dark:text-blue-100 truncate" title="Get an alert when a running session goes idle or a planned block ends">
          Turn on notifications to hear about idle sessions and blocks that end.
        </div>
      </div>
      <div class="flex items-center gap-1 shrink-0">
        <Button variant="solid" label="Turn on" @click="enableNotificationsUserGesture" />
        <Button variant="ghost" icon="x" label="Dismiss" @click="showNotificationBanner = false" />
      </div>
    </div>

    <!-- 1. Active Timesheet Card ("Desk Remote HUD") — Elevated Focus Popup or Inline -->
    <SessionOverlay
      :is-tracking="isTracking"
      :active-tab="activeTab"
      v-model:is-session-elevated="isSessionElevated"
      :tracker-seconds="trackerSeconds"
      :tracker-notes="trackerNotes"
      :tracker-project="trackerProject"
      :tracker-nature="trackerNature"
      :tracker-bound-block="trackerBoundBlock"
      :session-notes-list="sessionNotesList"
      :min-line-chars="minLogLineChars"
      :projects="projects"
      :nature-options="natureOptions"
      :assigned-tasks="assignedTasks"
      :work-blocks="workBlocks"
      :mod-key="modKey"
      :is-dark-mode="isDarkMode"
      :discard-confirm="discardConfirm"
      @trap-tab="trapSessionPopupTab"
      @stop="toggleTrack"
      @adjust="openAdjustModal({ inPlace: true })"
      @discard="discardSession"
      @add-line="appendSessionLine($event)"
      @remove-line="removeSessionPoint($event)"
      @bind-block="bindSessionToBlock($event)"
      @unbind-block="bindSessionToBlock(null)"
      @toggle-elevate="isSessionElevated = !isSessionElevated"
      @update:notes="trackerNotes = $event; syncActiveSession();"
      @update:project="trackerProject = $event; syncActiveSession();"
      @update:nature="trackerNature = $event; syncActiveSession();"
    />

    <!-- Views take everything from the workstation via useWorkstationContext. -->
    <div class="omnitrack-view-coordinator flex-1 flex flex-col min-h-0">
      <DashboardView v-if="activeTab === 'dashboard'" />
      <ProjectsView v-else-if="activeTab === 'projects'" />
      <TasksView v-else-if="activeTab === 'tasks'" />
      <TimesheetsView v-else-if="activeTab === 'timesheets'" />
      <CalendarView v-else-if="activeTab === 'planner'" />
    </div>
  </main>

  <!-- hover card: short, simple, informative preview with view details link -->
  <BlockHoverCard
    :hover-card="hoverCard"
    :is-dark-mode="isDarkMode"
    :seg-time-title="segTimeTitle"
    :is-block-locked="isBlockLocked"
    @cancel-hide="cancelHideHover"
    @hide="hideBlockHover"
  />

  <!-- ========================================== -->
  <!-- MODULAR DRAWERS COORDINATOR                -->
  <!-- ========================================== -->
  <DrawerCoordinator
    :show-block-drawer="showBlockDrawer"
    :active-block="activeBlock"
    :is-dark-mode="isDarkMode"
    :is-tracking="isTracking"
    :tracker-block-name="trackerBlockName"
    :planner-busy="plannerBusy"
    :is-block-completed="isBlockCompleted"
    :is-block-reschedulable="isBlockReschedulable"
    :is-block-cancellable="isBlockCancellable"
    :can-log-timesheet="canLogTimesheet"
    :can-review="canReviewTime"
    :show-session-drawer="showSessionDrawer"
    :session-entry="sessionEntry"
    :show-task-raven-drawer="showTaskRavenDrawer"
    :raven-task="ravenTask"
    :raven-messages="ravenMessages"
    :task-connected-blocks="taskConnectedBlocks"
    :raven-sprint-recaps="ravenSprintRecaps"
    :raven-loading="ravenLoading"
    @close-block-drawer="showBlockDrawer = false"
    @close-session-drawer="showSessionDrawer = false"
    @open-session-block="openSessionBlock"
    @open-block-session="openBlockSession"
    @start-session="startFocusBlock"
    @stop-session="toggleTrack"
    @open-cancel-modal="openCancelModal"
    @log-session="logSessionFor"
    @edit-session="editSessionRow"
    @delete-session="deleteSessionRow"
    @approve-block="quickApproveBlock"
    @flag-block="quickFlagBlock"
    @close-raven-drawer="closeTaskRavenDrawer"
    @start-task-immediately="startTaskImmediately"
    @plan-attention-task="planAttentionTask"
    @open-block-drawer="openBlockDrawer"
    @send-raven-message="sendRavenMessage"
  />
  <!-- ========================================== -->
  <!-- 5. WORKSPACE BOTTOM NAVIGATION DOCK        -->
  <!-- ========================================== -->
  <WorkstationBottomNav
    :is-dark-mode="isDarkMode"
    v-model:active-tab="activeTab"
    :is-tracking="isTracking"
    :bottom-bar-timer="bottomBarTimer"
    :formatted-time="formattedTime"
    @open-session="openSessionCard"
  />

  <!-- ========================================== -->
  <!-- MODULAR DIALOG COORDINATOR (All 12 Modals) -->
  <!-- ========================================== -->
  <DialogCoordinator
    :is-dark-mode="isDarkMode"
    :is-manager="isManager"
    :formatted-time="formattedTime"
    :planner-busy="plannerBusy"

    v-model:show-book-modal="showBookModal"
    :book-form="bookForm"
    :book-error="bookError"
    :payroll-closed-through="payrollClosedThrough"
    :combobox-assignee-options="comboboxAssigneeOptions"
    :combobox-book-task-options="comboboxBookTaskOptions"
    :combobox-project-options="comboboxProjectOptions"
    :combobox-pairing-partner-options="comboboxPairingPartnerOptions"
    @submit-booking="submitBooking"

    v-model:show-start-time-choice-modal="showStartTimeChoiceModal"
    :pending-start-block="pendingStartBlock"
    :pending-start-ms="pendingStartMs"
    @select-start-time-choice="selectStartTimeChoice"
    @cancel-start-time-choice="showStartTimeChoiceModal = false; pendingStartBlock = null"

    v-model:show-inactivity-modal="showInactivityModal"
    :inactivity-minutes="inactivityMinutes"
    :active-task-label="(trackerBoundBlock && blockTitle(trackerBoundBlock, '')) || trackerNotes || (sessionNotesList && sessionNotesList[0]) || ''"
    :idle-since-ms="inactivityIdleSince"
    @confirm-still-working="confirmStillWorking"
    @adjust-inactivity="adjustInactivitySession"

    v-model:show-e-o-d-modal="showEODModal"
    :eod-summary="eodSummary"
    :eod-pending-blocks="eodPendingBlocks"
    @log-pending-block="logPendingBlock"

    v-model:show-switch-confirm-modal="showSwitchConfirmModal"
    v-model:switch-wrap-up-note="switchWrapUpNote"
    v-model:switch-target-item="switchTargetItem"
    :switch-pick="switchPick"
    :switch-candidates="switchCandidates"
    :switch-log-words="switchLogWords"
    :switch-min-words="sessionMinWords"
    :switch-error="switchError"
    :current-session-label="(trackerBoundBlock && blockTitle(trackerBoundBlock, '')) || trackerNotes || 'Current session'"
    :current-log-count="(sessionNotesList || []).filter((n) => String(n).trim()).length"
    :selected-project="selectedProject"
    :is-switching-session="isSwitchingSession"
    @confirm-switch-and-start="confirmSwitchAndStart"

    v-model:show-cancel-modal="showCancelModal"
    :cancel-target-block="cancelTargetBlock"
    :cancel-form="cancelForm"
    :cancel-reasons="cancelReasons"
    :cancel-error="cancelError"
    @submit-cancel-block="submitCancelBlock"

    v-model:show-edit-session-modal="showEditSessionModal"
    :edit-session-form="editSessionForm"
    :entry-day-offsets="entryDayOffsets"
    :is-saving-edit-session="isSavingEditSession"
    @save-edit-session="saveEditSession"
  />

  <!-- A task's details, opened by clicking it anywhere; its Edit opens the one task form -->
  <TaskDetailDrawer />

  <!-- The one task form: block task rows, assigned work and the dashboard all open it -->
  <TaskFormDialog />

  <!-- Deleting a logged entry asks here, never with the browser's confirm() -->
  <DeleteEntryDialog />

  <!-- Virtual Co-Working Room & Timed Shared Huddle -->
  <VirtualRoomModal />

  <!-- Incoming Huddle Invite Banner -->
  <div
    v-if="virtualRoom.pending_invite"
    role="alert"
    class="fixed top-16 right-4 left-4 sm:left-auto z-[65] sm:max-w-sm rounded-2xl border p-3.5 shadow-xl bg-white border-blue-200 dark:bg-[#1E1F22] dark:border-blue-800 space-y-2.5"
  >
    <div class="flex items-start gap-2.5">
      <div class="w-8 h-8 rounded-full bg-blue-500/15 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
        <FeatherIcon name="zap" class="w-4 h-4" />
      </div>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-semibold" :class="isDarkMode ? 'text-white' : 'text-gray-900'">
          {{ virtualRoom.pending_invite.initiator_name }} wants a {{ virtualRoom.pending_invite.duration_mins }}m huddle
        </p>
        <p class="text-xs truncate" :class="isDarkMode ? 'text-gray-400' : 'text-gray-600'">
          {{ virtualRoom.pending_invite.topic }}
        </p>
      </div>
    </div>
    <div class="flex justify-end gap-2">
      <Button variant="ghost" size="sm" label="Decline" @click="respondHuddleInvite(virtualRoom.pending_invite.huddle_id, false)">Decline</Button>
      <Button variant="solid" theme="blue" size="sm" class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white" label="Accept & Join" @click="respondHuddleInvite(virtualRoom.pending_invite.huddle_id, true)">Accept &amp; Join</Button>
    </div>
  </div>

  <!-- In-App Auto-Fade Floating Huddle Mini-Timer (fallback & mobile companion) -->
  <div
    v-if="virtualRoom.active_huddle && !showVirtualRoomModal"
    class="fixed bottom-20 right-4 z-[60] rounded-2xl border px-3.5 py-2.5 shadow-lg transition-all duration-300 flex items-center gap-3"
    :class="[
      huddlePhase === 'faded' ? 'opacity-60 hover:opacity-100 border-blue-500/40' : 'opacity-100',
      huddlePhase === 'urgent' ? 'border-amber-500 ring-2 ring-amber-400/30' : '',
      huddlePhase === 'expired' ? 'border-red-500 ring-2 ring-red-500/30' : '',
      isDarkMode ? 'bg-[#1E1F22] text-gray-100' : 'bg-white text-gray-900'
    ]"
  >
    <div class="min-w-0">
      <p class="text-[11px] font-medium truncate max-w-[130px]" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
        {{ huddlePhase === 'expired' ? 'Time is up' : (virtualRoom.active_huddle.topic || 'Huddle') }}
      </p>
      <p class="font-mono text-sm font-bold tabular-nums">
        {{ formatCountdown(huddleRemainingSeconds) }}
      </p>
    </div>
    <Button
      v-if="huddlePhase === 'urgent'"
      variant="solid"
      theme="blue"
      size="sm"
      class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
      label="Add 10 min"
      @click="extendHuddle(10)"
    >
      Add 10 min
    </Button>
    <Button
      v-if="huddlePhase === 'expired'"
      variant="solid"
      theme="blue"
      size="sm"
      class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
      label="End and save"
      @click="endHuddle(true)"
    >
      End and save
    </Button>
    <Button
      v-if="huddlePhase === 'faded'"
      variant="ghost"
      size="sm"
      icon="external-link"
      label="Pop out timer"
      @click="openHuddlePiP"
    />
  </div>

</div>
</template>

<script>
import { provide, computed } from 'vue';
import { entryDayOffsets as dayOffsetsFor } from './utils/timesheetEntry.js';
import { useOmniTrackWorkstation } from './composables/useOmniTrackWorkstation.js';
import { WORKSTATION_KEY } from './composables/useWorkstationContext.js';
import { blockTitle } from './utils/blockTitle.js';
import VirtualRoomModal from './components/dialogs/VirtualRoomModal.vue';

export default {
  name: 'OmniTrackApp',
  components: { VirtualRoomModal },
  setup() {
    const workstation = useOmniTrackWorkstation();
    provide(WORKSTATION_KEY, workstation);

    // The drawers are prop/emit components; these adapt their events to the
    // workstation's real signatures (the earlier wiring named functions that
    // never existed, so every drawer action was a silent no-op).
    const { isBlockCompleted, isPastBlock, isTracking, trackerBlockName, logDaysBack, isManager } = workstation;
    const isOpenPlan = (b) => !!b && !isBlockCompleted(b) && !isPastBlock(b) && !['Rescheduled', 'Cancelled'].includes(b.status);
    const isRecordingOn = (b) => isTracking.value && trackerBlockName.value === b.name;
    // A running session does not hold the plan where it is: rescheduling moves the plan and
    // the session keeps recording on this block until it is stopped. A session with no block
    // of its own (is_live_active) has no plan to move.
    // A missed block (nothing logged) can still be moved forward, however old: the original
    // stays on record as Rescheduled. omnitrack/api/planner.py reschedule_work_block agrees.
    const isMissedPlan = (b) => !!b && isPastBlock(b) && !(parseFloat(b.actual_hours) > 0) && !['Rescheduled', 'Cancelled'].includes(b.status);
    const isBlockReschedulable = (b) => (isOpenPlan(b) || isMissedPlan(b)) && !b.is_live_active;
    // Cancelling a block while its session runs would throw away the work being recorded
    const isBlockCancellable = (b) => isOpenPlan(b) && !b.is_live_active && !isRecordingOn(b);
    // Work session entry day chips: Today, and Yesterday when it can be logged
    const entryDayOffsets = computed(() => dayOffsetsFor(logDaysBack.value, isManager.value));
    const editSessionRow = (session, block) => workstation.openEditSessionModal(block, session);
    // Adding a timesheet entry by hand opens the same dialog as editing one
    const logSessionFor = (block) => workstation.openEditSessionModal(block, {});
    const deleteSessionRow = (session, block) => workstation.confirmDeleteSession(block, session);
    // A logged entry's sheet hands over to its block's sheet; one sheet at a time
    const openSessionBlock = (block) => {
      workstation.showSessionDrawer.value = false;
      workstation.openBlockDrawer(block);
    };
    // And a block's logged entry hands over to that entry's sheet
    const openBlockSession = (session, block) => {
      workstation.showBlockDrawer.value = false;
      workstation.openSessionDrawer(block, session);
    };
    const sendRavenMessage = ({ content }) => {
      workstation.ravenChatInput.value = content;
      return workstation.sendRavenChatMessage();
    };
    return {
      ...workstation,
      blockTitle,
      isBlockReschedulable,
      isBlockCancellable,
      entryDayOffsets,
      editSessionRow,
      logSessionFor,
      deleteSessionRow,
      openSessionBlock,
      openBlockSession,
      sendRavenMessage
    };
  }
};
</script>
