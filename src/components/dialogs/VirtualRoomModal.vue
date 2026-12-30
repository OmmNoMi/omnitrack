<template>
  <FDialog
    v-model="open"
    :title="virtualRoom.room_name || 'Co-Work Room'"
    size="md"
    :esc-back="editing"
    @back="closeEdit"
  >
    <!-- One thing at a time: the running huddle, the invite that is waiting, or a new one.
         The room itself is a single row under it. -->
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
        <label for="vr-huddle-meet-url" class="block mb-1 text-sm font-medium text-ink-gray-8">Google Meet link for this huddle</label>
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

    <p v-if="virtualRoomError" role="alert" class="text-sm text-ink-red-4">{{ virtualRoomError }}</p>

    <!-- The room: who is in it, and the way in -->
    <form v-if="editing" novalidate class="border-t border-outline-gray-1 pt-4 space-y-4" aria-label="Room settings" @submit.prevent="saveEdit">
      <div>
        <label for="vr-room-name" class="block mb-1 text-sm font-medium text-ink-gray-8">Room name</label>
        <TextInput id="vr-room-name" v-model="draftName" variant="outline" size="md" placeholder="Co-Work Room" autocomplete="off" />
      </div>
      <div>
        <label for="vr-meet-url" class="block mb-1 text-sm font-medium text-ink-gray-8">Google Meet link for the room</label>
        <TextInput id="vr-meet-url" v-model="draftUrl" type="url" variant="outline" size="md" placeholder="https://meet.google.com/xxx-xxxx-xxx" />
      </div>
      <div class="flex justify-end gap-2">
        <Button variant="ghost" label="Cancel" @click="closeEdit" />
        <Button variant="subtle" type="submit" label="Save room" :loading="virtualRoomLoading" />
      </div>
    </form>
    <div v-else class="border-t border-outline-gray-1 pt-4 flex items-center justify-between gap-3">
      <p class="min-w-0 text-sm text-ink-gray-7 break-words">{{ roomLine }}</p>
      <div class="flex items-center gap-1 shrink-0">
        <Button v-if="virtualRoom.can_edit && virtualRoom.room_url" id="vr-edit-room" variant="ghost" icon="edit-2" label="Edit room" tooltip="Edit room" @click="openEdit" />
        <Button v-else-if="virtualRoom.can_edit" id="vr-edit-room" variant="subtle" label="Add Meet link" @click="openEdit" />
        <Button v-if="virtualRoom.is_in_room" variant="ghost" label="Leave" @click="leaveVirtualRoom" />
        <Button v-if="virtualRoom.room_url" variant="subtle" icon-left="video" :label="virtualRoom.is_in_room ? 'Open Meet' : 'Join'" @click="joinVirtualRoom(true)" />
      </div>
    </div>

    <template v-if="!editing && (virtualRoom.active_huddle || pendingSentHuddle || teammates.length)" #actions>
      <div v-if="virtualRoom.active_huddle" class="flex items-center justify-end gap-2 w-full">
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
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";
import { focusListSearch } from "../../utils/popover.js";
import { DISABLED_SOLID } from "../../utils/sessionFrame.js";

export default {
  name: "VirtualRoomModal",
  components: { ChoiceChips, FDialog },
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
      saveVirtualRoomSettings,
      joinVirtualRoom,
      leaveVirtualRoom,
      sendHuddleInvite,
      extendHuddle,
      endHuddle,
      openHuddlePiP,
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
      "saveVirtualRoomSettings",
      "joinVirtualRoom",
      "leaveVirtualRoom",
      "sendHuddleInvite",
      "extendHuddle",
      "endHuddle",
      "openHuddlePiP",
    ]);

    const editing = ref(false);
    const draftName = ref("");
    const draftUrl = ref("");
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
    const lengths = [15, 30, 45].map((m) => ({ label: `${m} min`, value: m }));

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

    const roomLine = computed(() => {
      const { participants, is_in_room: inRoom, room_url: url, can_edit: canEdit } = virtualRoom.value;
      const others = participants.filter((p) => p.user !== currentUser.value).map((p) => p.full_name);
      if (others.length) {
        if (inRoom) return `In the room: you, ${others.join(", ")}`;
        return `In the room: ${others.join(", ")}`;
      }
      if (inRoom) return "You are the only one in the room.";
      if (url) return "No one is in the room.";
      return canEdit ? "The room has no Meet link yet." : "The room has no Meet link yet. Ask a manager to add one.";
    });
    const canFloat = typeof window !== "undefined" && "documentPictureInPicture" in window;

    watch(open, (isOpen) => {
      virtualRoomError.value = "";
      if (isOpen) editing.value = false;
    });

    // The form takes the place of its button, so focus moves into it and back out
    const openEdit = async () => {
      draftName.value = virtualRoom.value.room_name || "Co-Work Room";
      draftUrl.value = virtualRoom.value.room_url || "";
      virtualRoomError.value = "";
      editing.value = true;
      await nextTick();
      document.getElementById("vr-meet-url")?.focus();
    };
    const closeEdit = async () => {
      virtualRoomError.value = "";
      editing.value = false;
      await nextTick();
      document.getElementById("vr-edit-room")?.focus();
    };
    const saveEdit = async () => {
      if (await saveVirtualRoomSettings(draftName.value, draftUrl.value)) await closeEdit();
    };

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
      DISABLED_SOLID,
      focusListSearch,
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
      saveVirtualRoomSettings,
      joinVirtualRoom,
      leaveVirtualRoom,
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
      roomLine,
      canFloat,
      openEdit,
      closeEdit,
      editing,
      draftName,
      draftUrl,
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
      filteredTasks,
      saveEdit,
      startHuddle,
    };
  },
};
</script>
