<template>
  <FDialog
    v-model="open"
    :title="virtualRoom.room_name || 'Team Meet'"
    size="md"
    :esc-back="Boolean(roomForm) || editingNow"
    @back="stepBack"
  >
    <div ref="tablistRef" role="tablist" aria-label="Team Meet" class="flex border-b border-outline-gray-1" @keydown="onTabKeydown">
      <button
        v-for="t in modeTabs"
        :id="`vr-tab-${t.value}`"
        :key="t.value"
        type="button"
        role="tab"
        :aria-selected="activeMode === t.value ? 'true' : 'false'"
        aria-controls="vr-panel"
        :tabindex="activeMode === t.value ? 0 : -1"
        :class="[TAB, tabTone(activeMode === t.value)]"
        @click="pickTab(t.value)"
      >
        {{ t.label }}
        <span v-if="t.count" :class="[COUNT, countTone(activeMode === t.value)]">{{ t.count }}</span>
        <span v-if="activeMode === t.value" :class="INDICATOR" aria-hidden="true"></span>
      </button>
    </div>

    <div id="vr-panel" role="tabpanel" :aria-labelledby="`vr-tab-${activeMode}`">
    <ScheduledMeetSection
      v-model:editing="editing"
      v-show="activeMode !== 'huddle'"
      :mode="activeMode"
      :current-user="currentUser"
      :is-dark-mode="isDarkMode"
      :virtual-room-loading="virtualRoomLoading"
      :preset-durations="virtualRoom.preset_durations"
      :teammates="teammates"
      :projects="projects || []"
      :tasks="tasks || []"
      :upcoming-meets="virtualRoom.upcoming_meets"
      :ended-meets="virtualRoom.ended_meets"
      :payroll-closed-through="payrollClosedThrough"
      :preview-meet-link="previewMeetLink"
      :schedule="handleSchedule"
      :update="saveEdit"
      :rsvp="rsvpMeet"
      :join="joinMeet"
      :leave="leaveMeet"
      :cancel="cancelMeet"
      :cross-file="crossFileMeetSession"
    />

    <!-- One thing at a time: the running huddle, the invite that is waiting, or a new one.
         The room itself is a single row under it. -->
    <template v-if="activeMode === 'huddle'">
    <section v-if="virtualRoom.active_huddle" class="py-4 text-center" aria-label="Running huddle">
      <p class="text-base font-semibold text-ink-gray-9 break-words">{{ virtualRoom.active_huddle.topic || 'Huddle' }}</p>
      <p v-if="huddlePeople" class="mt-0.5 text-sm text-ink-gray-7 break-words">With {{ huddlePeople }}</p>
      <p
        role="timer"
        aria-label="Time left"
        class="mt-4 font-mono text-[48px] font-semibold tracking-tight tabular-nums leading-none"
        :class="huddlePhase === 'expired' ? 'text-red-700 dark:text-red-300' : 'text-ink-gray-9'"
      >{{ formatCountdown(huddleRemainingSeconds) }}</p>
      <p class="mt-3 text-sm text-ink-gray-7">{{ huddlePhase === 'expired' ? 'Time is up' : `Ends at ${endsAt}` }}</p>
    </section>

    <section v-else-if="pendingSentHuddle" class="py-4 text-center" aria-label="Invite sent">
      <p class="text-base font-semibold text-ink-gray-9 break-words">Waiting for {{ invitedPeople }}</p>
      <p class="mt-1 text-sm text-ink-gray-7 break-words">{{ pendingSentHuddle.topic || 'Huddle' }}, {{ pendingSentHuddle.duration_mins }} minutes. The timer starts when someone accepts.</p>
    </section>

    <form v-else-if="teammates.length" id="vr-huddle-form" novalidate class="space-y-4" @submit.prevent="startHuddle">
      <div>
        <label for="vr-huddle-people" class="block mb-1 text-sm font-medium text-ink-gray-8">Start a huddle with</label>
        <MultiSelect
          id="vr-huddle-people"
          v-model="huddleTargets"
          variant="outline"
          size="md"
          :options="peopleOptions"
          placeholder="Search people"
          empty-text="No one matches"
          @update:open="focusListSearch"
        >
          <!-- Own trigger: the built-in one shows the search box's placeholder when empty -->
          <template #trigger="{ open: listOpen }">
            <Button
              id="vr-huddle-people"
              variant="outline"
              size="md"
              class="w-full !justify-between"
              icon-right="chevron-down"
              aria-haspopup="listbox"
              data-autofocus
              :aria-expanded="listOpen ? 'true' : 'false'"
              :label="'Start a huddle with: ' + (pickedPeople || 'no one picked')"
              :title="pickedPeople || undefined"
            >
              <span class="truncate" :class="pickedPeople ? 'text-ink-gray-8' : 'text-ink-gray-7'">{{ pickedPeople || 'Pick teammates' }}</span>
            </Button>
          </template>
          <template #footer="{ clearAll, selectedOptions }">
            <div class="flex items-center justify-between gap-2 border-t border-outline-gray-1 px-3 py-1.5">
              <span class="text-sm text-ink-gray-7">{{ selectedOptions.length ? `${selectedOptions.length} picked` : 'Pick one or more' }}</span>
              <Button v-if="selectedOptions.length" variant="ghost" size="sm" label="Clear" @click="clearAll" />
            </div>
          </template>
        </MultiSelect>
      </div>

      <div>
        <p class="mb-1 text-sm font-medium text-ink-gray-8" aria-hidden="true">How long</p>
        <ChoiceChips v-model="huddleDuration" block aria-label="How long" :options="lengths" />
      </div>

      <div>
        <label for="vr-huddle-topic" class="block mb-1 text-sm font-medium text-ink-gray-8">Topic</label>
        <TextInput id="vr-huddle-topic" v-model="huddleTopic" variant="outline" size="md" placeholder="Optional" autocomplete="off" />
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div class="min-w-0">
          <label for="vr-huddle-project" class="block mb-1 text-sm font-medium text-ink-gray-8">Project</label>
          <Combobox
            id="vr-huddle-project"
            open-on-click
            variant="outline"
            size="md"
            :model-value="huddleProject"
            :options="projectOptions"
            placeholder="Optional"
            @update:model-value="onSelectProject"
          />
        </div>
        <div class="min-w-0">
          <label for="vr-huddle-task" class="block mb-1 text-sm font-medium text-ink-gray-8">Task</label>
          <Combobox
            id="vr-huddle-task"
            open-on-click
            variant="outline"
            size="md"
            :model-value="huddleTask"
            :options="taskOptions"
            placeholder="Optional"
            @update:model-value="onSelectTask"
          />
        </div>
      </div>

      <div>
        <label for="vr-huddle-meet-url" class="block mb-1 text-sm font-medium text-ink-gray-8">Meet link for this huddle</label>
        <TextInput
          id="vr-huddle-meet-url"
          v-model="huddleMeetUrl"
          type="url"
          variant="outline"
          size="md"
          :placeholder="virtualRoom.room_url ? 'The room\'s link, unless you paste another' : 'Optional'"
        />
      </div>
    </form>

    <p v-else class="py-2 text-sm text-ink-gray-7">There is no one to invite to a huddle yet.</p>
    </template>
    </div>

    <p v-if="virtualRoomError" role="alert" ref="refusalRef" class="text-sm text-ink-red-4">{{ virtualRoomError }}</p>

    <VirtualRoomLine v-model:form="roomForm" />

    <template v-if="hasFooter" #actions>
      <div v-if="activeMode === 'schedule'" class="flex justify-end">
        <Button
          variant="solid"
          theme="blue"
          type="submit"
          form="vr-meet-form"
          class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
          :loading="virtualRoomLoading"
          label="Schedule Meet"
        />
      </div>
      <div v-else-if="editingNow" class="flex justify-end gap-2">
        <Button variant="ghost" label="Cancel edit" @click="stopEditing" />
        <Button
          variant="solid"
          theme="blue"
          type="submit"
          form="vr-meet-edit-form"
          class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
          :loading="virtualRoomLoading"
          label="Save changes"
        />
      </div>
      <div v-else-if="virtualRoom.active_huddle" class="flex items-center justify-end gap-2 w-full">
        <Button v-if="canFloat" variant="ghost" icon="external-link" label="Float timer" tooltip="Float timer" class="mr-auto" @click="openHuddlePiP" />
        <Button variant="subtle" label="Add 10 min" @click="extendHuddle(10)" />
        <Button
          variant="solid"
          theme="blue"
          class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
          label="End and save"
          tooltip="Ends it for everyone and logs the time"
          data-autofocus
          @click="endHuddle(true)"
        />
      </div>
      <div v-else-if="pendingSentHuddle" class="flex justify-end">
        <Button variant="subtle" label="Invite someone else" data-autofocus @click="pendingSentHuddle = null" />
      </div>
      <div v-else class="flex items-center justify-between gap-3">
        <p class="text-sm text-ink-gray-7">Time is logged for everyone who accepts.</p>
        <Button
          variant="solid"
          theme="blue"
          type="submit"
          form="vr-huddle-form"
          class="shrink-0 enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
          :class="DISABLED_SOLID"
          :disabled="huddleTargets.length === 0"
          :loading="virtualRoomLoading"
          label="Send invite"
        />
      </div>
    </template>
  </FDialog>
