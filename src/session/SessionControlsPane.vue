<template>
  <div class="lg:col-span-5 flex flex-col gap-4">
    <!-- An entry by hand: the clock's place says when the work was done, in the clock's own
         face, and its buttons are Cancel and Add session where Discard, Adjust and Stop sit.
         A blue wash, not the live red: nothing is recording. -->
    <section
      v-if="isEntry"
      class="rounded-2xl px-4 py-4 border space-y-4 bg-gradient-to-br from-blue-50 via-white to-blue-50 border-blue-100 dark:from-blue-950/40 dark:via-[#1E1F22] dark:to-blue-950/30 dark:border-blue-900/40"
      aria-label="When you worked"
    >
      <div class="flex items-center justify-between gap-3 flex-wrap">
        <div class="font-mono text-3xl sm:text-4xl font-semibold tracking-tight tabular-nums leading-none text-gray-900 dark:text-white">
          <span aria-hidden="true">{{ entryLength }}</span><span class="sr-only">Length {{ entryLengthWords }}</span>
        </div>
        <div
          ref="toolbarRef"
          class="flex items-center gap-1.5 shrink-0 ml-auto"
          role="toolbar"
          aria-orientation="horizontal"
          aria-label="Entry actions"
          @keydown="onToolbarKey"
        >
          <Button
            data-session-tool
            :tabindex="activeToolIndex === 0 || !entryCanSave ? 0 : -1"
            variant="ghost"
            label="Cancel"
            tooltip="Esc"
            aria-keyshortcuts="Escape"
            @click="emit('cancel')"
          >Cancel</Button>
          <Button
            data-session-tool
            :tabindex="activeToolIndex === 1 ? 0 : -1"
            variant="solid"
            theme="blue"
            :class="[DISABLED_SOLID, 'enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white']"
            :label="entrySaveLabel"
            :tooltip="(modKey || '⌘') + 'Enter'"
            aria-keyshortcuts="Control+Enter Meta+Enter"
            :loading="isSaving"
            :disabled="!entryCanSave"
            @click="entrySave"
          >{{ entrySaveLabel }}</Button>
        </div>
      </div>
      <DayTimeFields
        v-model:date="entry.session_date"
        v-model:start="entry.from_time"
        v-model:end="entry.to_time"
        day-label="Worked on"
        time-label="From – to"
        :day-offsets="dayOffsets"
        :is-dark-mode="isDarkMode"
        quick-adjust
        :scheduled-start="trackerBoundBlock ? trackerBoundBlock.start_time : ''"
      />
      <!-- Why it cannot be saved, inside the box that keeps what was typed: a day outside the
           logging window or a closed payroll period, time not worked yet (the clock is how time
           ahead gets logged), or the server's refusal. Never a toast behind it. -->
      <p v-if="entryRefusal" class="text-sm text-red-700 dark:text-red-200" role="alert">{{ entryRefusal }}</p>
    </section>

    <!-- Adjust: the running session's own times, where its clock is. Its buttons stand where
         Discard, Adjust and Stop sit, and nothing else in the box changes: the Log, the tasks,
         Project and Activity stay the session's. Never a second form for the same session:
         one with its own "What did you get done?" read as a work block's. -->
    <section
      v-else-if="liveAdjust"
      ref="adjustRef"
      class="rounded-2xl px-4 py-4 border space-y-4 bg-gradient-to-br from-red-50 via-white to-blue-50 border-red-100 dark:from-red-950/40 dark:via-[#1E1F22] dark:to-blue-950/30 dark:border-red-900/40"
      aria-label="Adjust this session's times"
      @keydown.esc.capture="onAdjustEscape"
    >
      <div class="flex items-center justify-between gap-3 flex-wrap">
        <div class="min-w-0">
          <div class="font-mono text-3xl sm:text-4xl font-semibold tracking-tight tabular-nums leading-none text-gray-900 dark:text-white">
            <span aria-hidden="true">{{ adjustLength }}</span><span class="sr-only">Length {{ adjustLengthWords }}</span>
          </div>
          <p class="mt-1.5 text-xs text-gray-700 dark:text-gray-300">Started {{ liveAdjust.started_at }} · still running</p>
        </div>
        <div
          ref="toolbarRef"
          class="flex items-center gap-1.5 shrink-0 ml-auto"
          role="toolbar"
          aria-orientation="horizontal"
          aria-label="Adjust actions"
          @keydown="onToolbarKey"
        >
          <Button
            data-session-tool
            :tabindex="activeToolIndex === 0 ? 0 : -1"
            variant="ghost"
            label="Cancel"
            tooltip="Esc"
            aria-keyshortcuts="Escape"
            @click="cancelLiveAdjust"
          >Cancel</Button>
          <Button
            data-session-tool
            :tabindex="activeToolIndex === 1 ? 0 : -1"
            variant="subtle"
            label="Keep running"
            tooltip="Use the new start, keep the clock going"
            @click="keepSessionRunning"
          >Keep running</Button>
          <Button
            data-session-tool
            :tabindex="activeToolIndex === 2 ? 0 : -1"
            variant="solid"
            theme="red"
            label="Stop and log"
            :tooltip="'Stop at the end time · ' + (modKey || '⌘') + 'S'"
            aria-keyshortcuts="Control+S Meta+S"
            :disabled="adjustAhead || !(adjustMins > 0)"
            :class="DISABLED_SOLID"
            @click="stopAndLogSession"
          >Stop and log</Button>
        </div>
      </div>
      <DayTimeFields
        v-model:date="liveAdjust.session_date"
        v-model:start="liveAdjust.from_time"
        v-model:end="liveAdjust.to_time"
        day-label="Started on"
        time-label="Start – end"
        :day-offsets="[0, -1]"
        :last-edit="liveAdjust.last_edit || ''"
        :is-dark-mode="isDarkMode"
        :is-live="true"
        :cap-to-now="true"
        quick-adjust
        :scheduled-start="trackerBoundBlock ? trackerBoundBlock.start_time : ''"
      />
      <!-- Time not worked yet cannot be logged; Keep running is how the clock goes on -->
      <p v-if="adjustAhead" class="text-sm text-red-700 dark:text-red-200" role="alert">The end is after now. Keep running, or pick an earlier end.</p>
    </section>

    <!-- The clock: a soft red-to-blue wash marks it as live without shouting -->
    <section
      v-else
      class="rounded-2xl px-4 py-4 border bg-gradient-to-br from-red-50 via-white to-blue-50 border-red-100 dark:from-red-950/40 dark:via-[#1E1F22] dark:to-blue-950/30 dark:border-red-900/40"
      aria-label="Session clock"
    >
      <div class="flex items-center justify-between gap-3 flex-wrap">
        <div class="min-w-0">
          <div class="font-mono text-3xl sm:text-4xl font-semibold tracking-tight tabular-nums leading-none text-gray-900 dark:text-white" role="timer" aria-label="Elapsed time">{{ formattedDuration }}</div>
          <!-- The start is the defensible fact on a timesheet, so it stays visible -->
          <p v-if="sessionStart" class="mt-1.5 text-xs text-gray-700 dark:text-gray-300">Started {{ sessionStart.date }} · {{ sessionStart.time }}</p>
        </div>

        <div
          ref="toolbarRef"
          class="flex items-center gap-2 shrink-0 ml-auto"
          role="toolbar"
          aria-orientation="horizontal"
          aria-label="Session controls"
          @keydown="onToolbarKey"
        >
          <Button
            data-session-tool
            :class="TOOL_SQUARE"
            :tabindex="activeToolIndex === 0 ? 0 : -1"
            :variant="discardConfirm ? 'solid' : 'ghost'"
            :theme="discardConfirm ? 'red' : 'gray'"
            icon-left="trash-2"
            :tooltip="(discardConfirm ? 'Press again' : 'Discard') + ' · ' + (modKey || '⌘') + 'D'"
            :label="discardConfirm ? 'Press again to discard' : 'Discard without saving'"
            @click="emit('discard')"
          >
            <span class="hidden min-[480px]:inline">{{ discardConfirm ? 'Discard?' : 'Discard' }}</span>
          </Button>
          <Button
            data-session-tool
            :class="TOOL_SQUARE"
            :tabindex="activeToolIndex === 1 ? 0 : -1"
            variant="subtle"
            icon-left="clock"
            :tooltip="'Adjust start or end · ' + (modKey || '⌘') + 'E'"
            label="Adjust start or end time"
            @click="emit('adjust')"
          >
            <span class="hidden min-[480px]:inline">Adjust</span>
          </Button>
          <Button
            data-session-tool
            :class="TOOL_SQUARE"
            :tabindex="activeToolIndex === 2 ? 0 : -1"
            variant="solid"
            theme="red"
            icon-left="square"
            :tooltip="'Stop and save · ' + (modKey || '⌘') + 'S'"
            label="Stop the session"
            @click="emit('stop')"
          >
            <span class="hidden min-[480px]:inline">Stop</span>
          </Button>
        </div>
        <div class="flex items-center justify-end gap-1.5 mt-1.5">
          <Button
            variant="ghost"
            size="sm"
            icon-left="pause-circle"
            tooltip="Park session & fill details later"
            label="Park session"
            @click="parkCurrentSession"
          >
            <span>Park</span>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            icon-left="repeat"
            tooltip="Park current & start an urgent task"
            label="Park and switch"
            @click="openParkSwitch"
          >
            <span>Park &amp; Switch</span>
          </Button>
        </div>
      </div>
    </section>

    <!-- Bound planned block: one line; the rest is in the hover title -->
    <div
      v-if="trackerBoundBlock"
      class="flex items-center gap-2 rounded-xl px-3 py-2 bg-blue-50 dark:bg-blue-950/40"
    >
      <FeatherIcon name="link-2" class="w-4 h-4 shrink-0 text-blue-700 dark:text-blue-300" aria-hidden="true" />
      <p class="min-w-0 flex-1 truncate text-sm text-blue-950 dark:text-blue-100" :title="[trackerBoundBlock.name, connectedTaskName, currentProjectLabel, trackerBoundBlock.work_date, trackerBoundBlock.task_nature, trackerBoundBlock.duration_hours ? trackerBoundBlock.duration_hours + 'h planned' : '', trackerBoundBlock.actual_hours ? trackerBoundBlock.actual_hours + 'h logged' : ''].filter(Boolean).join(' · ')">
        Logging to <span class="font-semibold">{{ blockTitle(trackerBoundBlock) }}</span>
      </p>
      <span class="shrink-0 text-xs tabular-nums text-blue-900 dark:text-blue-200">{{ formatCleanTime(trackerBoundBlock.start_time) }}–{{ formatCleanTime(trackerBoundBlock.end_time) }}</span>
      <Button v-if="!isEntry" variant="ghost" size="sm" icon="x" label="Unbind from this planned block" tooltip="Unbind" @click="emit('unbind-block')" />
    </div>

    <!-- What this session is for: the same task list a block shows, so a task is ticked,
         edited or moved through its workflow the same way everywhere (tasksBlock, SessionBox).
         Here only with one column; with two they sit under the Log (SessionLogPane). -->
    <BlockTasksSection v-if="tasksBlock && !tasksUnderLog" :block="tasksBlock" :is-dark-mode="isDarkMode" />

    <!-- Project & activity: searchable frappe-ui Comboboxes. frappe-ui gives a Combobox
         trigger a fixed width, so each one is stretched to its column or it spills out. -->
    <!-- An entry on a block takes the block's project and activity, so it asks only without one -->
    <div v-if="!isEntry || !trackerBoundBlock" class="grid grid-cols-2 gap-2.5 [&_[data-slot=trigger]]:w-full">
      <div class="min-w-0">
        <span class="block text-xs font-medium mb-1.5 text-gray-800 dark:text-gray-200">Project</span>
        <Combobox
          open-on-click
          :model-value="projectComboValue"
          :options="projectComboOptions"
          placeholder="Search projects"
          aria-label="Project"
          @update:model-value="pickProject"
        />
      </div>
      <div class="min-w-0">
        <span class="block text-xs font-medium mb-1.5 text-gray-800 dark:text-gray-200">Activity</span>
        <Combobox
          open-on-click
          :model-value="natureComboValue"
          :options="natureComboOptions"
          placeholder="Search activity types"
          aria-label="Activity nature"
          @update:model-value="pickNature"
        />
      </div>
    </div>
  </div>
