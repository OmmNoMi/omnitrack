<template>
  <div>
    <MeetForm
      v-show="mode === 'schedule'"
      form-id="vr-meet-form"
      ids="meet"
      :autofocus="mode === 'schedule'"
      :is-dark-mode="isDarkMode"
      :current-user="currentUser"
      :loading="virtualRoomLoading"
      :preset-durations="presetDurations"
      :teammates="teammates"
      :projects="projects"
      :tasks="tasks"
      :payroll-closed-through="payrollClosedThrough"
      :preview-meet-link="previewMeetLink"
      :save="schedule"
    />

    <!-- Takes the place of the list; hidden, not dropped, while another tab is open -->
    <MeetForm
      v-if="editing"
      v-show="mode === 'upcoming'"
      :key="editing.name"
      form-id="vr-meet-edit-form"
      ids="meet-edit"
      :meet="editing"
      :is-dark-mode="isDarkMode"
      :current-user="currentUser"
      :loading="virtualRoomLoading"
      :preset-durations="presetDurations"
      :teammates="teammates"
      :projects="projects"
      :tasks="tasks"
      :payroll-closed-through="payrollClosedThrough"
      :preview-meet-link="previewMeetLink"
      :save="update"
    />

    <div v-if="mode === 'upcoming' && !editing" class="space-y-5">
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

            <MeetRowActions :meet="m" :leave="leave" :cancel="cancel" :edit="startEdit" />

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
import { computed, nextTick, ref } from "vue";
import MeetForm from "./MeetForm.vue";
import MeetRowActions from "./MeetRowActions.vue";
import { whenLine } from "../../utils/clockTime.js";
import { logDayRefusal } from "../../utils/timesheetEntry.js";

export default {
  name: "ScheduledMeetSection",
  components: { MeetForm, MeetRowActions },
  props: {
    // "schedule", "upcoming", or anything else for neither (what was typed stays)
    mode: { type: String, default: "schedule" },
    // The Meet being changed under "upcoming", or null
    editing: { type: Object, default: null },
    currentUser: { type: String, default: "" },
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
    update: { type: Function, required: true },
    rsvp: { type: Function, required: true },
    join: { type: Function, required: true },
    leave: { type: Function, required: true },
    cancel: { type: Function, required: true },
    crossFile: { type: Function, required: true },
  },
  emits: ["update:editing"],
  setup(props, { emit }) {
    const crossFileRefusal = (m) => logDayRefusal(m.work_date, { payrollClosedThrough: props.payrollClosedThrough });

    const teammateOptions = computed(() => props.teammates.map((m) => ({ label: m.full_name || m.name, value: m.name })));

    const unwrap = (v) => (v && typeof v === "object" ? (v.value || "") : (v || ""));
    // The form takes the place of the list, so focus moves into it
    const startEdit = async (m) => {
      emit("update:editing", m);
      await nextTick();
      document.getElementById("meet-edit-title")?.focus();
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
      whenLine, crossFileRefusal, startEdit,
      groups, replies, peopleLine, reply, joinLabel, joinMeet, fileableFor,
      crossFileBlock, crossFileUser, crossFileNotes, onSelectCrossUser, openCrossFile, closeCrossFile, submitCrossFile,
    };
  },
};
</script>
