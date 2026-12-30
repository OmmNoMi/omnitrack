<template>
  <!-- What a Meet does with your own time, and, for its organiser, changing it or calling it off -->
  <div v-if="status || canChange" class="space-y-2">
    <div v-if="status" class="flex items-center justify-between gap-3 min-h-7">
      <p class="min-w-0 flex items-center gap-2 text-sm text-ink-gray-8" role="status">
        <span class="w-2 h-2 shrink-0 rounded-full" :class="recording ? 'bg-red-600' : 'bg-surface-gray-5'" aria-hidden="true"></span>
        <span class="min-w-0">{{ status }}</span>
      </p>
      <Button v-if="joined" class="shrink-0" size="sm" variant="subtle" :label="`Leave ${title}`" :loading="busy" @click="run(() => leave(meet.name))">Leave</Button>
    </div>

    <template v-if="canChange">
      <div v-if="!asking" class="flex flex-wrap gap-1.5">
        <Button :id="`edit-open-${meet.name}`" size="sm" variant="ghost" icon-left="edit-2" :label="`Edit ${title}`" @click="edit(meet)">Edit</Button>
        <Button :id="`cancel-open-${meet.name}`" size="sm" variant="ghost" :label="`Cancel Meet ${title}`" @click="ask">Cancel Meet</Button>
      </div>
      <div v-else role="group" :aria-labelledby="`cancel-ask-${meet.name}`" class="rounded bg-surface-gray-1 p-3 space-y-2" @keydown.esc.stop.prevent="keep">
        <p :id="`cancel-ask-${meet.name}`" class="text-sm text-ink-gray-8">Cancel this Meet for everyone? They will be told.</p>
        <div class="flex flex-wrap gap-2">
          <Button :id="`cancel-keep-${meet.name}`" size="sm" variant="outline" label="Keep it" @click="keep" />
          <Button size="sm" variant="subtle" theme="red" class="!text-red-700 dark:!text-red-300" :label="meet.has_later_dates ? 'Cancel this one' : 'Cancel Meet'" :disabled="busy" @click="run(() => cancel(meet.name, false))" />
          <Button v-if="meet.has_later_dates" size="sm" variant="subtle" theme="red" class="!text-red-700 dark:!text-red-300" label="Cancel this and later ones" :disabled="busy" @click="run(() => cancel(meet.name, true))" />
        </div>
      </div>
    </template>
  </div>
</template>

<script>
import { computed, nextTick, ref } from "vue";
import { clock, toMin } from "../../utils/clockTime.js";
import { attendanceLine } from "../../utils/meetAttendance.js";

export default {
  name: "MeetRowActions",
  props: {
    meet: { type: Object, required: true },
    leave: { type: Function, required: true },
    cancel: { type: Function, required: true },
    edit: { type: Function, required: true },
  },
  setup(props) {
    const title = computed(() => props.meet.title || "Team Meet");
    const joined = computed(() => props.meet.attendance === "Joined" && !props.meet.has_ended);
    const recording = computed(() => joined.value && !props.meet.waiting_for_timer);
    const status = computed(() => attendanceLine(props.meet, (t) => clock(toMin(t))));
    const canChange = computed(() => props.meet.is_organizer && !props.meet.has_started && !props.meet.attendance);

    const busy = ref(false);
    const run = async (action) => {
      if (busy.value) return;
      busy.value = true;
      try { await action(); } finally { busy.value = false; }
    };

    // The question takes the place of its button, so focus moves into it and back out
    const asking = ref(false);
    const ask = async () => {
      asking.value = true;
      await nextTick();
      document.getElementById(`cancel-keep-${props.meet.name}`)?.focus();
    };
    const keep = async () => {
      asking.value = false;
      await nextTick();
      document.getElementById(`cancel-open-${props.meet.name}`)?.focus();
    };
    return { title, joined, recording, status, canChange, busy, run, asking, ask, keep };
  },
};
</script>
