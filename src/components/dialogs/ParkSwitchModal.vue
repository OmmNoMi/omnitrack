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
        <label for="ps-urgent-title" class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Urgent task title
        </label>
        <TextInput
          id="ps-urgent-title"
          v-model="urgentTitle"
          type="text"
          variant="outline"
          size="sm"
          placeholder="e.g. Production hotfix / Client call"
        />
      </div>

      <div>
        <label for="ps-urgent-project" class="block text-xs font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Project (optional)
        </label>
        <Combobox
          id="ps-urgent-project"
          open-on-click
          variant="outline"
          size="sm"
          :model-value="urgentProject"
          :options="projectOptions"
          placeholder="General Work"
          @update:model-value="onSelectProject"
        />
      </div>

      <p v-if="parkError" class="text-xs text-red-700 dark:text-red-200" role="alert">
        {{ parkError }}
      </p>

      <div class="flex justify-end gap-2 pt-2">
        <Button variant="ghost" size="sm" label="Cancel" @click="open = false">Cancel</Button>
        <Button variant="solid" theme="blue" size="sm" class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white" type="submit" :loading="parkedBusy" label="Park and start urgent">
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
    const parkError = ref("");

    const projectOptions = computed(() => [
      { label: "General Work", value: "" },
      ...(projects.value || []).map((p) => ({ label: p.project_name || p.name, value: p.name })),
    ]);

    const onSelectProject = (val) => {
      urgentProject.value = val && typeof val === "object" ? (val.value || "") : (val || "");
    };

    const open = computed({
      get: () => showParkSwitchModal.value,
      set: (v) => { showParkSwitchModal.value = v; },
    });

    watch(open, (v) => {
      if (v) {
        urgentTitle.value = "";
        urgentProject.value = "";
        parkError.value = "";
      }
    });

    const submit = async () => {
      parkError.value = "";
      const res = await parkAndStartNew({
        title: urgentTitle.value.trim() || "Urgent Task",
        project: urgentProject.value,
      });
      if (res && res.ok === false) {
        parkError.value = res.error || "Could not park session.";
      }
    };

    return {
      isDarkMode,
      projects,
      showParkSwitchModal,
      parkedBusy,
      open,
      urgentTitle,
      urgentProject,
      projectOptions,
      onSelectProject,
      parkError,
      submit,
    };
  },
};
</script>
