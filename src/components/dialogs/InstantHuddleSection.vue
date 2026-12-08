<template>
  <div
    class="rounded-xl p-3.5 border space-y-2.5"
    :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-gray-50 border-gray-200'"
  >
    <div class="flex items-center justify-between">
      <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
        Timed Meeting / Huddle (Auto-Logs Everyone Who Accepts)
      </h4>
    </div>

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
          class="!rounded-full !text-blue-700 dark:!text-blue-200"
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
        <TextInput id="vr-huddle-topic" v-model="huddleTopic" type="text" variant="outline" size="sm" placeholder="Meeting name / topic" />
      </div>
      <div>
        <label for="vr-huddle-project" class="sr-only">Project</label>
        <Combobox id="vr-huddle-project" open-on-click variant="outline" size="sm" :model-value="huddleProject" :options="projectOptions" placeholder="Project (optional)" @update:model-value="onSelectProject" />
      </div>
      <div>
        <label for="vr-huddle-task" class="sr-only">Task</label>
        <Combobox id="vr-huddle-task" open-on-click variant="outline" size="sm" :model-value="huddleTask" :options="taskOptions" placeholder="Task (optional)" @update:model-value="onSelectTask" />
      </div>
      <div class="sm:col-span-2">
        <label for="vr-huddle-meet-url" class="sr-only">Custom Google Meet URL</label>
        <TextInput
          id="vr-huddle-meet-url"
          v-model="huddleMeetUrl"
          type="url"
          variant="outline"
          size="sm"
          :placeholder="roomUrl ? 'Uses Room Meet URL (or paste custom link)' : 'Paste Google Meet URL (optional)'"
        />
      </div>
    </div>

    <p class="text-[11px] truncate" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
      Meet link: <span class="font-mono">{{ huddleMeetUrl || roomUrl || 'Not set yet — add Room Meet link above or paste one here' }}</span>
    </p>

    <div class="flex items-center justify-between gap-2 flex-wrap pt-1">
      <div class="flex items-center gap-1">
        <Button
          v-for="mins in presetDurations"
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
        @click="submitHuddle"
      >
        Save &amp; Invite ({{ huddleTargets.length }}) · {{ huddleDuration }}m
      </Button>
    </div>

    <p v-if="teammates.length === 0" class="text-[11px]" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
      Tip: Add another Employee / OmniTrack User in Desk to select &amp; invite them here.
    </p>
  </div>
</template>

<script>
import { computed, ref, watch } from "vue";

export default {
  name: "InstantHuddleSection",
  props: {
    isDarkMode: { type: Boolean, default: false },
    virtualRoomLoading: { type: Boolean, default: false },
    roomUrl: { type: String, default: "" },
    presetDurations: { type: Array, default: () => [15, 30, 45] },
    teammates: { type: Array, default: () => [] },
    projects: { type: Array, default: () => [] },
    tasks: { type: Array, default: () => [] },
  },
  emits: ["start-huddle"],
  setup(props, { emit }) {
    const huddleTargets = ref([]);
    const huddleDuration = ref(props.presetDurations[0] || 15);
    const huddleTopic = ref("");
    const huddleProject = ref("");
    const huddleTask = ref("");
    const huddleMeetUrl = ref("");

    const filteredTasks = computed(() =>
      huddleProject.value ? props.tasks.filter((t) => t.project === huddleProject.value) : props.tasks
    );
    const projectOptions = computed(() => [
      { label: "Project (optional)", value: "" },
      ...props.projects.map((p) => ({ label: p.project_name || p.name, value: p.name })),
    ]);
    const taskOptions = computed(() => [
      { label: "Task (optional)", value: "" },
      ...filteredTasks.value.map((t) => ({ label: t.subject || t.name, value: t.name })),
    ]);
    const availableHuddleOptions = computed(() =>
      props.teammates.filter((m) => !huddleTargets.value.includes(m.name)).map((m) => ({ label: m.full_name || m.name, value: m.name }))
    );
    const teammateName = (uid) => {
      const m = props.teammates.find((t) => t.name === uid);
      return m ? (m.full_name || m.name) : uid;
    };
    const unwrap = (v) => (v && typeof v === "object" ? (v.value || "") : (v || ""));
    const onSelectProject = (v) => { huddleProject.value = unwrap(v); };
    const onSelectTask = (v) => { huddleTask.value = unwrap(v); };
    const onPickHuddleTarget = (v) => {
      const uid = unwrap(v);
      if (uid && !huddleTargets.value.includes(uid)) huddleTargets.value = [...huddleTargets.value, uid];
    };
    const toggleTarget = (uid) => {
      huddleTargets.value = huddleTargets.value.includes(uid)
        ? huddleTargets.value.filter((u) => u !== uid)
        : [...huddleTargets.value, uid];
    };
    watch(huddleProject, () => {
      if (huddleTask.value && !filteredTasks.value.some((t) => t.name === huddleTask.value)) huddleTask.value = "";
    });

    const submitHuddle = () => {
      if (huddleTargets.value.length === 0) return;
      emit("start-huddle", {
        targets: [...huddleTargets.value],
        duration: huddleDuration.value,
        topic: huddleTopic.value,
        project: huddleProject.value,
        task: huddleTask.value,
        meetUrl: huddleMeetUrl.value,
      });
      huddleTargets.value = [];
      huddleTopic.value = "";
      huddleProject.value = "";
      huddleTask.value = "";
      huddleMeetUrl.value = "";
    };

    return {
      huddleTargets, huddleDuration, huddleTopic, huddleProject, huddleTask, huddleMeetUrl,
      projectOptions, taskOptions, availableHuddleOptions, teammateName,
      onSelectProject, onSelectTask, onPickHuddleTarget, toggleTarget, submitHuddle,
    };
  },
};
</script>
