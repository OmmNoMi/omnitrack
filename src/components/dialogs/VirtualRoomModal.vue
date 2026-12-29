<template>
  <FDialog
    v-model="open"
    :title="virtualRoom.room_name || 'Team Meet'"
    subtitle="Schedule a Meet, RSVP, or start a timed team huddle."
    size="md"
  >
    <template #header-icon>
      <FeatherIcon name="video" class="w-4 h-4" />
    </template>

    <div class="space-y-4">
      <!-- Room Join / Leave & Admin Quick-Edit -->
      <div
        class="rounded-xl p-3.5 border flex flex-col gap-3"
        :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-gray-50 border-gray-200'"
      >
        <div class="flex items-center justify-between gap-2 flex-wrap">
          <div class="flex items-center gap-2 min-w-0">
            <span
              class="w-2.5 h-2.5 rounded-full shrink-0"
              :class="virtualRoom.participants.length > 0 ? 'bg-green-500 animate-pulse' : 'bg-gray-400'"
            ></span>
            <span class="text-sm font-medium truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
              {{ virtualRoom.room_url ? `${virtualRoom.room_provider || 'Meet'} ready` : 'No Team Meet link set yet' }}
            </span>
          </div>

          <div class="flex items-center gap-1.5 shrink-0">
            <Button
              variant="ghost"
              size="sm"
              icon="link"
              :label="editingPersonal ? 'Cancel personal link' : 'My Meet link'"
              @click="togglePersonalEdit"
            />
            <Button
              v-if="virtualRoom.can_edit"
              variant="ghost"
              size="sm"
              icon="edit-2"
              :label="editing ? 'Cancel edit' : 'Edit Team link'"
              @click="toggleEdit"
            />
            <Button
              v-if="virtualRoom.is_in_room"
              variant="subtle"
              theme="red"
              size="sm"
              icon-left="log-out"
              class="!text-red-800 dark:!text-red-200"
              label="Leave Meet"
              @click="leaveVirtualRoom"
            >
              Leave
            </Button>
            <Button
              variant="solid"
              theme="blue"
              size="sm"
              class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
              icon-left="video"
              :disabled="!virtualRoom.room_url && !virtualRoom.is_in_room"
              :label="virtualRoom.is_in_room ? 'Open Meet' : 'Join Meet'"
              @click="joinVirtualRoom(true)"
            >
              {{ virtualRoom.is_in_room ? 'Open Meet' : 'Join Meet' }}
            </Button>
          </div>
        </div>

        <!-- Personal Meet URL Quick-Editor -->
        <form v-if="editingPersonal" class="space-y-2 pt-2 border-t" :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'" @submit.prevent="savePersonalEdit">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label for="vr-personal-url" class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">My Personal Meet URL</label>
              <TextInput id="vr-personal-url" v-model="personalUrl" type="url" variant="outline" size="sm" placeholder="https://meet.google.com/xxx-xxxx-xxx" />
            </div>
            <div>
              <label for="vr-personal-dial" class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Dial-in / Passcode</label>
              <TextInput id="vr-personal-dial" v-model="personalDial" type="text" variant="outline" size="sm" placeholder="Optional dial-in" />
            </div>
          </div>
          <div class="flex justify-end gap-2">
            <Button variant="ghost" size="sm" label="Cancel" @click="editingPersonal = false">Cancel</Button>
            <Button variant="solid" theme="blue" size="sm" class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white" type="submit" :loading="virtualRoomLoading" label="Save personal link">Save</Button>
          </div>
        </form>

        <!-- Admin Inline URL Editor -->
        <form v-if="editing" class="space-y-2.5 pt-2 border-t" :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'" @submit.prevent="saveEdit">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label for="vr-room-name" class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Team Meet name</label>
              <TextInput id="vr-room-name" v-model="draftName" type="text" variant="outline" size="sm" placeholder="Team Meet" />
            </div>
            <div>
              <label for="vr-meet-url" class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Default Meet URL</label>
              <TextInput id="vr-meet-url" v-model="draftUrl" type="url" variant="outline" size="sm" placeholder="https://meet.google.com/xxx-xxxx-xxx" />
            </div>
          </div>
          <div class="flex justify-end gap-2">
            <Button variant="ghost" size="sm" label="Cancel" @click="editing = false">Cancel</Button>
            <Button variant="solid" theme="blue" size="sm" class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white" type="submit" :loading="virtualRoomLoading" label="Save link">Save</Button>
          </div>
        </form>
      </div>

      <!-- Discord-style "In the Room" list -->
      <div class="space-y-2">
        <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          In the Meet ({{ virtualRoom.participants.length }})
        </h4>
        <div v-if="virtualRoom.participants.length > 0" class="flex flex-wrap gap-2">
          <div
            v-for="p in virtualRoom.participants"
            :key="p.user"
            class="flex items-center gap-2 px-2.5 py-1.5 rounded-full border text-xs font-medium"
            :class="isDarkMode ? 'bg-gray-800/80 border-gray-700 text-gray-200' : 'bg-white border-gray-200 text-gray-800'"
          >
            <span class="w-2 h-2 rounded-full bg-green-500"></span>
            <span>{{ p.full_name || p.user }}</span>
          </div>
        </div>
        <p v-else class="text-xs" :class="isDarkMode ? 'text-gray-300' : 'text-gray-600'">
          No one is in the Meet right now. Click <strong>Join Meet</strong> when hopping on a call.
        </p>
      </div>

      <!-- Active Huddle Countdown Card -->
      <div
        v-if="virtualRoom.active_huddle"
        class="rounded-xl p-3.5 border border-blue-500/40 bg-blue-50/60 dark:bg-blue-950/30 space-y-2.5"
      >
        <div class="flex items-center justify-between gap-2">
          <div class="min-w-0">
            <p class="text-xs font-semibold text-blue-800 dark:text-blue-200">Active Timed Huddle</p>
            <p class="text-sm font-medium truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
              {{ virtualRoom.active_huddle.topic }}
            </p>
          </div>
          <span class="font-mono text-base font-bold tabular-nums" :class="huddlePhase === 'expired' ? 'text-red-700 dark:text-red-300' : 'text-blue-800 dark:text-blue-200'">
            {{ formatCountdown(huddleRemainingSeconds) }}
          </span>
        </div>
        <div class="flex flex-wrap items-center justify-end gap-2">
          <Button variant="subtle" size="sm" icon-left="external-link" label="Float mini-timer" @click="openHuddlePiP">
            Float timer
          </Button>
          <Button variant="subtle" theme="blue" size="sm" class="!text-blue-700 dark:!text-blue-200" label="+10m Extend" @click="extendHuddle(10)">
            +10m Extend
          </Button>
          <Button variant="solid" theme="green" size="sm" class="enabled:!bg-green-700 enabled:hover:!bg-green-800 enabled:!text-white" label="Save & Exit" @click="endHuddle(true)">
            Save &amp; Exit
          </Button>
        </div>
      </div>

      <!-- Waiting for teammate(s) to accept -->
      <div
        v-else-if="pendingSentHuddle"
        class="rounded-xl px-3.5 py-2.5 border border-amber-500/40 bg-amber-50/60 dark:bg-amber-950/25 flex items-center justify-between gap-2"
      >
        <div class="min-w-0">
          <p class="text-xs font-semibold text-amber-800 dark:text-amber-200">
            Waiting for {{ (pendingSentHuddle.target_names || [pendingSentHuddle.target_name]).join(', ') }} to accept...
          </p>
          <p class="text-[11px] truncate" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
            {{ pendingSentHuddle.topic }} · {{ pendingSentHuddle.duration_mins }}m (work session &amp; timer start on accept)
          </p>
        </div>
        <Button variant="ghost" size="sm" label="Dismiss" @click="pendingSentHuddle = null">Dismiss</Button>
      </div>

      <!-- Material Mode Switcher + Section Content -->
      <template v-else>
        <div
          ref="tablistRef"
          role="tablist"
          aria-label="Meet modes"
          class="flex items-center gap-1 border-b"
          :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'"
        >
          <button
            v-for="(tab, idx) in modeTabs"
            :key="tab.id"
            role="tab"
            type="button"
            :aria-selected="activeMode === tab.id"
            :tabindex="activeMode === tab.id ? 0 : -1"
            :class="[TAB, tabTone(activeMode === tab.id)]"
            @click="activeMode = tab.id"
            @keydown="onTabKeydown($event, idx)"
          >
            <FeatherIcon :name="tab.icon" class="w-3.5 h-3.5" aria-hidden="true" />
            <span>{{ tab.label }}</span>
            <span v-if="tab.count !== null" :class="[COUNT, countTone(activeMode === tab.id)]">{{ tab.count }}</span>
            <span v-if="activeMode === tab.id" :class="INDICATOR" aria-hidden="true"></span>
          </button>
        </div>

        <ScheduledMeetSection
          v-if="activeMode === 'schedule' || activeMode === 'upcoming'"
          :mode="activeMode"
          :is-dark-mode="isDarkMode"
          :virtual-room-loading="virtualRoomLoading"
          :preset-durations="virtualRoom.preset_durations || [15, 30, 45]"
          :teammates="teammates"
          :projects="projects || []"
          :tasks="tasks || []"
          :upcoming-meets="virtualRoom.upcoming_meets || []"
          :ended-meets="virtualRoom.ended_meets || []"
          :preview-meet-link="previewMeetLink"
          :payroll-closed-through="payrollClosedThrough"
          :on-cross-file="handleCrossFile"
          @schedule="handleScheduleMeet"
          @rsvp="rsvpMeet"
        />

        <InstantHuddleSection
          v-else
          :is-dark-mode="isDarkMode"
          :virtual-room-loading="virtualRoomLoading"
          :room-url="virtualRoom.room_url || ''"
          :preset-durations="virtualRoom.preset_durations || [15, 30, 45]"
          :teammates="teammates"
          :projects="projects || []"
          :tasks="tasks || []"
          @start-huddle="startHuddle"
        />
      </template>
    </div>
  </FDialog>
