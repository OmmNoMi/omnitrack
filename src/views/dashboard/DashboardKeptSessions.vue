<template>
  <!-- Sessions put aside to start the next one. They come first: nothing here is logged yet, and
       the longer one waits the less is remembered of it. -->
  <section
    class="rounded-2xl border"
    :class="isDarkMode ? 'bg-[#1E1F22] border-gray-800' : 'bg-white border-gray-200'"
    aria-labelledby="kept-sessions-title"
    data-kept-sessions
  >
    <h2 id="kept-sessions-title" ref="title" tabindex="-1" class="px-4 pt-3 text-sm font-semibold outline-none" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
      Not logged yet
    </h2>
    <ul class="divide-y" :class="isDarkMode ? 'divide-gray-800' : 'divide-gray-200'">
      <li v-for="row in rows" :key="row.session.startTime" class="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="text-sm font-medium truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">{{ row.title }}</p>
          <p class="text-xs tabular-nums" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">{{ row.when }}</p>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <Button
            :variant="row.asked ? 'solid' : 'ghost'"
            :theme="row.asked ? 'red' : 'gray'"
            :label="(row.asked ? 'Press again to discard ' : 'Discard ') + row.title"
            data-kept-discard
            @click="discard(row.session)"
          >{{ row.asked ? 'Press again to discard' : 'Discard' }}</Button>
          <Button variant="solid" theme="blue" :label="'Log ' + row.title" data-kept-log @click="logKeptSession(row.session)">Log</Button>
        </div>
      </li>
    </ul>
  </section>
</template>

<script>
import { nextTick } from 'vue';
import { useWorkstationContext } from '../../composables/useWorkstationContext.js';
import { keptEntryForm } from '../../composables/useWorkstationKeptSessions.js';
import { whenLine, momentLabel } from '../../utils/clockTime.js';

export default {
  name: 'DashboardKeptSessions',
  setup() {
    return useWorkstationContext(['discardKeptSession', 'isDarkMode', 'keptDiscardAsked', 'keptSessions', 'logKeptSession', 'projects']);
  },
  computed: {
    rows() {
      return this.keptSessions.map((session) => {
        const f = keptEntryForm(session);
        const project = (this.projects || []).find((p) => p.name === f.project);
        const projectName = f.project ? (project && project.project_name) || f.project : '';
        return {
          session,
          title: f.block_title || f.log[0] || projectName || 'Session without a title',
          when: [f.to_time ? whenLine(f.session_date, f.from_time, f.to_time) : 'Started ' + momentLabel(Number(session.startTime)), projectName].filter(Boolean).join(' · '),
          asked: this.keptDiscardAsked === session.startTime,
        };
      });
    },
  },
  methods: {
    // The row goes with the button that was pressed: focus moves to this heading,
    // or to the day's when that was the last one and this card is gone
    async discard(session) {
      await this.discardKeptSession(session);
      if (this.keptDiscardAsked) return;
      await nextTick();
      const next = this.$refs.title || document.querySelector('[data-day-title]');
      if (next) next.focus();
    },
  },
};
</script>
