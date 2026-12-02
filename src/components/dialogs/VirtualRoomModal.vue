<template>
  <FDialog
    v-model="open"
    :title="virtualRoom.room_name || 'OmmNoMi Co-Work Room'"
    subtitle="Stay connected with the team — drop in anytime or start a timed huddle."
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
              {{ virtualRoom.room_url ? 'Google Meet ready' : 'No Meet link set yet' }}
            </span>
          </div>

          <div class="flex items-center gap-1.5 shrink-0">
            <Button
              v-if="virtualRoom.can_edit"
              variant="ghost"
              size="sm"
              icon="edit-2"
              :label="editing ? 'Cancel edit' : 'Edit link'"
              @click="toggleEdit"
            />
            <Button
              v-if="virtualRoom.is_in_room"
              variant="subtle"
              theme="red"
              size="sm"
              icon-left="log-out"
              label="Leave room"
              @click="leaveVirtualRoom"
            >
              Leave
            </Button>
            <Button
              variant="solid"
              theme="blue"
              size="sm"
              icon-left="video"
              :disabled="!virtualRoom.room_url && !virtualRoom.is_in_room"
              :label="virtualRoom.is_in_room ? 'Open Meet' : 'Join Room'"
              @click="joinVirtualRoom(true)"
            >
              {{ virtualRoom.is_in_room ? 'Open Meet' : 'Join Room' }}
            </Button>
          </div>
        </div>

        <!-- Admin Inline URL Editor -->
        <form v-if="editing" class="space-y-2.5 pt-2 border-t" :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'" @submit.prevent="saveEdit">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Room name</label>
              <input
                v-model="draftName"
                type="text"
                placeholder="OmmNoMi Co-Work Room"
                class="w-full rounded-lg border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
              />
            </div>
            <div>
              <label class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Google Meet URL</label>
              <input
                v-model="draftUrl"
                type="url"
                placeholder="https://meet.google.com/xxx-xxxx-xxx"
                class="w-full rounded-lg border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
              />
            </div>
          </div>
          <div class="flex justify-end gap-2">
            <Button variant="ghost" size="sm" label="Cancel" @click="editing = false">Cancel</Button>
            <Button variant="solid" theme="blue" size="sm" type="submit" :loading="virtualRoomLoading" label="Save link">Save</Button>
          </div>
        </form>
      </div>

      <!-- Discord-style "In the Room" list -->
      <div class="space-y-2">
        <div class="flex items-center justify-between">
          <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-400' : 'text-gray-500'">
            In the Room ({{ virtualRoom.participants.length }})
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
          Room is quiet right now — click <strong>Join Room</strong> to hop in.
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
          <Button variant="subtle" theme="blue" size="sm" label="+10m Extend" @click="extendHuddle(10)">
            +10m Extend
          </Button>
          <Button variant="solid" theme="green" size="sm" label="Save & Exit" @click="endHuddle(true)">
            Save &amp; Exit
          </Button>
        </div>
      </div>

      <!-- Tap for Timed Huddle (15m / 30m) — Multi-Person Invite + Project & Task -->
      <div
        v-else
        class="rounded-xl p-3.5 border space-y-2.5"
        :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-gray-50 border-gray-200'"
      >
        <div class="flex items-center justify-between">
          <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-400' : 'text-gray-500'">
            Timed Meeting / Huddle (Auto-Logs Everyone Who Accepts)
          </h4>
        </div>

        <!-- Selected teammate chips -->
        <div v-if="huddleTargets.length > 0" class="flex flex-wrap gap-1.5">
          <span
            v-for="uid in huddleTargets"
            :key="uid"
            class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-blue-500/15 text-blue-700 dark:text-blue-300"
          >
            <span>{{ teammateLabel(uid) }}</span>
            <button
              type="button"
              class="hover:text-red-500 font-bold leading-none"
              aria-label="Remove person"
              @click="removeTarget(uid)"
            >
              ×
            </button>
          </span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <select
            v-model="pendingPick"
            :disabled="teammates.length === 0"
            class="rounded-lg border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-60"
            :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
            @change="addPickedTarget"
          >
            <option value="">{{ teammates.length > 0 ? '+ Add person...' : 'No other teammates on site' }}</option>
            <option
              v-for="m in availableTeammates"
              :key="m.name"
              :value="m.name"
            >
              {{ m.full_name || m.name }}
            </option>
          </select>

          <input
            v-model="huddleTopic"
            type="text"
            placeholder="Meeting name / topic"
            class="rounded-lg border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
          />

          <select
            v-model="huddleProject"
            class="rounded-lg border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
          >
            <option value="">Project (optional)</option>
            <option v-for="p in (projects || [])" :key="p.name" :value="p.name">
              {{ p.project_name || p.name }}
            </option>
          </select>

          <select
            v-model="huddleTask"
            class="rounded-lg border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
          >
            <option value="">Task (optional)</option>
            <option v-for="t in filteredTasks" :key="t.name" :value="t.name">
              {{ t.subject || t.name }}
            </option>
          </select>
        </div>

        <div class="flex items-center justify-between gap-2 flex-wrap pt-1">
          <div class="flex items-center gap-1">
            <button
              v-for="mins in [15, 30, 45]"
              :key="mins"
              type="button"
              class="px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors"
              :class="huddleDuration === mins
                ? 'bg-blue-600 text-white border-blue-600'
                : (isDarkMode ? 'bg-[#121212] border-gray-700 text-gray-300' : 'bg-white border-gray-300 text-gray-700')"
              @click="huddleDuration = mins"
            >
              {{ mins }}m
            </button>
          </div>
          <Button
            variant="solid"
            theme="blue"
            size="sm"
            icon-left="zap"
            :disabled="huddleTargets.length === 0"
            :loading="virtualRoomLoading"
            label="Save and invite"
            @click="startHuddle"
          >
            Save &amp; Invite ({{ huddleTargets.length }}) · {{ huddleDuration }}m
          </Button>
        </div>

        <p v-if="teammates.length === 0" class="text-[11px]" :class="isDarkMode ? 'text-gray-400' : 'text-gray-500'">
          Tip: Add another Employee / OmniTrack User in Desk to select &amp; invite them here.
        </p>
      </div>
    </div>
  </FDialog>