</template>

<script>
import { computed, ref, watch } from "vue";
import FDialog from "../common/FDialog.vue";
import ScheduledMeetSection from "./ScheduledMeetSection.vue";
import InstantHuddleSection from "./InstantHuddleSection.vue";
import { TAB, INDICATOR, COUNT, tabTone, countTone } from "../../utils/materialTab.js";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "VirtualRoomModal",
  components: { FDialog, ScheduledMeetSection, InstantHuddleSection },
  setup() {
    const ctx = useWorkstationContext([
      "currentUser", "isDarkMode", "teamMembers", "projects", "tasks", "plannerData",
      "showVirtualRoomModal", "virtualRoom", "pendingSentHuddle", "virtualRoomLoading",
      "huddleRemainingSeconds", "huddlePhase", "formatCountdown",
      "saveVirtualRoomSettings", "joinVirtualRoom", "leaveVirtualRoom",
      "sendHuddleInvite", "extendHuddle", "endHuddle", "openHuddlePiP",
      "previewMeetLink", "savePersonalMeet", "scheduleMeet", "rsvpMeet", "crossFileMeetSession",
    ]);
    const {
      currentUser, isDarkMode, teamMembers, projects, tasks, plannerData,
      showVirtualRoomModal, virtualRoom, pendingSentHuddle, virtualRoomLoading,
      huddleRemainingSeconds, huddlePhase, formatCountdown,
      saveVirtualRoomSettings, joinVirtualRoom, leaveVirtualRoom,
      sendHuddleInvite, extendHuddle, endHuddle, openHuddlePiP,
      previewMeetLink, savePersonalMeet, scheduleMeet, rsvpMeet, crossFileMeetSession,
    } = ctx;

    const activeMode = ref("schedule");
    const tablistRef = ref(null);
    const editing = ref(false);
    const editingPersonal = ref(false);
    const draftName = ref("");
    const draftUrl = ref("");
    const personalUrl = ref("");
    const personalDial = ref("");

    const modeTabs = computed(() => [
      { id: "schedule", label: "Schedule", icon: "calendar", count: null },
      { id: "upcoming", label: "Upcoming", icon: "clock", count: (virtualRoom.value?.upcoming_meets || []).length },
      { id: "huddle", label: "Instant Huddle", icon: "zap", count: null },
    ]);

    const onTabKeydown = (e, idx) => {
      const tabs = modeTabs.value;
      let nextIdx = -1;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabs.length - 1;
      if (nextIdx >= 0) {
        e.preventDefault();
        activeMode.value = tabs[nextIdx].id;
        tablistRef.value?.querySelectorAll('[role="tab"]')?.[nextIdx]?.focus();
      }
    };

    const open = computed({ get: () => showVirtualRoomModal.value, set: (v) => { showVirtualRoomModal.value = v; } });
    const teammates = computed(() => (teamMembers.value || []).filter((m) => m.name && m.name !== currentUser.value));
    const payrollClosedThrough = computed(() => plannerData.value?.payroll_closed_through || null);

    watch(open, (isOpen) => {
      if (isOpen) {
        editing.value = false;
        editingPersonal.value = false;
        draftName.value = virtualRoom.value.room_name || "Team Meet";
        draftUrl.value = virtualRoom.value.room_url || "";
        personalUrl.value = virtualRoom.value.personal_meet_url || "";
        personalDial.value = virtualRoom.value.personal_meet_dial_in || "";
      }
    });

    const toggleEdit = () => {
      editing.value = !editing.value;
      if (editing.value) {
        draftName.value = virtualRoom.value.room_name || "Team Meet";
        draftUrl.value = virtualRoom.value.room_url || "";
      }
    };
    const togglePersonalEdit = () => {
      editingPersonal.value = !editingPersonal.value;
      if (editingPersonal.value) {
        personalUrl.value = virtualRoom.value.personal_meet_url || "";
        personalDial.value = virtualRoom.value.personal_meet_dial_in || "";
      }
    };
    const saveEdit = async () => { if (await saveVirtualRoomSettings(draftName.value, draftUrl.value)) editing.value = false; };
    const savePersonalEdit = async () => { if (await savePersonalMeet(personalUrl.value, personalDial.value)) editingPersonal.value = false; };
    const startHuddle = async ({ targets, duration, topic, project, task, meetUrl }) => {
      await sendHuddleInvite(targets, duration, topic, project, task, meetUrl);
    };
    const handleScheduleMeet = async (payload) => {
      const res = await scheduleMeet(payload);
      if (res) activeMode.value = "upcoming";
    };
    const handleCrossFile = async ({ blockName, fromTime, toTime, notes, targetUsers }) => {
      return await crossFileMeetSession(blockName, fromTime, toTime, notes, targetUsers);
    };

    return {
      TAB, INDICATOR, COUNT, tabTone, countTone,
      isDarkMode, projects, tasks, virtualRoom, pendingSentHuddle, virtualRoomLoading,
      huddleRemainingSeconds, huddlePhase, formatCountdown, joinVirtualRoom, leaveVirtualRoom,
      extendHuddle, endHuddle, openHuddlePiP, previewMeetLink, rsvpMeet,
      open, activeMode, tablistRef, modeTabs, onTabKeydown, teammates, payrollClosedThrough,
      editing, editingPersonal, draftName, draftUrl, personalUrl, personalDial,
      toggleEdit, togglePersonalEdit, saveEdit, savePersonalEdit,
      startHuddle, handleScheduleMeet, handleCrossFile,
    };
  },
};
</script>
