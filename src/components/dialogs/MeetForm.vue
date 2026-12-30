<template>
  <!-- One form for a new Meet and for changing one: what, when, then who and which project -->
  <form :id="formId" novalidate class="space-y-4" :aria-label="meet ? `Edit ${meet.title || 'Team Meet'}` : 'New Meet'" @submit.prevent="submit">
    <div>
      <label :for="`${ids}-title`" class="block mb-1 text-sm font-medium text-ink-gray-8">Title</label>
      <TextInput
        :id="`${ids}-title`"
        v-model="form.title"
        size="lg"
        variant="outline"
        placeholder="Team Meet"
        autocomplete="off"
        :data-autofocus="autofocus ? '' : null"
      />
    </div>

    <DayTimeFields
      v-model:date="form.work_date"
      v-model:start="form.start_time"
      v-model:end="form.end_time"
      :durations="durations"
      :is-dark-mode="isDarkMode"
    />
    <p v-if="timeRefusal" role="alert" class="text-sm text-ink-red-4">{{ timeRefusal }}</p>
    <p v-if="meet" role="status" class="pl-8 text-sm text-ink-gray-7" :class="{ '!mt-0': !moved }">{{ moved ? 'Everyone will be asked to reply again.' : '' }}</p>

    <div class="flex gap-3">
      <FeatherIcon name="users" class="w-5 h-5 mt-7 shrink-0 text-ink-gray-6" aria-hidden="true" />
      <div class="flex-1 min-w-0">
        <label :for="`${ids}-people`" class="block mb-1 text-sm font-medium text-ink-gray-8">People</label>
        <MultiSelect
          :id="`${ids}-people`"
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
              :id="`${ids}-people`"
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
          <label :for="`${ids}-project`" class="block mb-1 text-sm font-medium text-ink-gray-8">Project</label>
          <Combobox :id="`${ids}-project`" open-on-click variant="outline" size="md" :model-value="form.project" :options="projectOptions" placeholder="Optional" @update:model-value="onSelectProject" />
        </div>
        <div class="min-w-0">
          <label :for="`${ids}-task`" class="block mb-1 text-sm font-medium text-ink-gray-8">Task</label>
          <Combobox :id="`${ids}-task`" open-on-click variant="outline" size="md" :model-value="form.task" :options="taskOptions" placeholder="Optional" @update:model-value="onSelectTask" />
        </div>
      </div>
    </div>

    <div v-if="meet && meet.has_later_dates" class="flex gap-3">
      <FeatherIcon name="repeat" class="w-5 h-5 mt-7 shrink-0 text-ink-gray-6" aria-hidden="true" />
      <div class="flex-1 min-w-0">
        <p class="mb-1 text-sm font-medium text-ink-gray-8" aria-hidden="true">Change</p>
        <ChoiceChips v-model="scope" block aria-label="Change" :options="scopes" />
      </div>
    </div>
    <div v-else-if="!meet" class="flex gap-3">
      <FeatherIcon name="repeat" class="w-5 h-5 mt-7 shrink-0 text-ink-gray-6" aria-hidden="true" />
      <div class="flex-1 min-w-0 grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div class="min-w-0">
          <label :for="`${ids}-recur`" class="block mb-1 text-sm font-medium text-ink-gray-8">Repeat</label>
          <Combobox :id="`${ids}-recur`" open-on-click variant="outline" size="md" :model-value="form.recurrence" :options="recurrenceOptions" @update:model-value="onSelectRecurrence" />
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
        :id="`${ids}-more`"
        variant="ghost"
        :icon-left="showMore ? 'chevron-up' : 'chevron-down'"
        :label="showMore ? 'Fewer options' : 'More options'"
        :aria-expanded="showMore ? 'true' : 'false'"
        :aria-controls="`${ids}-more-fields`"
        @click="showMore = !showMore"
      />
      <div v-show="showMore" :id="`${ids}-more-fields`" class="mt-3 space-y-4">
        <div>
          <label :for="`${ids}-agenda`" class="block mb-1 text-sm font-medium text-ink-gray-8">Agenda</label>
          <Textarea :id="`${ids}-agenda`" v-model="form.agenda" variant="outline" size="md" :rows="2" placeholder="Optional" />
        </div>
        <div>
          <label :for="`${ids}-ext`" class="block mb-1 text-sm font-medium text-ink-gray-8">Guest emails</label>
          <TextInput :id="`${ids}-ext`" v-model="form.external_contacts" variant="outline" size="md" placeholder="Separate with commas" autocomplete="off" />
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div class="min-w-0">
            <label :for="`${ids}-url`" class="block mb-1 text-sm font-medium text-ink-gray-8">Link for this Meet</label>
            <TextInput :id="`${ids}-url`" v-model="form.custom_url" type="url" variant="outline" size="md" placeholder="Optional" />
          </div>
          <div class="min-w-0">
            <label :for="`${ids}-dial`" class="block mb-1 text-sm font-medium text-ink-gray-8">Dial-in</label>
            <TextInput :id="`${ids}-dial`" v-model="form.custom_dial_in" variant="outline" size="md" placeholder="Optional" autocomplete="off" />
          </div>
        </div>
        <div>
          <label :for="`${ids}-tz`" class="block mb-1 text-sm font-medium text-ink-gray-8">Time zone</label>
          <Combobox :id="`${ids}-tz`" open-on-click variant="outline" size="md" :model-value="form.timezone" :options="timezoneOptions" @update:model-value="onSelectTimezone" />
        </div>
      </div>
    </div>
  </form>