</template>

<script>
import { computed, nextTick, ref, watch } from 'vue';
import { handFocus } from '../utils/focusHandOff.js';
import { Button, Combobox, FeatherIcon } from 'frappe-ui';
import BlockTasksSection from '../drawers/BlockTasksSection.vue';
import DayTimeFields from '../components/common/DayTimeFields.vue';
import { useSessionContext } from './useSessionContext.js';
import { useWorkstationContext } from '../composables/useWorkstationContext.js';
import { blockTitle } from '../utils/blockTitle.js';
import { DISABLED_SOLID } from '../utils/sessionFrame.js';
import { spanMins, durationLabel } from '../utils/clockTime.js';
import { entryEndMs } from '../utils/timesheetEntry.js';
import { popoverOpen } from '../utils/popover.js';

// Under 480px the toolbar buttons are icon only. Square them up with 40px touch targets
// (w-10 h-10) and prominent 24px icons, removing the hidden label gap so icons stay centered.
const TOOL_SQUARE = 'max-[479px]:!w-10 max-[479px]:!h-10 max-[479px]:!px-0 max-[479px]:!gap-0 max-[479px]:rounded-lg max-[479px]:[&_svg]:!w-6 max-[479px]:[&_svg]:!h-6';

export default {
  name: 'SessionControlsPane',
  components: { BlockTasksSection, Button, Combobox, DayTimeFields, FeatherIcon },
  methods: { blockTitle },
  setup() {
    const ws = useWorkstationContext(['cancelLiveAdjust', 'keepSessionRunning', 'liveAdjust', 'stopAndLogSession', 'parkCurrentSession', 'showParkSwitchModal']);
    const box = useSessionContext(['activeToolIndex', 'isEntry', 'toolbarRef']);
    const adjustRef = ref(null);
    const adjustMins = computed(() => (ws.liveAdjust.value ? spanMins(ws.liveAdjust.value.from_time, ws.liveAdjust.value.to_time) : 0));
    // The clock's own face, as an entry shows it
    const adjustLength = computed(() => {
      const m = Math.max(0, adjustMins.value);
      return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}:00`;
    });
    const adjustLengthWords = computed(() => (adjustMins.value > 0 ? durationLabel(adjustMins.value) : 'No time yet'));
    const adjustAhead = computed(() => {
      const f = ws.liveAdjust.value;
      if (!f || !(adjustMins.value > 0)) return false;
      return entryEndMs(f.session_date, f.from_time, adjustMins.value) > Date.now() + 60000;
    });
    // One Escape, one step back: an open time or day list closes first, then the times. Caught on
    // the way down, because frappe-ui's TimePicker takes every Escape: it blurs its field, focus
    // falls to the page and the times stay open. It still closes its own open list, and the
    // field it blurred gets focus back.
    const onAdjustEscape = (e) => {
      if (e.defaultPrevented) return;
      if (popoverOpen()) {
        const field = e.target;
        setTimeout(() => { if (document.activeElement === document.body && field.isConnected) field.focus(); });
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      ws.cancelLiveAdjust();
    };
    // Focus goes where the work is: the start time on open (the end, when an end was suggested),
    // back to Adjust on close. handFocus keeps it there when a closing dialog takes it back.
    if (!box.isEntry.value) {
      watch(() => !!ws.liveAdjust.value, (open) => {
        const hadFocus = () => {
          const a = document.activeElement;
          return !a || a === document.body || !!(box.toolbarRef.value && box.toolbarRef.value.closest('.frappe-ui-session-hud')?.contains(a));
        };
        const inBox = hadFocus();
        nextTick(() => {
          if (open) {
            box.activeToolIndex.value = 2;
            const wantsEnd = ws.liveAdjust.value && ws.liveAdjust.value.focus === 'end';
            handFocus(() => {
              // The day, the start, the end
              const inputs = adjustRef.value ? adjustRef.value.querySelectorAll('input') : [];
              return (wantsEnd ? inputs[2] : inputs[1]) || inputs[0];
            });
          } else if (inBox && box.toolbarRef.value) {
            const adjust = box.toolbarRef.value.querySelectorAll('[data-session-tool]')[1];
            if (adjust) { box.activeToolIndex.value = 1; adjust.focus(); }
          }
        });
      });
    }
    return {
      TOOL_SQUARE,
      DISABLED_SOLID,
      adjustRef,
      adjustMins,
      adjustLength,
      adjustLengthWords,
      adjustAhead,
      onAdjustEscape,
      ...ws,
      ...useSessionContext([
        'activeToolIndex',
        'connectedTaskName',
        'currentProjectLabel',
        'dayOffsets',
        'discardConfirm',
        'emit',
        'entry',
        'entryAhead',
        'entryAheadText',
        'entryRefusal',
        'entryCanSave',
        'entryLength',
        'entryLengthWords',
        'entrySave',
        'entrySaveLabel',
        'formatCleanTime',
        'formattedDuration',
        'isDarkMode',
        'isEntry',
        'isSaving',
        'modKey',
        'natureComboOptions',
        'natureComboValue',
        'onToolbarKey',
        'pickNature',
        'pickProject',
        'projectComboOptions',
        'projectComboValue',
        'sessionStart',
        'tasksBlock',
        'tasksUnderLog',
        'toolbarRef',
        'trackerBoundBlock',
      ]),
      parkCurrentSession: ws.parkCurrentSession,
      openParkSwitch: () => { ws.showParkSwitchModal.value = true; },
    };
  },
};
</script>
