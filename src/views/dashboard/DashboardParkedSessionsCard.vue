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
        Pending wrap-up — fill details &amp; close without overlap
      </span>
    </div>

    <div class="space-y-2">
      <div
        v-for="item in parkedSessions"
        :key="item.park_id"
        class="rounded-xl border p-3 space-y-2.5"
        :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-white border-gray-200'"
      >
        <div class="flex items-center justify-between gap-3 flex-wrap">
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
              @click="openCloseEditor(item)"
            >
              Fill Details &amp; Close
            </Button>
            <Button
              variant="ghost"
              size="sm"
              icon="trash-2"
              :disabled="parkedBusy"
              label="Discard parked session"
              @click="discardParkedSession(item.park_id)"
            />
          </div>
        </div>

        <!-- Inline Details & Zero-Overlap Time Editor -->
        <form
          v-if="closingId === item.park_id"
          class="pt-2 border-t space-y-2"
          :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'"
          @submit.prevent="submitClose(item)"
        >
          <textarea
            v-model="closeForm.notes"
            rows="2"
            placeholder="What got done in this session?"
            class="w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
            :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
          ></textarea>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              v-model="closeForm.session_date"
              type="date"
              class="rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
              :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
            />
            <input
              v-model="closeForm.from_time"
              type="time"
              step="60"
              class="rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
              :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
            />
            <input
              v-model="closeForm.to_time"
              type="time"
              step="60"
              class="rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
              :class="isDarkMode ? 'bg-[#121212] border-gray-700 text-white' : 'bg-white border-gray-300 text-gray-900'"
            />
          </div>
          <p v-if="closeError" class="text-xs text-red-700 dark:text-red-300" role="alert">
            {{ closeError }}
          </p>
          <div class="flex justify-end gap-2">
            <Button variant="ghost" size="sm" label="Cancel" @click="closingId = null">Cancel</Button>
            <Button variant="solid" theme="green" size="sm" type="submit" :loading="parkedBusy" label="Save session">
              Save Session
            </Button>
          </div>
        </form>
      </div>
    </div>
  </section>
</template>

<script>
import { reactive, ref } from "vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "DashboardParkedSessionsCard",
  setup() {
    const {
      isDarkMode,
      parkedSessions,
      parkedBusy,
      closeParkedSession,
      discardParkedSession,
    } = useWorkstationContext([
      "isDarkMode",
      "parkedSessions",
      "parkedBusy",
      "closeParkedSession",
      "discardParkedSession",
    ]);

    const closingId = ref(null);
    const closeError = ref("");
    const closeForm = reactive({
      notes: "",
      session_date: "",
      from_time: "",
      to_time: "",
    });

    const openCloseEditor = (item) => {
      closingId.value = item.park_id;
      closeError.value = "";
      closeForm.notes = item.title || "";
      closeForm.session_date = item.session_date || "";
      closeForm.from_time = String(item.from_time || "09:00:00").slice(0, 5);
      closeForm.to_time = String(item.parked_to_time || "10:00:00").slice(0, 5);
    };

    const submitClose = async (item) => {
      closeError.value = "";
      const res = await closeParkedSession(item.park_id, {
        notes: closeForm.notes,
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
      parkedSessions,
      parkedBusy,
      closeParkedSession,
      discardParkedSession,
      closingId,
      closeError,
      closeForm,
      openCloseEditor,
      submitClose,
    };
  },
};
</script>
