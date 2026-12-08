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
              class="!text-red-700 dark:!text-red-300"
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
            <Button variant="solid" theme="blue" size="sm" type="submit" :loading="virtualRoomLoading" label="Save personal link">Save</Button>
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
        <div class="flex items-center justify-between">
          <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
            In the Meet ({{ virtualRoom.participants.length }})
          </h4>
        </div>
        <div v-if="virtualRoom.participants.length > 0" class="flex flex-wrap gap-2">
          <div
            v-for="p in virtualRoom.participants"
            :key="p.user"
            class="flex items-center gap-2 px-2.5 py-1.5 rounded-full border text-xs font-medium"
            :class="isDarkMode ? 'bg-[#1E1F22] border-gray-800 text-gray-200' : 'bg-white border-gray-200 text-gray-800'"
          >
            <span class="w-2 h-2 rounded-full bg-green-500 shrink-0"></span>
            <span class="truncate max-w-[140px]">{{ p.full_name }}</span>
          </div>
        </div>
        <p v-else class="text-xs" :class="isDarkMode ? 'text-gray-400' : 'text-gray-600'">
          Meet is quiet right now — schedule a session or start a quick huddle.
        </p>
      </div>

      <!-- Active Huddle Control Bar (if currently in a timed huddle) -->
      <div
        v-if="virtualRoom.active_huddle"
        class="rounded-xl p-3.5 border border-blue-500/40 bg-blue-50/60 dark:bg-blue-950/30 space-y-2.5"
      >
        <div class="flex items-center justify-between gap-2">
          <div class="min-w-0">
            <p class="text-xs font-semibold text-blue-700 dark:text-blue-300">Active Timed Huddle</p>
            <p class="text-sm font-medium truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
              {{ virtualRoom.active_huddle.topic }}
            </p>
          </div>
          <span class="font-mono text-base font-bold tabular-nums" :class="huddlePhase === 'expired' ? 'text-red-600 dark:text-red-400' : 'text-blue-700 dark:text-blue-300'">
            {{ formatCountdown(huddleRemainingSeconds) }}
          </span>
        </div>
        <div class="flex flex-wrap items-center justify-end gap-2">
          <Button variant="subtle" size="sm" icon-left="external-link" label="Float mini-timer" @click="openHuddlePiP">
            Float timer
          </Button>
          <Button variant="subtle" theme="blue" size="sm" class="!text-blue-700 dark:!text-blue-300" label="+10m Extend" @click="extendHuddle(10)">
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
          <p class="text-xs font-semibold text-amber-700 dark:text-amber-300">
            Waiting for {{ (pendingSentHuddle.target_names || [pendingSentHuddle.target_name]).join(', ') }} to accept...
          </p>
          <p class="text-[11px] truncate" :class="isDarkMode ? 'text-gray-400' : 'text-gray-600'">
            {{ pendingSentHuddle.topic }} · {{ pendingSentHuddle.duration_mins }}m (work session &amp; timer start on accept)
          </p>
        </div>
        <Button variant="ghost" size="sm" label="Dismiss" @click="pendingSentHuddle = null">Dismiss</Button>
      </div>

      <!-- Mode Switcher + Section Content -->
      <template v-else>
        <div class="flex items-center gap-1.5 border-b pb-2" :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'">
          <Button
            :variant="activeMode === 'schedule' ? 'solid' : 'ghost'"
            :theme="activeMode === 'schedule' ? 'blue' : 'gray'"
            size="sm"
            icon-left="calendar"
            label="Schedule Meet"
            @click="activeMode = 'schedule'"
          >
            Schedule
          </Button>
          <Button
            :variant="activeMode === 'upcoming' ? 'solid' : 'ghost'"
            :theme="activeMode === 'upcoming' ? 'blue' : 'gray'"
            size="sm"
            icon-left="clock"
            label="Upcoming Meets"
            @click="activeMode = 'upcoming'"
          >
            Upcoming ({{ (virtualRoom.upcoming_meets || []).length }})
          </Button>
          <Button
            :variant="activeMode === 'huddle' ? 'solid' : 'ghost'"
            :theme="activeMode === 'huddle' ? 'blue' : 'gray'"
            size="sm"
            icon-left="zap"
            label="Instant Huddle"
            @click="activeMode = 'huddle'"
          >
            Instant Huddle
          </Button>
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
          :preview-meet-link="previewMeetLink"
          @schedule="handleScheduleMeet"
          @rsvp="rsvpMeet"
          @cross-file="handleCrossFile"
        />

        <!-- Instant Timed Huddle -->
        <div
          v-else
          class="rounded-xl p-3.5 border space-y-2.5"
          :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-gray-50 border-gray-200'"
        >
        <div class="flex items-center justify-between">
          <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
            Timed Meeting / Huddle (Auto-Logs Everyone Who Accepts)
          </h4>
        </div>

        <!-- Searchable Teammate Dropdown + Selected Pills -->
        <div v-if="teammates.length > 0" class="space-y-1.5">
          <label for="vr-huddle-teammate" class="block text-[11px] font-medium" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
            Add teammates to invite:
          </label>
          <Combobox
            id="vr-huddle-teammate"
            aria-label="Add teammates to invite"
            open-on-click
            variant="outline"
            size="sm"
            :model-value="''"
            :options="availableHuddleOptions"
            placeholder="Search & add teammate..."
            @update:model-value="onPickHuddleTarget"
          />
          <div v-if="huddleTargets.length > 0" class="flex flex-wrap gap-1.5 pt-0.5">
            <Button
              v-for="uid in huddleTargets"
              :key="uid"
              variant="subtle"
              theme="blue"
              size="sm"
              class="!rounded-full !text-blue-800 dark:!text-blue-200"
              icon-right="x"
              :label="`Remove ${teammateName(uid)}`"
              @click="toggleTarget(uid)"
            >
              {{ teammateName(uid) }}
            </Button>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <div class="sm:col-span-2">
            <label for="vr-huddle-topic" class="sr-only">Meeting name or topic</label>
            <TextInput
              id="vr-huddle-topic"
              v-model="huddleTopic"
              type="text"
              variant="outline"
              size="sm"
              placeholder="Meeting name / topic"
            />
          </div>

          <div>
            <label for="vr-huddle-project" class="sr-only">Project</label>
            <Combobox
              id="vr-huddle-project"
              open-on-click
              variant="outline"
              size="sm"
              :model-value="huddleProject"
              :options="projectOptions"
              placeholder="Project (optional)"
              @update:model-value="onSelectProject"
            />
          </div>

          <div>
            <label for="vr-huddle-task" class="sr-only">Task</label>
            <Combobox
              id="vr-huddle-task"
              open-on-click
              variant="outline"
              size="sm"
              :model-value="huddleTask"
              :options="taskOptions"
              placeholder="Task (optional)"
              @update:model-value="onSelectTask"
            />
          </div>

          <div class="sm:col-span-2">
            <label for="vr-huddle-meet-url" class="sr-only">Custom Google Meet URL</label>
            <TextInput
              id="vr-huddle-meet-url"
              v-model="huddleMeetUrl"
              type="url"
              variant="outline"
              size="sm"
              :placeholder="virtualRoom.room_url ? 'Uses Room Meet URL (or paste custom link)' : 'Paste Google Meet URL (optional)'"
            />
          </div>
        </div>

        <p class="text-[11px] truncate" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Meet link: <span class="font-mono">{{ huddleMeetUrl || virtualRoom.room_url || 'Not set yet — add Room Meet link above or paste one here' }}</span>
        </p>

        <div class="flex items-center justify-between gap-2 flex-wrap pt-1">
          <div class="flex items-center gap-1">
            <Button
              v-for="mins in (virtualRoom.preset_durations || [15, 30, 45])"
              :key="mins"
              :variant="huddleDuration === mins ? 'solid' : 'outline'"
              :theme="huddleDuration === mins ? 'blue' : 'gray'"
              size="sm"
              :class="huddleDuration === mins ? 'enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white' : ''"
              :aria-pressed="huddleDuration === mins"
              :label="`${mins} minutes`"
              @click="huddleDuration = mins"
            >
              {{ mins }}m
            </Button>
          </div>
          <Button
            variant="solid"
            theme="blue"
            size="sm"
            class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
            icon-left="zap"
            :disabled="huddleTargets.length === 0"
            :loading="virtualRoomLoading"
            label="Save and invite"
            @click="startHuddle"
          >
            Save &amp; Invite ({{ huddleTargets.length }}) · {{ huddleDuration }}m
          </Button>
        </div>

        <p v-if="teammates.length === 0" class="text-[11px]" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Tip: Add another Employee / OmniTrack User in Desk to select &amp; invite them here.
        </p>
        </div>
      </template>
    </div>
  </FDialog>
