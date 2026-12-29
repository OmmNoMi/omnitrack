<template>
  <div class="space-y-3">
    <!-- Schedule Meet Form -->
    <div
      v-if="mode === 'schedule'"
      class="rounded-xl p-3.5 border space-y-2.5"
      :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-gray-50 border-gray-200'"
    >
      <div class="flex items-center justify-between gap-2">
        <h4 class="text-xs font-semibold uppercase tracking-wider" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          Schedule a Team or Client Meet
        </h4>
        <span v-if="resolvedLink.provider" class="text-[11px] font-medium px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-800 dark:text-blue-200">
          {{ resolvedLink.provider }} · {{ resolvedLink.source_label }}
        </span>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <div class="sm:col-span-2">
          <label for="meet-title" class="sr-only">Meet title</label>
          <TextInput id="meet-title" v-model="form.title" type="text" variant="outline" size="sm" placeholder="Meet title (e.g. Sprint Sync)" />
        </div>
        <div>
          <label for="meet-date" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Date</label>
          <TextInput id="meet-date" v-model="form.work_date" type="date" variant="outline" size="sm" />
        </div>
        <div>
          <label for="meet-time" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Start time</label>
          <TextInput id="meet-time" v-model="form.start_time" type="time" variant="outline" size="sm" />
        </div>
        <div>
          <label for="meet-project" class="sr-only">Project</label>
          <Combobox id="meet-project" open-on-click variant="outline" size="sm" :model-value="form.project" :options="projectOptions" placeholder="Project (optional)" @update:model-value="onSelectProject" />
        </div>
        <div>
          <label for="meet-task" class="sr-only">Task</label>
          <Combobox id="meet-task" open-on-click variant="outline" size="sm" :model-value="form.task" :options="taskOptions" placeholder="Task (optional)" @update:model-value="onSelectTask" />
        </div>
        <div>
          <label for="meet-tz" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Timezone</label>
          <Combobox id="meet-tz" open-on-click variant="outline" size="sm" :model-value="form.timezone" :options="timezoneOptions" placeholder="Timezone" @update:model-value="onSelectTimezone" />
        </div>
        <div>
          <label for="meet-recur" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Repeat</label>
          <Combobox id="meet-recur" open-on-click variant="outline" size="sm" :model-value="form.recurrence" :options="recurrenceOptions" placeholder="Repeat" @update:model-value="onSelectRecurrence" />
        </div>
        <div v-if="form.recurrence !== 'None'" class="sm:col-span-2">
          <label for="meet-until" class="block text-[11px] font-medium mb-1" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Repeat until</label>
          <TextInput id="meet-until" v-model="form.recurrence_until" type="date" variant="outline" size="sm" />
        </div>
        <div class="sm:col-span-2">
          <label for="meet-url" class="sr-only">Custom Meet URL</label>
          <TextInput id="meet-url" v-model="form.custom_url" type="url" variant="outline" size="sm" placeholder="Custom Meet URL (leave blank to auto-resolve)" />
        </div>
        <div class="sm:col-span-2">
          <label for="meet-dial" class="sr-only">Dial-in or passcode</label>
          <TextInput id="meet-dial" v-model="form.custom_dial_in" type="text" variant="outline" size="sm" placeholder="Dial-in / passcode (optional)" />
        </div>
        <div class="sm:col-span-2">
          <label for="meet-ext" class="sr-only">External contact emails</label>
          <TextInput id="meet-ext" v-model="form.external_contacts" type="text" variant="outline" size="sm" placeholder="External client emails (comma-separated, optional)" />
        </div>
        <div class="sm:col-span-2">
          <label for="meet-agenda" class="sr-only">Agenda</label>
          <Textarea id="meet-agenda" v-model="form.agenda" variant="outline" size="sm" :rows="2" placeholder="Agenda / notes for participants (optional)" />
        </div>
      </div>

      <!-- Teammates Searchable Dropdown + Selected Pills -->
      <div v-if="teammates.length > 0" class="space-y-1.5">
        <label for="meet-attendee-pick" class="block text-[11px] font-medium" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">Add teammates</label>
        <Combobox
          id="meet-attendee-pick"
          aria-label="Add teammates"
          open-on-click
          variant="outline"
          size="sm"
          :model-value="''"
          :options="availableAttendeeOptions"
          placeholder="Search & add teammate..."
          @update:model-value="onPickAttendee"
        />
        <div v-if="form.attendees.length > 0" class="flex flex-wrap gap-1.5 pt-0.5">
          <Button
            v-for="uid in form.attendees"
            :key="uid"
            variant="subtle"
            theme="blue"
            size="sm"
            class="!rounded-full !text-blue-700 dark:!text-blue-200"
            icon-right="x"
            :label="`Remove ${teammateName(uid)}`"
            @click="toggleAttendee(uid)"
          >
            {{ teammateName(uid) }}
          </Button>
        </div>
      </div>

      <p class="text-[11px] truncate" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
        Resolved link ({{ resolvedLink.source_label }}):
        <span class="font-mono">{{ resolvedLink.url || 'No link set yet — paste a URL or configure Workspace/Project/Personal line' }}</span>
      </p>

      <p v-if="scheduleRefusal" role="alert" class="text-xs font-medium text-red-700 dark:text-red-300">
        {{ scheduleRefusal }}
      </p>

      <div class="flex items-center justify-between gap-2 flex-wrap pt-1">
        <div class="flex items-center gap-1">
          <Button
            v-for="mins in presetDurations"
            :key="mins"
            :variant="form.duration_mins === mins ? 'solid' : 'outline'"
            :theme="form.duration_mins === mins ? 'blue' : 'gray'"
            size="sm"
            :class="form.duration_mins === mins ? 'enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white' : ''"
            :aria-pressed="form.duration_mins === mins"
            :label="`${mins} minutes`"
            @click="form.duration_mins = mins"
          >
            {{ mins }}m
          </Button>
        </div>
        <Button
          variant="solid"
          theme="blue"
          size="sm"
          class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
          icon-left="calendar"
          :disabled="!form.title.trim() || !form.work_date || !form.start_time || Boolean(scheduleRefusal)"
          :loading="virtualRoomLoading"
          label="Schedule Meet"
          @click="submitSchedule"
        >
          Schedule Meet
        </Button>
      </div>
    </div>

    <!-- Upcoming Meets List (RSVP + Join + Cross-File) -->
    <div v-if="mode === 'upcoming'" class="space-y-2.5">
      <div v-if="upcomingMeets.length === 0" class="rounded-xl p-4 border text-center text-xs" :class="isDarkMode ? 'bg-[#18191C] border-gray-800 text-gray-300' : 'bg-gray-50 border-gray-200 text-gray-700'">
        No upcoming scheduled Meets. Switch to <strong>Schedule</strong> to book one.
      </div>
      <div
        v-for="m in [...upcomingMeets, ...endedMeets]"
        :key="m.name"
        class="rounded-xl p-3 border space-y-2"
        :class="isDarkMode ? 'bg-[#18191C] border-gray-800' : 'bg-gray-50 border-gray-200'"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <p class="text-sm font-semibold truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
              {{ m.title || m.work_item_label }}
            </p>
            <p class="text-[11px]" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
              {{ m.work_date }} · {{ (m.start_time || '').slice(0, 5) }} - {{ (m.end_time || '').slice(0, 5) }}
              <span v-if="m.meet_timezone">({{ m.meet_timezone }})</span>
              <span v-if="m.meet_url_source"> · {{ m.meet_url_source }}</span>
            </p>
            <p v-if="m.meet_agenda" class="text-[11px] mt-1 line-clamp-2" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
              {{ m.meet_agenda }}
            </p>
          </div>
          <a
            v-if="m.meet_join_url && !m.has_ended"
            :href="m.meet_join_url"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-blue-700 text-white hover:bg-blue-800 shrink-0"
          >
            Join
          </a>
          <span v-else class="text-[11px] px-2 py-0.5 rounded bg-gray-200 dark:bg-gray-800 text-gray-800 dark:text-gray-200 shrink-0">
            {{ m.has_ended ? "Ended" : "No link" }}
          </span>
        </div>

        <div class="flex items-center justify-between gap-2 flex-wrap">
          <div v-if="!m.is_organizer && !m.has_ended" class="flex items-center gap-1">
            <Button
              v-for="st in ['Accepted', 'Tentative', 'Declined']"
              :key="st"
              :variant="m.my_rsvp === st ? 'solid' : 'outline'"
              :theme="m.my_rsvp === st ? (st === 'Accepted' ? 'green' : st === 'Declined' ? 'red' : 'blue') : 'gray'"
              :class="rsvpBtnClass(m.my_rsvp === st, st)"
              :aria-pressed="m.my_rsvp === st"
              size="sm"
              :label="`RSVP ${st}`"
              @click="$emit('rsvp', m.name, st)"
            >
              {{ st === 'Tentative' ? 'Maybe' : st }}
            </Button>
          </div>
          <span v-else class="text-[11px] font-medium px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-800 dark:text-blue-200">
            {{ m.is_organizer ? "Organiser" : `RSVP: ${m.my_rsvp}` }}
          </span>
          <Button
            v-if="teammates.length > 0 && m.has_ended"
            variant="ghost"
            size="sm"
            icon-left="share-2"
            label="Cross-file work session"
            @click="toggleCrossFile(m.name)"
          >
            Cross-file
          </Button>
        </div>

        <div v-if="crossFileBlock === m.name" class="pt-2 border-t flex flex-col gap-2" :class="isDarkMode ? 'border-gray-800' : 'border-gray-200'">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label :for="`cf-user-${m.name}`" class="sr-only">Teammate to cross-file for</label>
              <Combobox :id="`cf-user-${m.name}`" aria-label="Teammate to cross-file for" open-on-click variant="outline" size="sm" :model-value="crossFileUser" :options="teammateOptions" placeholder="Select teammate" @update:model-value="onSelectCrossUser" />
            </div>
            <div>
              <label :for="`cf-notes-${m.name}`" class="sr-only">Notes</label>
              <TextInput :id="`cf-notes-${m.name}`" v-model="crossFileNotes" type="text" variant="outline" size="sm" placeholder="Optional write-up note" />
            </div>
          </div>
          <p v-if="crossFileRefusal(m)" role="alert" class="text-xs font-medium text-red-700 dark:text-red-300">
            {{ crossFileRefusal(m) }}
          </p>
          <div class="flex justify-end gap-2">
            <Button variant="ghost" size="sm" label="Cancel" @click="crossFileBlock = ''">Cancel</Button>
            <Button
              variant="solid"
              theme="blue"
              size="sm"
              class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
              :disabled="!crossFileUser || crossFileNotes.trim().length < 3 || Boolean(crossFileRefusal(m))"
              :loading="virtualRoomLoading"
              label="Submit Pending Approval"
              @click="submitCrossFile(m)"
            >
              Send (Pending Approval)
            </Button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { computed, onUnmounted, reactive, ref, watch } from "vue";
