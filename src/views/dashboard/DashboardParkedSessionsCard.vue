<template>
  <section
    v-if="parkedSessions.length > 0"
    class="rounded-2xl border p-4 space-y-3"
    :class="isDarkMode ? 'bg-[#1E1F22] border-amber-500/40' : 'bg-amber-50/40 border-amber-200'"
    aria-label="Parked Sessions"
  >
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-2">
        <FeatherIcon name="pause-circle" class="w-4 h-4 text-amber-600 dark:text-amber-400" />
        <h3 class="text-sm font-semibold" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
          Parked Sessions ({{ parkedSessions.length }})
        </h3>
      </div>
      <span class="text-xs" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
        Paused — fill details &amp; close without overlap
      </span>
    </div>

    <div class="space-y-2">
      <div
        v-for="item in parkedSessions"
        :key="item.park_id"
        class="rounded-xl border p-3 flex items-center justify-between gap-3 flex-wrap"
        :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-white border-gray-200'"
      >
        <div class="min-w-0">
          <p class="text-sm font-medium truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
            {{ item.title }}
          </p>
          <p class="text-xs font-mono" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
            {{ item.session_date }} · {{ String(item.from_time || '').slice(0, 5) }} – {{ String(item.parked_to_time || '').slice(0, 5) }}
            ({{ Math.max(1, Math.round((item.elapsed_seconds || 0) / 60)) }}m paused)
          </p>
        </div>

        <div class="flex items-center gap-1.5 shrink-0">
          <Button
            variant="solid"
            theme="green"
            size="sm"
            :disabled="parkedBusy"
            label="Fill details and close"
            @click="openCloseModal(item)"
          >
            Fill Details &amp; Close
          </Button>
          <Button
            v-if="confirmDiscardId !== item.park_id"
            variant="ghost"
            size="sm"
            icon="trash-2"
            :disabled="parkedBusy"
            label="Discard parked session"
            @click="confirmDiscardId = item.park_id"
          />
          <div v-else class="flex items-center gap-1">
            <Button
              variant="subtle"
              theme="red"
              size="sm"
              class="!text-red-700 dark:!text-red-300"
              :disabled="parkedBusy"
              label="Confirm discard"
              @click="confirmDiscard(item.park_id)"
            >
              Discard?
            </Button>
            <Button
              variant="ghost"
              size="sm"
              label="Keep"
              @click="confirmDiscardId = null"
            >
              Keep
            </Button>
          </div>
        </div>
      </div>
    </div>

    <!-- SessionBox-Style 2-Column Edit & Close Modal -->
    <FDialog
      v-model="modalOpen"
      title="Close Parked Session"
      subtitle="Fill in what you finished and confirm the non-overlapping time slot."
      size="lg"
    >
      <template #header-icon>
        <FeatherIcon name="clock" class="w-4 h-4" />
      </template>

      <form class="grid grid-cols-1 lg:grid-cols-12 gap-5" @submit.prevent="submitClose">
        <!-- Right on desktop, first on mobile: Clock & Project/Activity (matching SessionBox) -->
        <div class="lg:col-span-5 lg:order-2 flex flex-col gap-3">
          <div
            class="rounded-2xl px-4 py-4 border space-y-3 bg-gradient-to-br from-blue-50 via-white to-blue-50 border-blue-100 dark:from-blue-950/40 dark:via-[#1E1F22] dark:to-blue-950/30 dark:border-blue-900/40"
          >
            <div class="flex items-center justify-between gap-2 flex-wrap">
              <div class="font-mono text-2xl font-semibold tracking-tight tabular-nums" :class="isDarkMode ? 'text-white' : 'text-gray-900'">
                {{ computedDurationLabel }}
              </div>
              <div class="flex items-center gap-1.5">
                <Button variant="ghost" size="sm" label="Cancel" @click="modalOpen = false">Cancel</Button>
                <Button variant="solid" theme="blue" size="sm" type="submit" :loading="parkedBusy" label="Save and close">
                  Save &amp; Close
                </Button>
              </div>
            </div>

            <div class="grid grid-cols-1 gap-2">
              <div>
                <label for="ps-close-date" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Worked on</label>
                <input
                  id="ps-close-date"
                  v-model="closeForm.session_date"
                  type="date"
                  class="w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                  :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
                />
              </div>
              <div class="grid grid-cols-2 gap-2">
                <div>
                  <label for="ps-close-from" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">From</label>
                  <input
                    id="ps-close-from"
                    v-model="closeForm.from_time"
                    type="time"
                    step="60"
                    class="w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                    :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
                  />
                </div>
                <div>
                  <label for="ps-close-to" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">To</label>
                  <input
                    id="ps-close-to"
                    v-model="closeForm.to_time"
                    type="time"
                    step="60"
                    class="w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                    :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
                  />
                </div>
              </div>
            </div>

            <p v-if="closeError" class="text-xs text-red-700 dark:text-red-300" role="alert">
              {{ closeError }}
            </p>
          </div>

          <div class="grid grid-cols-2 gap-2">
            <div>
              <label for="ps-close-project" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Project</label>
              <select
                id="ps-close-project"
                v-model="closeForm.project"
                class="w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
              >
                <option value="">General Work</option>
                <option v-for="p in (projects || [])" :key="p.name" :value="p.name">
                  {{ p.project_name || p.name }}
                </option>
              </select>
            </div>
            <div>
              <label for="ps-close-nature" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Activity</label>
              <select
                id="ps-close-nature"
                v-model="closeForm.task_nature"
                class="w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
              >
                <option value="Work">Work</option>
                <option value="Meeting">Meeting</option>
                <option value="Break">Break</option>
              </select>
            </div>
          </div>
        </div>

        <!-- Left on desktop: Session Log / Notes -->
        <div class="lg:col-span-7 lg:order-1 flex flex-col gap-2">
          <label for="ps-close-notes" class="text-xs font-semibold" :class="isDarkMode ? 'text-gray-200' : 'text-gray-800'">
            Log · What did you finish?
          </label>
          <textarea
            id="ps-close-notes"
            v-model="closeForm.notes"
            rows="6"
            placeholder="Describe what you worked on before parking..."
            class="w-full flex-1 rounded-2xl border p-3.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            :class="isDarkMode ? 'bg-[#18191C] border-gray-800 text-white' : 'bg-gray-50 border-gray-200 text-gray-900'"
          ></textarea>
        </div>
      </form>
    </FDialog>
  </section>