</template>

<script>
import { computed, nextTick, ref, watch } from "vue";
import ChoiceChips from "../common/ChoiceChips.vue";
import FDialog from "../common/FDialog.vue";
import ScheduledMeetSection from "./ScheduledMeetSection.vue";
import VirtualRoomLine from "./VirtualRoomLine.vue";
import { useMeetEdit } from "../../composables/useMeetEdit.js";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";
import { COUNT, INDICATOR, TAB, countTone, tabTone } from "../../utils/materialTab.js";
import { focusListSearch } from "../../utils/popover.js";
import { DISABLED_SOLID } from "../../utils/sessionFrame.js";

export default {
  name: "VirtualRoomModal",
  components: { ChoiceChips, FDialog, ScheduledMeetSection, VirtualRoomLine },
  setup() {
    const {
      currentUser,
      teamMembers,
      projects,
      tasks,
      showVirtualRoomModal,
      virtualRoom,
      pendingSentHuddle,
      virtualRoomLoading,
      virtualRoomError,
      huddleRemainingSeconds,
      huddlePhase,
      formatCountdown,
      sendHuddleInvite,
      extendHuddle,
      endHuddle,
      openHuddlePiP,
      isDarkMode,
      plannerData,
      previewMeetLink,
      scheduleMeet,
      rsvpMeet,
      joinMeet,
      leaveMeet,
      cancelMeet,
      updateMeet,
      crossFileMeetSession,
    } = useWorkstationContext([
      "currentUser",
      "teamMembers",
      "projects",
      "tasks",
      "showVirtualRoomModal",
      "virtualRoom",
      "pendingSentHuddle",
      "virtualRoomLoading",
      "virtualRoomError",
      "huddleRemainingSeconds",
      "huddlePhase",
      "formatCountdown",
      "sendHuddleInvite",
      "extendHuddle",
      "endHuddle",
      "openHuddlePiP",
      "isDarkMode",
      "plannerData",
      "previewMeetLink",
      "scheduleMeet",
      "rsvpMeet",
      "joinMeet",
      "leaveMeet",
      "cancelMeet",
      "updateMeet",
      "crossFileMeetSession",
    ]);

    const activeMode = ref("schedule");
    const tablistRef = ref(null);
    const modeTabs = computed(() => [
      { value: "schedule", label: "Schedule", count: "" },
      { value: "upcoming", label: "Upcoming", count: virtualRoom.value.upcoming_meets?.length || "" },
      // The floating countdown is away while this dialog is open, so the tab carries it
      { value: "huddle", label: "Huddle", count: virtualRoom.value.active_huddle && activeMode.value !== "huddle" ? formatCountdown(huddleRemainingSeconds.value) : "" },
    ]);
    const pickTab = (value) => {
      virtualRoomError.value = "";
      activeMode.value = value;
    };
    const onTabKeydown = async (e) => {
      const all = modeTabs.value.map((t) => t.value);
      const at = all.indexOf(activeMode.value);
      const to = { ArrowRight: (at + 1) % all.length, ArrowLeft: (at - 1 + all.length) % all.length, Home: 0, End: all.length - 1 }[e.key];
      if (to === undefined) return;
      e.preventDefault();
      pickTab(all[to]);
      await nextTick();
      tablistRef.value?.querySelector('[aria-selected="true"]')?.focus();
    };
    const payrollClosedThrough = computed(() => plannerData.value?.payroll_closed_through || null);
    const handleSchedule = async (payload) => {
      const done = await scheduleMeet(payload);
      if (!done) return false;
      activeMode.value = "upcoming";
      await nextTick();
      document.getElementById("vr-tab-upcoming")?.focus();
      return true;
    };

    const { editing, editingNow, stopEditing, saveEdit } = useMeetEdit({
      onUpcoming: () => activeMode.value === "upcoming",
      updateMeet,
      clearError: () => { virtualRoomError.value = ""; },
    });
    // Escape closes the innermost open form first
    const stepBack = () => (roomForm.value ? (roomForm.value = "") : stopEditing());

    // Enter in a long form can refuse below the fold
    const refusalRef = ref(null);
    watch(virtualRoomError, async (why) => {
      if (!why) return;
      await nextTick();
      refusalRef.value?.scrollIntoView?.({ block: "nearest" });
    });
    // The room row's open form: "room", "personal", or none
    const roomForm = ref("");
    // One footer action per tab; none beside an open form, which has its own
    const hasFooter = computed(() => {
      if (roomForm.value) return false;
      if (activeMode.value === "upcoming") return editingNow.value;
      return activeMode.value === "schedule" || !!(virtualRoom.value.active_huddle || pendingSentHuddle.value || teammates.value.length);
    });
    const huddleTargets = ref([]);
    const huddleDuration = ref(15);
    const huddleTopic = ref("");
    const huddleProject = ref("");
    const huddleTask = ref("");
    const huddleMeetUrl = ref("");

    const filteredTasks = computed(() => {
      const list = tasks.value || [];
      if (!huddleProject.value) return list;
      return list.filter((t) => t.project === huddleProject.value);
    });

    const projectOptions = computed(() => [
      { label: "No project", value: "" },
      ...(projects.value || []).map((p) => ({ label: p.project_name || p.name, value: p.name })),
    ]);

    const taskOptions = computed(() => [
      { label: "No task", value: "" },
      ...filteredTasks.value.map((t) => ({ label: t.subject || t.name, value: t.name })),
    ]);

    const onSelectProject = (val) => {
      huddleProject.value = val && typeof val === "object" ? (val.value || "") : (val || "");
    };

    const onSelectTask = (val) => {
      huddleTask.value = val && typeof val === "object" ? (val.value || "") : (val || "");
    };

    watch(huddleProject, () => {
      if (huddleTask.value && !filteredTasks.value.some((t) => t.name === huddleTask.value)) {
        huddleTask.value = "";
      }
    });

    const open = computed({
      get: () => showVirtualRoomModal.value,
      set: (v) => { showVirtualRoomModal.value = v; },
    });

    const teammates = computed(() =>
      (teamMembers.value || []).filter((m) => m.name && m.name !== currentUser.value)
    );

    const peopleOptions = computed(() => teammates.value.map((m) => ({ label: m.full_name || m.name, value: m.name })));
    const pickedPeople = computed(() =>
      peopleOptions.value.filter((o) => huddleTargets.value.includes(o.value)).map((o) => o.label).join(", ")
    );
    const lengths = computed(() => virtualRoom.value.preset_durations.map((m) => ({ label: `${m} min`, value: m })));

    const names = (list) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`);
    const invitedPeople = computed(() => {
      const h = pendingSentHuddle.value;
      return h ? names(h.target_names || [h.target_name]) : "";
    });
    // Whoever is in it, without the person reading: the one who asked and those who accepted
    const huddlePeople = computed(() => {
      const h = virtualRoom.value.active_huddle;
      if (!h) return "";
      const accepted = h.accepted_users || [];
      const others = [[h.initiator, h.initiator_name], ...(h.target_users || []).map((u, i) => [u, (h.target_names || [])[i] || u])];
      return names(others.filter(([u]) => u !== currentUser.value && (u === h.initiator || accepted.includes(u))).map(([, n]) => n));
    });
    const endsAt = computed(() => {
      const ms = Number(virtualRoom.value.active_huddle?.ends_at_ms);
      return ms ? new Date(ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
    });

    const canFloat = typeof window !== "undefined" && "documentPictureInPicture" in window;

    watch(open, (isOpen) => {
      virtualRoomError.value = "";
      if (!isOpen) return;
      roomForm.value = "";
      editing.value = null;
      activeMode.value = virtualRoom.value.active_huddle || pendingSentHuddle.value ? "huddle" : "schedule";
    });

    const startHuddle = async () => {
      if (huddleTargets.value.length === 0 || virtualRoomLoading.value) return;
      const sent = await sendHuddleInvite(
        huddleTargets.value,
        huddleDuration.value,
        huddleTopic.value,
        huddleProject.value,
        huddleTask.value,
        huddleMeetUrl.value,
      );
      // Refused: everything stays as it was filled in
      if (!sent) return;
      huddleTargets.value = [];
      huddleTopic.value = "";
      huddleProject.value = "";
      huddleTask.value = "";
      huddleMeetUrl.value = "";
    };

    return {
      TAB, INDICATOR, COUNT, tabTone, countTone,
      activeMode, tablistRef, modeTabs, pickTab, onTabKeydown, hasFooter, payrollClosedThrough, handleSchedule,
      isDarkMode, previewMeetLink, rsvpMeet, joinMeet, leaveMeet, cancelMeet, crossFileMeetSession,
      roomForm, refusalRef, currentUser, editing, editingNow, stopEditing, saveEdit, stepBack,
      DISABLED_SOLID,
      focusListSearch,
      projects,
      tasks,
      virtualRoom,
      pendingSentHuddle,
      virtualRoomLoading,
      virtualRoomError,
      huddleRemainingSeconds,
      huddlePhase,
      formatCountdown,
      sendHuddleInvite,
      extendHuddle,
      endHuddle,
      openHuddlePiP,
      open,
      teammates,
      peopleOptions,
      pickedPeople,
      lengths,
      invitedPeople,
      huddlePeople,
      endsAt,
      canFloat,
      huddleTargets,
      huddleDuration,
      huddleTopic,
      huddleProject,
      huddleTask,
      huddleMeetUrl,
      projectOptions,
      taskOptions,
      onSelectProject,
      onSelectTask,
      startHuddle,
    };
  },
};
</script>
