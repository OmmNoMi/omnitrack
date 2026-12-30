<template>
  <div>
    <!-- Planning a Meet reads like planning any other time: what, when, then who and which project -->
    <form v-show="mode === 'schedule'" id="vr-meet-form" novalidate class="space-y-4" @submit.prevent="submitSchedule">
      <div>
        <label for="meet-title" class="block mb-1 text-sm font-medium text-ink-gray-8">Title</label>
        <TextInput
          id="meet-title"
          v-model="form.title"
          size="lg"
          variant="outline"
          placeholder="Team Meet"
          autocomplete="off"
          :data-autofocus="mode === 'schedule' ? '' : null"
        />
      </div>

      <DayTimeFields
        v-model:date="form.work_date"
        v-model:start="form.start_time"
        v-model:end="form.end_time"
        :durations="durations"
        :is-dark-mode="isDarkMode"
      />
      <p v-if="scheduleRefusal" role="alert" class="text-sm text-ink-red-4">{{ scheduleRefusal }}</p>

      <div class="flex gap-3">
        <FeatherIcon name="users" class="w-5 h-5 mt-7 shrink-0 text-ink-gray-6" aria-hidden="true" />
        <div class="flex-1 min-w-0">
          <label for="meet-people" class="block mb-1 text-sm font-medium text-ink-gray-8">People</label>
          <MultiSelect
            id="meet-people"
            v-model="form.attendees"
            variant="outline"
            size="md"
            :options="teammateOptions"
            placeholder="Search people"
            empty-text="No one matches"
            @update:open="focusListSearch"
          >
            <template #trigger="{ open: listOpen }">
              <Button
                id="meet-people"
                variant="outline"
                size="md"
                class="w-full !justify-between"
                icon-right="chevron-down"
                aria-haspopup="listbox"
                :aria-expanded="listOpen ? 'true' : 'false'"
                :label="'People: ' + (pickedPeople || 'just you')"
                :title="pickedPeople || undefined"
              >
                <span class="truncate" :class="pickedPeople ? 'text-ink-gray-8' : 'text-ink-gray-7'">{{ pickedPeople || 'Just you' }}</span>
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
      </div>

      <div class="flex gap-3">
        <FeatherIcon name="folder" class="w-5 h-5 mt-7 shrink-0 text-ink-gray-6" aria-hidden="true" />
        <div class="flex-1 min-w-0 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div class="min-w-0">
            <label for="meet-project" class="block mb-1 text-sm font-medium text-ink-gray-8">Project</label>
            <Combobox id="meet-project" open-on-click variant="outline" size="md" :model-value="form.project" :options="projectOptions" placeholder="Optional" @update:model-value="onSelectProject" />
          </div>
          <div class="min-w-0">
            <label for="meet-task" class="block mb-1 text-sm font-medium text-ink-gray-8">Task</label>
            <Combobox id="meet-task" open-on-click variant="outline" size="md" :model-value="form.task" :options="taskOptions" placeholder="Optional" @update:model-value="onSelectTask" />
          </div>
        </div>
      </div>

      <div class="flex gap-3">
        <FeatherIcon name="repeat" class="w-5 h-5 mt-7 shrink-0 text-ink-gray-6" aria-hidden="true" />
        <div class="flex-1 min-w-0 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div class="min-w-0">
            <label for="meet-recur" class="block mb-1 text-sm font-medium text-ink-gray-8">Repeat</label>
            <Combobox id="meet-recur" open-on-click variant="outline" size="md" :model-value="form.recurrence" :options="recurrenceOptions" @update:model-value="onSelectRecurrence" />
          </div>
          <div v-if="form.recurrence !== 'None'" class="min-w-0">
            <p class="mb-1 text-sm font-medium text-ink-gray-8" aria-hidden="true">Until</p>
            <div v-input-attrs="{ 'aria-label': 'Repeat until', 'aria-haspopup': 'dialog' }">
              <DatePicker variant="outline" size="md" :model-value="form.repeat_until" format="ddd, D MMM YYYY" :clearable="false" placeholder="Pick a day" @update:model-value="form.repeat_until = $event" />
            </div>
          </div>
        </div>
      </div>
      <p v-if="repeatRefusal" role="alert" class="text-sm text-ink-red-4">{{ repeatRefusal }}</p>

      <div class="flex gap-3">
        <FeatherIcon name="video" class="w-5 h-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
        <p class="flex-1 min-w-0 text-sm text-ink-gray-7 break-words" aria-live="polite">{{ linkLine }}</p>
      </div>

      <div>
        <Button
          id="meet-more"
          variant="ghost"
          :icon-left="showMore ? 'chevron-up' : 'chevron-down'"
          :label="showMore ? 'Fewer options' : 'More options'"
          :aria-expanded="showMore ? 'true' : 'false'"
          aria-controls="meet-more-fields"
          @click="showMore = !showMore"
        />
        <div v-show="showMore" id="meet-more-fields" class="mt-3 space-y-4">
          <div>
            <label for="meet-agenda" class="block mb-1 text-sm font-medium text-ink-gray-8">Agenda</label>
            <Textarea id="meet-agenda" v-model="form.agenda" variant="outline" size="md" :rows="2" placeholder="Optional" />
          </div>
          <div>
            <label for="meet-ext" class="block mb-1 text-sm font-medium text-ink-gray-8">Guest emails</label>
            <TextInput id="meet-ext" v-model="form.external_contacts" variant="outline" size="md" placeholder="Separate with commas" autocomplete="off" />
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div class="min-w-0">
              <label for="meet-url" class="block mb-1 text-sm font-medium text-ink-gray-8">Link for this Meet</label>
              <TextInput id="meet-url" v-model="form.custom_url" type="url" variant="outline" size="md" placeholder="Optional" />
            </div>
            <div class="min-w-0">
              <label for="meet-dial" class="block mb-1 text-sm font-medium text-ink-gray-8">Dial-in</label>
              <TextInput id="meet-dial" v-model="form.custom_dial_in" variant="outline" size="md" placeholder="Optional" autocomplete="off" />
            </div>
          </div>
          <div>
            <label for="meet-tz" class="block mb-1 text-sm font-medium text-ink-gray-8">Time zone</label>
            <Combobox id="meet-tz" open-on-click variant="outline" size="md" :model-value="form.timezone" :options="timezoneOptions" @update:model-value="onSelectTimezone" />
          </div>
        </div>
      </div>
    </form>

    <div v-if="mode === 'upcoming'" class="space-y-5">
      <p v-if="!upcomingMeets.length && !endedMeets.length" class="py-2 text-sm text-ink-gray-7">No Meets are scheduled.</p>
      <section v-for="group in groups" :key="group.label" :aria-label="group.label">
        <h3 v-if="group.heading" class="mb-1 text-sm font-medium text-ink-gray-8">{{ group.heading }}</h3>
        <ul class="divide-y divide-outline-gray-1">
          <li v-for="m in group.meets" :key="m.name" class="py-3 first:pt-0 space-y-2">
            <div class="flex items-start justify-between gap-3">
              <div class="min-w-0">
                <p class="text-base font-medium text-ink-gray-9 break-words">{{ m.title || 'Team Meet' }}</p>
                <p class="mt-0.5 text-sm text-ink-gray-7">{{ whenLine(m.work_date, m.start_time, m.end_time) }}</p>
                <p v-if="peopleLine(m)" class="mt-0.5 text-sm text-ink-gray-7 break-words">{{ peopleLine(m) }}</p>
                <p v-if="m.meet_agenda" class="mt-1 text-sm text-ink-gray-7 break-words whitespace-pre-line">{{ m.meet_agenda }}</p>
                <p v-if="m.meet_dial_in && !m.has_ended" class="mt-0.5 text-sm text-ink-gray-7 break-words">Dial-in: {{ m.meet_dial_in }}</p>
              </div>
              <a
                v-if="m.meet_join_url && !m.has_ended"
                :href="m.meet_join_url"
                target="_blank"
                rel="noopener noreferrer"
                :aria-label="`${joinLabel(m)} ${m.title || 'Team Meet'}`"
                class="shrink-0 inline-flex items-center gap-1.5 h-7 px-2 rounded text-base text-ink-gray-8 bg-surface-gray-2 hover:bg-surface-gray-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
                @click="joinMeet(m)"
                @auxclick.middle="joinMeet(m)"
              >
                <FeatherIcon name="video" class="w-4 h-4" aria-hidden="true" />{{ joinLabel(m) }}
              </a>
              <!-- No link: people meet in one place or dial in, and their time still counts -->
              <Button v-else-if="!m.has_ended && m.attendance !== 'Joined'" class="shrink-0" variant="subtle" icon-left="video" :label="`Join ${m.title || 'Team Meet'}`" @click="joinMeet(m)">Join</Button>
              <Button
                v-else-if="m.has_ended && fileableFor(m).length && crossFileBlock !== m.name"
                :id="`cf-open-${m.name}`"
                class="shrink-0"
                variant="subtle"
                label="Log for a teammate"
                @click="openCrossFile(m)"
              />
            </div>

            <div v-if="!m.is_organizer && !m.has_ended && !m.attendance" class="flex flex-wrap items-center gap-1.5" role="group" :aria-label="`Your reply to ${m.title || 'Team Meet'}`">
              <Button
                v-for="r in replies"
                :key="r.value"
                size="sm"
                :variant="m.my_rsvp === r.value ? 'subtle' : 'ghost'"
                :icon-left="m.my_rsvp === r.value ? 'check' : undefined"
                :aria-pressed="m.my_rsvp === r.value ? 'true' : 'false'"
                :label="r.label"
                @click="reply(m, r.value)"
              />
            </div>

            <MeetRowActions :meet="m" :leave="leave" :cancel="cancel" />

            <form v-if="crossFileBlock === m.name" novalidate class="pt-1 space-y-3" :aria-label="`Log ${m.title || 'Team Meet'} for a teammate`" @submit.prevent="submitCrossFile(m)">
              <div>
                <label :for="`cf-user-${m.name}`" class="block mb-1 text-sm font-medium text-ink-gray-8">Teammate</label>
                <Combobox :id="`cf-user-${m.name}`" aria-label="Teammate" open-on-click variant="outline" size="md" :model-value="crossFileUser" :options="fileableFor(m)" placeholder="Pick a teammate" @update:model-value="onSelectCrossUser" />
              </div>
              <div>
                <label :for="`cf-notes-${m.name}`" class="block mb-1 text-sm font-medium text-ink-gray-8">What was done</label>
                <TextInput :id="`cf-notes-${m.name}`" v-model="crossFileNotes" variant="outline" size="md" autocomplete="off" />
              </div>
              <p v-if="crossFileRefusal(m)" role="alert" class="text-sm text-ink-red-4">{{ crossFileRefusal(m) }}</p>
              <p v-else class="text-sm text-ink-gray-7">It waits for approval.</p>
              <div class="flex justify-end gap-2">
                <Button variant="ghost" label="Cancel" @click="closeCrossFile" />
                <Button
                  variant="subtle"
                  type="submit"
                  label="Log time"
                  :disabled="!crossFileUser || crossFileNotes.trim().length < 3 || Boolean(crossFileRefusal(m))"
                  :loading="virtualRoomLoading"
                />
              </div>
            </form>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<script>