</template>

<script>
import { computed, ref, watch } from "vue";
import FDialog from "../common/FDialog.vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "VirtualRoomModal",
  components: { FDialog },
  setup() {
    const ctx = useWorkstationContext([
      "currentUser",
      "isDarkMode",
      "teamMembers",
      "projects",
      "tasks",
      "showVirtualRoomModal",
      "virtualRoom",
      "virtualRoomLoading",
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
    const pendingPick = ref("");
    const huddleTargets = ref([]);
    const huddleDuration = ref(15);
    const huddleTopic = ref("");
    const huddleProject = ref("");
    const huddleTask = ref("");

    const filteredTasks = computed(() => {
      const list = ctx.tasks.value || [];
      if (!huddleProject.value) return list;
      return list.filter((t) => t.project === huddleProject.value);
    });

    watch(huddleProject, () => {
      if (huddleTask.value && !filteredTasks.value.some((t) => t.name === huddleTask.value)) {
        huddleTask.value = "";
      }
    });

    const open = computed({
      get: () => ctx.showVirtualRoomModal.value,
      set: (v) => { ctx.showVirtualRoomModal.value = v; },
    });

    const teammates = computed(() =>
      (ctx.teamMembers.value || []).filter((m) => m.name && m.name !== ctx.currentUser.value)
    );

    const availableTeammates = computed(() =>
      teammates.value.filter((m) => !huddleTargets.value.includes(m.name))
    );

    const teammateLabel = (uid) => {
      const m = teammates.value.find((t) => t.name === uid);
      return m ? (m.full_name || m.name) : uid;
    };

    const addPickedTarget = () => {
      if (pendingPick.value && !huddleTargets.value.includes(pendingPick.value)) {
        huddleTargets.value.push(pendingPick.value);
      }
      pendingPick.value = "";
    };

    const removeTarget = (uid) => {
      huddleTargets.value = huddleTargets.value.filter((u) => u !== uid);
    };

    watch(open, (isOpen) => {
      if (isOpen) {
        editing.value = false;
        draftName.value = ctx.virtualRoom.value.room_name || "OmmNoMi Co-Work Room";
        draftUrl.value = ctx.virtualRoom.value.room_url || "";
      }
    });

    const toggleEdit = () => {
      editing.value = !editing.value;
      if (editing.value) {
        draftName.value = ctx.virtualRoom.value.room_name || "OmmNoMi Co-Work Room";
        draftUrl.value = ctx.virtualRoom.value.room_url || "";
      }
    };

    const saveEdit = async () => {
      const ok = await ctx.saveVirtualRoomSettings(draftName.value, draftUrl.value);
      if (ok) editing.value = false;
    };

    const startHuddle = async () => {
      if (huddleTargets.value.length === 0) return;
      await ctx.sendHuddleInvite(
        huddleTargets.value,
        huddleDuration.value,
        huddleTopic.value,
        huddleProject.value,
        huddleTask.value,
      );
      huddleTargets.value = [];
      huddleTopic.value = "";
      huddleProject.value = "";
      huddleTask.value = "";
    };

    return {
      ...ctx,
      open,
      teammates,
      availableTeammates,
      teammateLabel,
      addPickedTarget,
      removeTarget,
      editing,
      draftName,
      draftUrl,
      pendingPick,
      huddleTargets,
      huddleDuration,
      huddleTopic,
      huddleProject,
      huddleTask,
      filteredTasks,
      toggleEdit,
      saveEdit,
      startHuddle,
    };
  },
};
</script>