import { planRefusal } from "../../utils/planWindow.js";
import { logDayRefusal } from "../../utils/timesheetEntry.js";

export default {
  name: "ScheduledMeetSection",
  props: {
    mode: { type: String, default: "schedule" },
    isDarkMode: { type: Boolean, default: false },
    virtualRoomLoading: { type: Boolean, default: false },
    presetDurations: { type: Array, default: () => [15, 30, 45] },
    teammates: { type: Array, default: () => [] },
    projects: { type: Array, default: () => [] },
    tasks: { type: Array, default: () => [] },
    upcomingMeets: { type: Array, default: () => [] },
    endedMeets: { type: Array, default: () => [] },
    previewMeetLink: { type: Function, required: true },
    payrollClosedThrough: { type: String, default: null },
    onCrossFile: { type: Function, default: null },
  },
  emits: ["schedule", "rsvp"],
  setup(props, { emit }) {
    const _d = new Date();
    const todayStr = `${_d.getFullYear()}-${String(_d.getMonth() + 1).padStart(2, "0")}-${String(_d.getDate()).padStart(2, "0")}`;
    const localTz = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata";
    const form = reactive({
      title: "",
      work_date: todayStr,
      start_time: "10:00",
      duration_mins: props.presetDurations[0] || 30,
      project: "",
      task: "",
      timezone: localTz,
      recurrence: "None",
      recurrence_until: "",
      custom_url: "",
      custom_dial_in: "",
      external_contacts: "",
      agenda: "",
      attendees: [],
    });

    const resolvedLink = ref({ url: "", dial_in: "", source_label: "Not configured", provider: "" });
    const crossFileBlock = ref("");
    const crossFileUser = ref("");
    const crossFileNotes = ref("");
    let previewTimer = null;
    let previewSeq = 0;

    const refreshPreview = async () => {
      const seq = ++previewSeq;
      const res = await props.previewMeetLink(form.project, form.custom_url, form.custom_dial_in);
      if (seq !== previewSeq) return;
      resolvedLink.value = res && typeof res === "object" ? res : { url: "", dial_in: "", source_label: "Not configured", provider: "" };
    };
    watch(
      () => [form.project, form.custom_url, form.custom_dial_in],
      () => {
        if (previewTimer) clearTimeout(previewTimer);
        previewTimer = setTimeout(refreshPreview, 250);
      },
      { immediate: true }
    );
    onUnmounted(() => {
      if (previewTimer) { clearTimeout(previewTimer); previewTimer = null; }
    });

    const computeEndTime = (startStr, mins) => {
      const [h, m] = String(startStr || "10:00").split(":").map(Number);
      if (Number.isNaN(h) || Number.isNaN(m)) return "10:30";
      const total = (h * 60 + m + Number(mins || 30)) % (24 * 60);
      return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
    };

    const scheduleRefusal = computed(() => {
      if (!form.work_date || !form.start_time) return null;
      const endStr = computeEndTime(form.start_time, form.duration_mins);
      return planRefusal(form.work_date, form.start_time, endStr, { payrollClosedThrough: props.payrollClosedThrough });
    });

    const crossFileRefusal = (m) => {
      if (!m?.work_date) return null;
      return logDayRefusal(m.work_date, { payrollClosedThrough: props.payrollClosedThrough });
    };

    const rsvpBtnClass = (selected, st) => {
      if (!selected) return "!text-gray-800 dark:!text-gray-200";
      if (st === "Accepted") return "enabled:!bg-green-700 enabled:hover:!bg-green-800 enabled:!text-white";
      if (st === "Declined") return "enabled:!bg-red-700 enabled:hover:!bg-red-800 enabled:!text-white";
      return "enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white";
    };

    const filteredTasks = computed(() => !form.project ? props.tasks : props.tasks.filter((t) => t.project === form.project));
    const projectOptions = computed(() => [{ label: "Project (optional)", value: "" }, ...props.projects.map((p) => ({ label: p.project_name || p.name, value: p.name }))]);
    const taskOptions = computed(() => [{ label: "Task (optional)", value: "" }, ...filteredTasks.value.map((t) => ({ label: t.subject || t.name, value: t.name }))]);
    const teammateOptions = computed(() => props.teammates.map((m) => ({ label: m.full_name || m.name, value: m.name })));
    const availableAttendeeOptions = computed(() => props.teammates.filter((m) => !form.attendees.includes(m.name)).map((m) => ({ label: m.full_name || m.name, value: m.name })));
    const teammateName = (uid) => { const m = props.teammates.find((t) => t.name === uid); return m ? (m.full_name || m.name) : uid; };
    const baseTimezones = ["Asia/Kolkata", "UTC", "America/New_York", "America/Los_Angeles", "Europe/London", "Asia/Singapore"];
    const timezoneOptions = (baseTimezones.includes(localTz) ? baseTimezones : [localTz, ...baseTimezones]).map((z) => ({ label: z, value: z }));
    const recurrenceOptions = ["None", "Daily", "Weekly", "Bi-Weekly"].map((r) => ({ label: r, value: r }));

    const unwrap = (v) => (v && typeof v === "object" ? (v.value || "") : (v || ""));
    const onSelectProject = (v) => { form.project = unwrap(v); if (form.task && !filteredTasks.value.some((t) => t.name === form.task)) form.task = ""; };
    const onSelectTask = (v) => { form.task = unwrap(v); };
    const onSelectTimezone = (v) => { form.timezone = unwrap(v) || localTz; };
    const onSelectRecurrence = (v) => { form.recurrence = unwrap(v) || "None"; };
    const onSelectCrossUser = (v) => { crossFileUser.value = unwrap(v); };
    const onPickAttendee = (v) => { const uid = unwrap(v); if (uid && !form.attendees.includes(uid)) form.attendees = [...form.attendees, uid]; };

    const toggleAttendee = (uid) => {
      form.attendees = form.attendees.includes(uid) ? form.attendees.filter((u) => u !== uid) : [...form.attendees, uid];
    };
    const toggleCrossFile = (name) => {
      crossFileBlock.value = crossFileBlock.value === name ? "" : name;
      crossFileUser.value = "";
      crossFileNotes.value = "";
    };

    const submitSchedule = () => {
      if (scheduleRefusal.value) return;
      const ext = form.external_contacts.split(",").map((s) => s.trim()).filter(Boolean);
      emit("schedule", {
        title: form.title,
        work_date: form.work_date,
        start_time: form.start_time,
        duration_mins: form.duration_mins,
        project: form.project || null,
        task: form.task || null,
        participants: form.attendees,
        external_contacts: ext,
        agenda: form.agenda,
        meet_url: form.custom_url || null,
        dial_in: form.custom_dial_in || null,
        timezone: form.timezone,
        recurrence: form.recurrence,
        repeat_until: form.recurrence_until || null,
      });
    };

    const submitCrossFile = async (m) => {
      if (crossFileRefusal(m)) return;
      const payload = {
        blockName: m.name,
        fromTime: (m.start_time || "10:00:00").slice(0, 8),
        toTime: (m.end_time || "10:30:00").slice(0, 8),
        notes: crossFileNotes.value,
        targetUsers: [crossFileUser.value],
      };
      if (props.onCrossFile) {
        const res = await props.onCrossFile(payload);
        if (res) crossFileBlock.value = "";
      }
    };

    return {
      form, resolvedLink, crossFileBlock, crossFileUser, crossFileNotes,
      scheduleRefusal, crossFileRefusal, rsvpBtnClass,
      projectOptions, taskOptions, teammateOptions, availableAttendeeOptions, teammateName, timezoneOptions, recurrenceOptions,
      onSelectProject, onSelectTask, onSelectTimezone, onSelectRecurrence, onSelectCrossUser, onPickAttendee,
      toggleAttendee, toggleCrossFile, submitSchedule, submitCrossFile,
    };
  },
};
</script>