</template>

<script>
import { computed, reactive, ref } from "vue";
import FDialog from "../../components/common/FDialog.vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "DashboardParkedSessionsCard",
  components: { FDialog },
  setup() {
    const {
      isDarkMode,
      projects,
      parkedSessions,
      parkedBusy,
      closeParkedSession,
      discardParkedSession,
    } = useWorkstationContext([
      "isDarkMode",
      "projects",
      "parkedSessions",
      "parkedBusy",
      "closeParkedSession",
      "discardParkedSession",
    ]);

    const closingId = ref(null);
    const confirmDiscardId = ref(null);
    const closeError = ref("");
    const closeForm = reactive({
      notes: "",
      project: "",
      task_nature: "Work",
      session_date: "",
      from_time: "",
      to_time: "",
    });

    const modalOpen = computed({
      get: () => !!closingId.value,
      set: (v) => { if (!v) closingId.value = null; },
    });

    const computedDurationLabel = computed(() => {
      if (!closeForm.from_time || !closeForm.to_time) return "00:00:00";
      const [fh, fm] = closeForm.from_time.split(":").map(Number);
      const [th, tm] = closeForm.to_time.split(":").map(Number);
      if (![fh, fm, th, tm].every(Number.isFinite)) return "00:00:00";
      let mins = (th * 60 + tm) - (fh * 60 + fm);
      if (mins <= 0) mins += 24 * 60;
      const h = Math.floor(mins / 60);
      const m = mins % 60;
      return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:00`;
    });

    const confirmDiscard = async (parkId) => {
      confirmDiscardId.value = null;
      await discardParkedSession(parkId);
    };

    const openCloseModal = (item) => {
      closingId.value = item.park_id;
      closeError.value = "";
      closeForm.notes = item.title || "";
      closeForm.project = item.project || "";
      closeForm.task_nature = item.task_nature || "Work";
      closeForm.session_date = item.session_date || "";
      closeForm.from_time = String(item.from_time || "09:00:00").slice(0, 5);
      closeForm.to_time = String(item.parked_to_time || "10:00:00").slice(0, 5);
    };

    const submitClose = async () => {
      if (!closingId.value) return;
      closeError.value = "";
      const res = await closeParkedSession(closingId.value, {
        notes: closeForm.notes,
        project: closeForm.project,
        task_nature: closeForm.task_nature,
        session_date: closeForm.session_date,
        from_time: closeForm.from_time,
        to_time: closeForm.to_time,
      });
      if (res.ok) {
        closingId.value = null;
      } else {
        closeError.value = res.error || "Overlapping session detected.";
      }
    };

    return {
      isDarkMode,
      projects,
      parkedSessions,
      parkedBusy,
      closeParkedSession,
      discardParkedSession,
      closingId,
      confirmDiscardId,
      confirmDiscard,
      modalOpen,
      closeError,
      closeForm,
      computedDurationLabel,
      openCloseModal,
      submitClose,
    };
  },
};
</script>