import { computed, nextTick, onUnmounted, reactive, ref, watch } from "vue";
import DayTimeFields from "../common/DayTimeFields.vue";
import MeetRowActions from "./MeetRowActions.vue";
import { localISO, spanMins, toHHMM, whenLine } from "../../utils/clockTime.js";
import { planRefusal } from "../../utils/planWindow.js";
import { focusListSearch, vInputAttrs } from "../../utils/popover.js";
import { logDayRefusal } from "../../utils/timesheetEntry.js";

const NO_LINK = { url: "", dial_in: "", source_label: "", provider: "" };

export default {
  name: "ScheduledMeetSection",
  components: { DayTimeFields, MeetRowActions },
  directives: { inputAttrs: vInputAttrs },
  props: {
    // "schedule", "upcoming", or anything else for neither (what was typed stays)
    mode: { type: String, default: "schedule" },
    isDarkMode: { type: Boolean, default: false },
    virtualRoomLoading: { type: Boolean, default: false },
    presetDurations: { type: Array, default: () => [15, 30, 45] },
    teammates: { type: Array, default: () => [] },
    projects: { type: Array, default: () => [] },
    tasks: { type: Array, default: () => [] },
    upcomingMeets: { type: Array, default: () => [] },
    endedMeets: { type: Array, default: () => [] },
    payrollClosedThrough: { type: String, default: null },
    previewMeetLink: { type: Function, required: true },
    // Each answers whether it went through, so a refused form keeps what was typed
    schedule: { type: Function, required: true },
    rsvp: { type: Function, required: true },
    join: { type: Function, required: true },
    leave: { type: Function, required: true },
    cancel: { type: Function, required: true },
    crossFile: { type: Function, required: true },
  },
  setup(props) {
    const localTz = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata";
    const durations = computed(() => props.presetDurations.slice(0, 4));

    const blankForm = () => {
      // As in Plan time: the next quarter hour
      const now = new Date();
      const start = Math.min(23 * 60 + 45, Math.ceil((now.getHours() * 60 + now.getMinutes()) / 15) * 15);
      return {
        title: "",
        work_date: localISO(now),
        start_time: toHHMM(start),
        end_time: toHHMM((start + (props.presetDurations[0] || 30)) % (24 * 60)),
        project: "",
        task: "",
        timezone: localTz,
        recurrence: "None",
        repeat_until: "",
        custom_url: "",
        custom_dial_in: "",
        external_contacts: "",
        agenda: "",
        attendees: [],
      };
    };
    const form = reactive(blankForm());
    const showMore = ref(false);

    const resolvedLink = ref(NO_LINK);
    let previewTimer = null;
    let previewSeq = 0;
    const refreshPreview = async () => {
      const seq = ++previewSeq;
      const res = await props.previewMeetLink(form.project, form.custom_url, form.custom_dial_in);
      if (seq !== previewSeq) return;
      resolvedLink.value = res && typeof res === "object" ? res : NO_LINK;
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
    const linkLine = computed(() => {
      const { url, source_label: source } = resolvedLink.value;
      if (!url) return "No Meet link is set. Add one under More options.";
      return source === "Custom link" ? "Uses the link you added." : `Uses this link: ${source}`;
    });

    // Another time zone's clock is the server's to judge; here it would be read as this one's
    const scheduleRefusal = computed(() => {
      if (!form.work_date || !form.start_time || !form.end_time || form.timezone !== localTz) return "";
      return planRefusal(form.work_date, form.start_time, form.end_time, { payrollClosedThrough: props.payrollClosedThrough });
    });
    const repeatRefusal = computed(() => {
      if (form.recurrence === "None") return "";
      return !form.repeat_until || form.repeat_until <= form.work_date ? "Pick a later day for it to repeat until." : "";
    });
    const crossFileRefusal = (m) => logDayRefusal(m.work_date, { payrollClosedThrough: props.payrollClosedThrough });

    const filteredTasks = computed(() => (!form.project ? props.tasks : props.tasks.filter((t) => t.project === form.project)));
    const projectOptions = computed(() => [{ label: "No project", value: "" }, ...props.projects.map((p) => ({ label: p.project_name || p.name, value: p.name }))]);
    const taskOptions = computed(() => [{ label: "No task", value: "" }, ...filteredTasks.value.map((t) => ({ label: t.subject || t.name, value: t.name }))]);
    const teammateOptions = computed(() => props.teammates.map((m) => ({ label: m.full_name || m.name, value: m.name })));
    const pickedPeople = computed(() => teammateOptions.value.filter((o) => form.attendees.includes(o.value)).map((o) => o.label).join(", "));
    const baseTimezones = ["Asia/Kolkata", "UTC", "America/New_York", "America/Los_Angeles", "Europe/London", "Asia/Singapore"];
    const timezoneOptions = (baseTimezones.includes(localTz) ? baseTimezones : [localTz, ...baseTimezones]).map((z) => ({ label: z.replace(/_/g, " "), value: z }));
    const recurrenceOptions = [["None", "Does not repeat"], ["Daily", "Every day"], ["Weekly", "Every week"], ["Bi-Weekly", "Every two weeks"]].map(([value, label]) => ({ label, value }));

    const unwrap = (v) => (v && typeof v === "object" ? (v.value || "") : (v || ""));
    const onSelectProject = (v) => {
      form.project = unwrap(v);
      if (form.task && !filteredTasks.value.some((t) => t.name === form.task)) form.task = "";
    };
    const onSelectTask = (v) => { form.task = unwrap(v); };
    const onSelectTimezone = (v) => { form.timezone = unwrap(v) || localTz; };
    const onSelectRecurrence = (v) => {
      form.recurrence = unwrap(v) || "None";
      // With no end day the server would book only the first one
      if (form.recurrence !== "None" && !form.repeat_until) {
        const [y, m, d] = form.work_date.split("-").map(Number);
        form.repeat_until = localISO(new Date(y, m - 1, d + (form.recurrence === "Daily" ? 7 : 28)));
      }
    };

    const submitSchedule = async () => {
      const mins = spanMins(form.start_time, form.end_time);
      if (props.virtualRoomLoading || scheduleRefusal.value || repeatRefusal.value || !(mins > 0)) return;
      const repeats = form.recurrence !== "None";
      const done = await props.schedule({
        title: form.title,
        work_date: form.work_date,
        start_time: form.start_time,
        duration_mins: mins,
        project: form.project || null,
        task: form.task || null,
        participants: form.attendees,
        external_contacts: form.external_contacts.split(",").map((s) => s.trim()).filter(Boolean),
        agenda: form.agenda,
        meet_url: form.custom_url || null,
        dial_in: form.custom_dial_in || null,
        timezone: form.timezone,
        recurrence: form.recurrence,
        repeat_until: repeats ? form.repeat_until : null,
      });
      // Refused: everything stays as it was filled in
      if (!done) return;
      Object.assign(form, blankForm());
      showMore.value = false;
    };

    const groups = computed(() => [
      { label: "Upcoming", heading: "", meets: props.upcomingMeets },
      { label: "Ended", heading: "Ended", meets: props.endedMeets },
    ].filter((g) => g.meets.length));
    const replies = [
      { label: "Accept", value: "Accepted" },
      { label: "Maybe", value: "Tentative" },
      { label: "Decline", value: "Declined" },
    ];
    const REPLIED = { Accepted: "", Tentative: " (maybe)", Declined: " (declined)", Pending: " (no reply yet)" };
    const peopleLine = (m) => (m.participants || []).map((p) => p.display_name + (REPLIED[p.rsvp_status] || "")).join(", ");
    const reply = (m, status) => {
      if (m.my_rsvp !== status) props.rsvp(m.name, status);
    };

    // The link stays after joining, to get back in after a dropped call
    const joinLabel = (m) => (m.attendance === "Joined" ? "Open link" : "Join");
    const joinMeet = (m) => {
      if (m.attendance !== "Joined") props.join(m.name);
    };

    // Only someone who was in the Meet has a block to log it on
    const fileableFor = (m) => {
      const inIt = (m.participants || []).filter((p) => p.user && p.rsvp_status !== "Declined").map((p) => p.user);
      return teammateOptions.value.filter((o) => inIt.includes(o.value));
    };
    const crossFileBlock = ref("");
    const crossFileUser = ref("");
    const crossFileNotes = ref("");
    const onSelectCrossUser = (v) => { crossFileUser.value = unwrap(v); };
    // The form takes the place of its button, so focus moves into it and back out
    const openCrossFile = async (m) => {
      const people = fileableFor(m);
      crossFileUser.value = people.length === 1 ? people[0].value : "";
      crossFileNotes.value = "";
      crossFileBlock.value = m.name;
      await nextTick();
      document.getElementById(`${people.length === 1 ? "cf-notes" : "cf-user"}-${m.name}`)?.focus();
    };
    const closeCrossFile = async () => {
      const name = crossFileBlock.value;
      crossFileBlock.value = "";
      await nextTick();
      document.getElementById(`cf-open-${name}`)?.focus();
    };
    const submitCrossFile = async (m) => {
      if (props.virtualRoomLoading || !crossFileUser.value || crossFileNotes.value.trim().length < 3 || crossFileRefusal(m)) return;
      const done = await props.crossFile(m.name, m.start_time, m.end_time, crossFileNotes.value, [crossFileUser.value]);
      if (done) await closeCrossFile();
    };

    return {
      focusListSearch, whenLine, durations, form, showMore, linkLine, scheduleRefusal, repeatRefusal, crossFileRefusal,
      projectOptions, taskOptions, teammateOptions, pickedPeople, timezoneOptions, recurrenceOptions,
      onSelectProject, onSelectTask, onSelectTimezone, onSelectRecurrence, submitSchedule,
      groups, replies, peopleLine, reply, joinLabel, joinMeet, fileableFor,
      crossFileBlock, crossFileUser, crossFileNotes, onSelectCrossUser, openCrossFile, closeCrossFile, submitCrossFile,
    };
  },
};
</script>