</template>

<script>
import { computed, ref, watch } from "vue";
import FDialog from "../common/FDialog.vue";
import ScheduledMeetSection from "./ScheduledMeetSection.vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "VirtualRoomModal",
  components: { FDialog, ScheduledMeetSection },
  setup() {
    const ctx = useWorkstationContext([
      "currentUser", "isDarkMode", "teamMembers", "projects", "tasks",
      "showVirtualRoomModal", "virtualRoom", "pendingSentHuddle", "virtualRoomLoading",
      "huddleRemainingSeconds", "huddlePhase", "formatCountdown",
      "saveVirtualRoomSettings", "joinVirtualRoom", "leaveVirtualRoom",
      "sendHuddleInvite", "extendHuddle", "endHuddle", "openHuddlePiP",
      "previewMeetLink", "savePersonalMeet", "scheduleMeet", "rsvpMeet", "crossFileMeetSession",
    ]);
    const {
      currentUser, isDarkMode, teamMembers, projects, tasks,
      showVirtualRoomModal, virtualRoom, pendingSentHuddle, virtualRoomLoading,
      huddleRemainingSeconds, huddlePhase, formatCountdown,
      saveVirtualRoomSettings, joinVirtualRoom, leaveVirtualRoom,
      sendHuddleInvite, extendHuddle, endHuddle, openHuddlePiP,
      previewMeetLink, savePersonalMeet, scheduleMeet, rsvpMeet, crossFileMeetSession,
    } = ctx;

    const activeMode = ref("schedule");
    const editing = ref(false);
    const editingPersonal = ref(false);
    const draftName = ref("");
    const draftUrl = ref("");
    const personalUrl = ref("");
    const personalDial = ref("");
    const huddleTargets = ref([]);
    const huddleDuration = ref(15);
    const huddleTopic = ref("");
    const huddleProject = ref("");
    const huddleTask = ref("");
    const huddleMeetUrl = ref("");

    const filteredTasks = computed(() => {
      const list = tasks.value || [];
      return huddleProject.value ? list.filter((t) => t.project === huddleProject.value) : list;
    });
    const projectOptions = computed(() => [
      { label: "Project (optional)", value: "" },
      ...(projects.value || []).map((p) => ({ label: p.project_name || p.name, value: p.name })),
    ]);
    const taskOptions = computed(() => [
      { label: "Task (optional)", value: "" },
      ...filteredTasks.value.map((t) => ({ label: t.subject || t.name, value: t.name })),
    ]);
    const onSelectProject = (val) => { huddleProject.value = val && typeof val === "object" ? (val.value || "") : (val || ""); };
    const onSelectTask = (val) => { huddleTask.value = val && typeof val === "object" ? (val.value || "") : (val || ""); };
    watch(huddleProject, () => {
      if (huddleTask.value && !filteredTasks.value.some((t) => t.name === huddleTask.value)) huddleTask.value = "";
    });

    const open = computed({ get: () => showVirtualRoomModal.value, set: (v) => { showVirtualRoomModal.value = v; } });
    const teammates = computed(() => (teamMembers.value || []).filter((m) => m.name && m.name !== currentUser.value));
    const availableHuddleOptions = computed(() => teammates.value.filter((m) => !huddleTargets.value.includes(m.name)).map((m) => ({ label: m.full_name || m.name, value: m.name })));
    const teammateName = (uid) => { const m = teammates.value.find((t) => t.name === uid); return m ? (m.full_name || m.name) : uid; };
    const onPickHuddleTarget = (val) => {
      const uid = val && typeof val === "object" ? (val.value || "") : (val || "");
      if (uid && !huddleTargets.value.includes(uid)) huddleTargets.value = [...huddleTargets.value, uid];
    };
    const toggleTarget = (uid) => {
      huddleTargets.value = huddleTargets.value.includes(uid)
        ? huddleTargets.value.filter((u) => u !== uid)
        : [...huddleTargets.value, uid];
    };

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
    const startHuddle = async () => {
      if (huddleTargets.value.length === 0) return;
      await sendHuddleInvite(huddleTargets.value, huddleDuration.value, huddleTopic.value, huddleProject.value, huddleTask.value, huddleMeetUrl.value);
      huddleTargets.value = []; huddleTopic.value = ""; huddleProject.value = ""; huddleTask.value = ""; huddleMeetUrl.value = "";
    };
    const handleScheduleMeet = async (payload) => {
      const res = await scheduleMeet(payload);
      if (res) activeMode.value = "upcoming";
    };
    const handleCrossFile = async ({ blockName, fromTime, toTime, notes, targetUsers }) => {
      await crossFileMeetSession(blockName, fromTime, toTime, notes, targetUsers);
    };

    return {
      isDarkMode, projects, tasks, virtualRoom, pendingSentHuddle, virtualRoomLoading,
      huddleRemainingSeconds, huddlePhase, formatCountdown, joinVirtualRoom, leaveVirtualRoom,
      extendHuddle, endHuddle, openHuddlePiP, previewMeetLink, rsvpMeet,
      open, activeMode, teammates, availableHuddleOptions, teammateName, onPickHuddleTarget, toggleTarget, editing, editingPersonal,
      draftName, draftUrl, personalUrl, personalDial, huddleTargets, huddleDuration,
      huddleTopic, huddleProject, huddleTask, huddleMeetUrl, projectOptions, taskOptions,
      onSelectProject, onSelectTask, toggleEdit, togglePersonalEdit, saveEdit, savePersonalEdit,
      startHuddle, handleScheduleMeet, handleCrossFile,
    };
  },
};
</script>