</template>

<script>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import ChoiceChips from "../common/ChoiceChips.vue";
import DayTimeFields from "../common/DayTimeFields.vue";
import { localISO, spanMins, toHHMM } from "../../utils/clockTime.js";
import { planRefusal } from "../../utils/planWindow.js";
import { focusListSearch, vInputAttrs } from "../../utils/popover.js";

const NO_LINK = { url: "", dial_in: "", source_label: "", provider: "" };

export default {
  name: "MeetForm",
  components: { ChoiceChips, DayTimeFields },
  directives: { inputAttrs: vInputAttrs },
  props: {
    // The Meet to change; without one the form plans a new Meet
    meet: { type: Object, default: null },
    formId: { type: String, required: true },
    // Starts every field's id: both forms can be on the page at once
    ids: { type: String, required: true },
    autofocus: { type: Boolean, default: false },
    loading: { type: Boolean, default: false },
    isDarkMode: { type: Boolean, default: false },
    currentUser: { type: String, default: "" },
    presetDurations: { type: Array, default: () => [15, 30, 45] },
    teammates: { type: Array, default: () => [] },
    projects: { type: Array, default: () => [] },
    tasks: { type: Array, default: () => [] },
    payrollClosedThrough: { type: String, default: null },
    previewMeetLink: { type: Function, required: true },
    // Answers whether it went through, so a refused form keeps what was typed
    save: { type: Function, required: true },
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
    // Everything of the Meet, on the clock of its own time zone
    const meetForm = (m) => {
      const rows = m.participants || [];
      return {
        ...blankForm(),
        title: m.title || "",
        work_date: m.own_date,
        start_time: m.own_start_time,
        end_time: m.own_end_time,
        project: m.project || "",
        task: m.task || "",
        timezone: m.meet_timezone || localTz,
        custom_url: m.meet_url_source === "Custom link" ? m.meet_join_url : "",
        custom_dial_in: m.meet_dial_in || "",
        external_contacts: rows.filter((p) => !p.user).map((p) => p.display_name).join(", "),
        agenda: m.meet_agenda || "",
        attendees: rows.filter((p) => p.user && p.user !== props.currentUser).map((p) => p.user),
      };
    };
    const form = reactive(props.meet ? meetForm(props.meet) : blankForm());
    const showMore = ref(Boolean(props.meet && (form.agenda || form.external_contacts || form.custom_url)));

    // Changing a Meet: on this date alone, or on the later ones too
    const scope = ref("one");
    const scopes = [{ label: "This Meet", value: "one" }, { label: "This and later", value: "later" }];
    const WHEN = ["work_date", "start_time", "end_time", "timezone"];
    const was = { ...form };
    const moved = computed(() => WHEN.some((k) => form[k] !== was[k]));

    const resolvedLink = ref(NO_LINK);
    let previewTimer = null;
    let previewSeq = 0;
    const refreshPreview = async () => {
      const seq = ++previewSeq;
      const res = await props.previewMeetLink(form.project, form.custom_url, form.custom_dial_in);
      if (seq !== previewSeq) return;
      resolvedLink.value = res && typeof res === "object" ? res : NO_LINK;
    };
    // The Meet has its dial-in whether it was typed or came with the link. Only a typed one is
    // shown as typed, or a new project's own dial-in would never replace it.
    if (props.meet) onMounted(async () => {
      const own = form.custom_dial_in;
      if (!own) return;
      const res = await props.previewMeetLink(form.project, form.custom_url, "");
      if (form.custom_dial_in !== own) return;
      if (res?.dial_in === own) form.custom_dial_in = "";
      else showMore.value = true;
    });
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
    const timeRefusal = computed(() => {
      if (!form.work_date || !form.start_time || !form.end_time || form.timezone !== localTz) return "";
      return planRefusal(form.work_date, form.start_time, form.end_time, { payrollClosedThrough: props.payrollClosedThrough });
    });
    const repeatRefusal = computed(() => {
      if (form.recurrence === "None") return "";
      return !form.repeat_until || form.repeat_until <= form.work_date ? "Pick a later day for it to repeat until." : "";
    });

    const filteredTasks = computed(() => (!form.project ? props.tasks : props.tasks.filter((t) => t.project === form.project)));
    // The Meet's own project or task is offered too, when it is not on this person's list
    const withPicked = (options, value) => (options.some((o) => o.value === value) ? options : [...options, { label: value, value }]);
    const projectOptions = computed(() => withPicked([{ label: "No project", value: "" }, ...props.projects.map((p) => ({ label: p.project_name || p.name, value: p.name }))], form.project));
    const taskOptions = computed(() => withPicked([{ label: "No task", value: "" }, ...filteredTasks.value.map((t) => ({ label: t.subject || t.name, value: t.name }))], form.task));
    // Whoever is in the Meet can stay in it, also when they are not on this person's team list
    const teammateOptions = computed(() => {
      const team = props.teammates.map((m) => ({ label: m.full_name || m.name, value: m.name }));
      const others = (props.meet?.participants || []).filter((p) => p.user && p.user !== props.currentUser && !team.some((o) => o.value === p.user));
      return [...team, ...others.map((p) => ({ label: p.display_name, value: p.user }))];
    });
    const pickedPeople = computed(() => teammateOptions.value.filter((o) => form.attendees.includes(o.value)).map((o) => o.label).join(", "));
    const baseTimezones = ["Asia/Kolkata", "UTC", "America/New_York", "America/Los_Angeles", "Europe/London", "Asia/Singapore"];
    const timezoneOptions = [...new Set([localTz, was.timezone, ...baseTimezones])].map((z) => ({ label: z.replace(/_/g, " "), value: z }));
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

    const submit = async () => {
      const mins = spanMins(form.start_time, form.end_time);
      if (props.loading || timeRefusal.value || repeatRefusal.value || !(mins > 0)) return;
      const repeats = form.recurrence !== "None";
      const done = await props.save({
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
        ...(props.meet
          ? { block_name: props.meet.name, following: scope.value === "later" ? 1 : 0 }
          : { recurrence: form.recurrence, repeat_until: repeats ? form.repeat_until : null }),
      });
      // Refused: everything stays as it was filled in
      if (!done) return;
      Object.assign(form, blankForm());
      showMore.value = false;
    };

    return {
      focusListSearch, durations, form, showMore, scope, scopes, moved, linkLine, timeRefusal, repeatRefusal,
      projectOptions, taskOptions, teammateOptions, pickedPeople, timezoneOptions, recurrenceOptions,
      onSelectProject, onSelectTask, onSelectTimezone, onSelectRecurrence, submit,
    };
  },
};
</script>
