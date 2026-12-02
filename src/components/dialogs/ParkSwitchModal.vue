<template>
  <FDialog
    v-model="open"
    title="Park & Switch to Urgent Task"
    subtitle="Your current session stays paused safely so you can resume or close it later."
    size="sm"
  >
    <template #header-icon>
      <FeatherIcon name="pause-circle" class="w-4 h-4" />
    </template>

    <form class="space-y-3" @submit.prevent="submit">
      <div>
        <label class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Urgent task title
        </label>
        <input
          v-model="urgentTitle"
          type="text"
          placeholder="e.g. Production hotfix / Client call"
          class="w-full rounded-lg border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
        />
      </div>

      <div>
        <label class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Project (optional)
        </label>
        <select
          v-model="urgentProject"
          class="w-full rounded-lg border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
        >
          <option value="">General Work</option>
          <option v-for="p in (projects || [])" :key="p.name" :value="p.name">
            {{ p.project_name || p.name }}
          </option>
        </select>
      </div>

      <div class="flex justify-end gap-2 pt-2">
        <Button variant="ghost" size="sm" label="Cancel" @click="open = false">Cancel</Button>
        <Button variant="solid" theme="blue" size="sm" type="submit" :loading="parkedBusy" label="Park and start urgent">
          Park &amp; Start Urgent
        </Button>
      </div>
    </form>
  </FDialog>
</template>

<script>
import { computed, ref, watch } from "vue";
import FDialog from "../common/FDialog.vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "ParkSwitchModal",
  components: { FDialog },
  setup() {
    const {
      isDarkMode,
      projects,
      showParkSwitchModal,
      parkedBusy,
      parkAndStartNew,
    } = useWorkstationContext([
      "isDarkMode",
      "projects",
      "showParkSwitchModal",
      "parkedBusy",
      "parkAndStartNew",
    ]);

    const urgentTitle = ref("");
    const urgentProject = ref("");

    const open = computed({
      get: () => showParkSwitchModal.value,
      set: (v) => { showParkSwitchModal.value = v; },
    });

    watch(open, (v) => {
      if (v) {
        urgentTitle.value = "";
        urgentProject.value = "";
      }
    });

    const submit = async () => {
      await parkAndStartNew({
        title: urgentTitle.value.trim() || "Urgent Task",
        project: urgentProject.value,
      });
    };

    return {
      isDarkMode,
      projects,
      showParkSwitchModal,
      parkedBusy,
      open,
      urgentTitle,
      urgentProject,
      submit,
    };
  },
};
</script>
