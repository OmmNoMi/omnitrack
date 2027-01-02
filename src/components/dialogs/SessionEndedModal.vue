<template>
  <!-- A session left running ended at its last activity (useSessionParking). Nothing is saved or
       thrown away until the person answers: start the next session and log this one later, log it
       up to there now, or carry on.
       Closing it leaves the session waiting in its own box, which says the same. -->
  <f-dialog
    :model-value="modelValue"
    title="Your session was left running"
    :subtitle="activeTaskLabel || null"
    size="md"
    z-index="z-[60]"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <template #header-icon>
      <FeatherIcon name="clock" class="h-5 w-5" aria-hidden="true" />
    </template>

    <p class="text-base leading-relaxed text-ink-gray-8">
      It ended at <span class="font-semibold text-ink-gray-9 tabular-nums">{{ endLabel }}</span>, your last activity, after {{ lengthText }}.
      Start new keeps it on the Dashboard to log later.
    </p>

    <template #actions>
      <!-- Three answers, the commonest one focused. Another end is set in the session's own box, or when it is logged later -->
      <div class="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end">
        <Button variant="ghost" size="md" label="Still working" data-still-working @click="$emit('still-working')">Still working</Button>
        <Button v-if="canLog" variant="subtle" size="md" :label="'Log until ' + endLabel" data-ended-log @click="$emit('log')">Log until {{ endLabel }}</Button>
        <Button v-else variant="subtle" size="md" label="Change the end" data-ended-adjust @click="$emit('adjust')">Change the end</Button>
        <Button variant="solid" size="md" label="Start new" data-autofocus data-start-new @click="$emit('start-new')">Start new</Button>
      </div>
    </template>
  </f-dialog>
</template>

<script>
import { momentLabel, hoursMinutes } from "../../utils/clockTime.js";

export default {
  name: "SessionEndedModal",
  props: {
    modelValue: { type: Boolean, default: false },
    activeTaskLabel: { type: String, default: "" },
    startMs: { type: Number, default: 0 },
    endMs: { type: Number, default: 0 },
  },
  emits: ["update:modelValue", "log", "adjust", "still-working", "start-new"],
  computed: {
    minutes() { return Math.floor(Math.max(0, this.endMs - this.startMs) / 60000); },
    // No activity since the start: there is no stretch to log until the person says when it ended
    canLog() { return this.minutes >= 1; },
    endLabel() { return this.endMs ? momentLabel(this.endMs) : ""; },
    lengthText() { return this.minutes ? hoursMinutes(this.minutes) : "less than a minute"; },
  },
};
</script>
