<template>
  <!-- Two projects worked in the same stretch: the entry's own time is divided between them.
       What the others take comes off the first, so the parts always add up to what was worked. -->
  <f-dialog
    :model-value="modelValue"
    title="Split between projects"
    :subtitle="subtitle"
    size="md"
    z-index="z-[60]"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <form ref="form" class="space-y-4" novalidate @submit.prevent="save">
      <fieldset v-for="(p, i) in parts" :key="p.key" :data-split-part="i" class="space-y-3 rounded-lg border border-outline-gray-2 p-3">
        <legend class="sr-only">Part {{ i + 1 }}</legend>
        <div class="flex items-end gap-2">
          <div class="min-w-0 flex-1">
            <p class="mb-1 text-sm font-medium text-ink-gray-8" aria-hidden="true">Project</p>
            <p v-if="i === 0 && !canNameFirst" class="truncate py-1.5 text-base text-ink-gray-9" :title="ownLabel">{{ ownLabel }}</p>
            <Combobox v-else open-on-click variant="outline" size="md" v-model="p.project" :options="optionsFor(i)" placeholder="Choose a project" :aria-label="'Project for part ' + (i + 1)" />
          </div>
          <div class="w-24 shrink-0">
            <p class="mb-1 text-sm font-medium text-ink-gray-8" aria-hidden="true">Minutes</p>
            <p v-if="i === 0" class="py-1.5 text-base tabular-nums text-ink-gray-9" data-split-rest>{{ shares[0] }}</p>
            <TextInput v-else type="number" variant="outline" size="md" min="1" :max="total" step="1" :model-value="p.minutes" :aria-label="'Minutes for part ' + (i + 1)" @update:model-value="setMinutes(p, $event)" />
          </div>
          <Button v-if="i > 1" variant="ghost" size="md" icon="x" :label="'Remove part ' + (i + 1)" @click="remove(i)" />
        </div>
        <p v-if="valid" class="text-sm tabular-nums text-ink-gray-7">{{ timeText(i) }}</p>
        <Textarea v-model="p.notes" variant="outline" :rows="2" placeholder="What did you do for this project?" :aria-label="'What you did, part ' + (i + 1)" />
      </fieldset>

      <Button v-if="parts.length < maxParts" variant="ghost" size="md" icon-left="plus" label="Add another project" data-split-add @click="add">Add another project</Button>
      <p v-if="error" role="alert" class="text-sm text-ink-red-4">{{ error }}</p>
    </form>

    <template #actions>
      <div class="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end">
        <Button variant="ghost" size="md" label="Cancel" :disabled="saving" @click="$emit('update:modelValue', false)">Cancel</Button>
        <Button variant="solid" size="md" label="Split time" data-split-save :loading="saving" @click="save">Split time</Button>
      </div>
    </template>
  </f-dialog>
</template>

<script>
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";
import { clock, hoursMinutes, whenLine } from "../../utils/clockTime.js";
import { entryMinutes, evenShares, firstShare, shareTimes } from "../../utils/splitMinutes.js";

const MAX_PARTS = 6;
let nextKey = 0;

export default {
  name: "SplitSessionDialog",
  props: {
    modelValue: { type: Boolean, default: false },
    // The saved entry and the block it sits in
    session: { type: Object, default: () => ({}) },
    block: { type: Object, default: () => ({}) },
  },
  emits: ["update:modelValue", "split"],
  setup() {
    return useWorkstationContext(["postJSON", "comboboxProjectOptions"]);
  },
  data() {
    return { parts: [], byHand: false, saving: false, error: "", maxParts: MAX_PARTS };
  },
  computed: {
    total() { return entryMinutes(this.session.hours); },
    subtitle() { return whenLine(this.session.session_date, this.session.from_time, this.session.to_time); },
    ownLabel() { return this.block.project_name || this.block.project || "No project"; },
    // An entry with no project takes one here, unless other entries share its work block
    canNameFirst() { return !this.block.project && !(this.block.entries > 1); },
    shares() {
      const others = this.parts.slice(1).map((p) => Number(p.minutes) || 0);
      return [firstShare(this.total, others), ...others];
    },
    valid() { return this.shares.every((m) => Number.isInteger(m) && m >= 1); },
    times() { return shareTimes(this.session.from_time, this.session.to_time, this.shares); },
  },
  watch: {
    modelValue(open) { if (open) this.reset(); },
  },
  methods: {
    part(project = "") { return { key: ++nextKey, project, minutes: 0, notes: this.session.notes || "" }; },
    reset() {
      this.error = "";
      this.byHand = false;
      this.parts = [this.part(this.block.project || ""), this.part()];
      this.shareEvenly();
    },
    shareEvenly() {
      const even = evenShares(this.total, this.parts.length);
      this.parts.forEach((p, i) => { p.minutes = even[i]; });
    },
    // Even until the person sets a share; after that their numbers stay
    setMinutes(p, v) { this.byHand = true; p.minutes = v === "" ? "" : Number(v); },
    add() {
      this.parts.push(this.part());
      if (!this.byHand) this.shareEvenly();
      else this.parts[this.parts.length - 1].minutes = Math.max(1, Math.floor(this.shares[0] / 2));
      this.focusPart(this.parts.length - 1);
    },
    remove(i) {
      this.parts.splice(i, 1);
      if (!this.byHand) this.shareEvenly();
      this.focusPart(i - 1);
    },
    focusPart(i) {
      this.$nextTick(() => {
        const el = this.$refs.form && this.$refs.form.querySelector(`[data-split-part="${i}"] input`);
        if (el) el.focus();
      });
    },
    // A project is in the split once
    optionsFor(i) {
      const taken = this.parts.filter((_, j) => j !== i).map((p) => p.project).filter(Boolean);
      return this.comboboxProjectOptions.filter((o) => o.value && !taken.includes(o.value));
    },
    timeText(i) { const [a, b] = this.times[i]; return `${clock(a)} to ${clock(b)}, ${hoursMinutes(this.shares[i])}`; },
    async save() {
      if (this.saving) return;
      this.error = "";
      if (this.parts.some((p, i) => i && !p.project)) { this.error = "Choose a project for each part."; return; }
      if (!this.valid) { this.error = `Give each project at least a minute, ${hoursMinutes(this.total)} in all.`; return; }
      this.saving = true;
      try {
        const res = await this.postJSON("split_work_session", {
          session_name: this.session.name,
          parts: this.parts.map((p, i) => ({ project: p.project || "", minutes: this.shares[i], notes: p.notes })),
        });
        this.$emit("split", res);
        this.$emit("update:modelValue", false);
      } catch (e) {
        this.error = "Not split. " + ((e && e.message) || "Try again.");
      } finally {
        this.saving = false;
      }
    },
  },
};
</script>
