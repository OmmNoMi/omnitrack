<template>
  <section
    class="rounded-2xl border px-4 py-3.5 flex items-center justify-between gap-3 flex-wrap"
    :class="isDarkMode ? 'bg-[#1E1F22] border-gray-800' : 'bg-white border-gray-200 shadow-xs'"
    aria-label="Team Meet"
  >
    <div class="flex items-center gap-3 min-w-0">
      <div
        class="w-9 h-9 rounded-xl flex items-center justify-center shrink-0"
        :class="virtualRoom.participants.length > 0 ? 'bg-green-500/15 text-green-600 dark:text-green-400' : 'bg-blue-500/10 text-blue-600 dark:text-blue-400'"
      >
        <FeatherIcon name="video" class="w-4 h-4" />
      </div>
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h3 class="text-sm font-semibold truncate" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
            {{ virtualRoom.room_name || 'Team Meet' }}
          </h3>
          <span
            v-if="virtualRoom.participants.length > 0"
            class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-green-500/15 text-green-700 dark:text-green-300 shrink-0"
          >
            <span class="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse"></span>
            {{ virtualRoom.participants.length }} online
          </span>
          <span
            v-if="virtualRoom.upcoming_meets && virtualRoom.upcoming_meets.length > 0"
            class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-blue-500/15 text-blue-700 dark:text-blue-300 shrink-0"
          >
            {{ virtualRoom.upcoming_meets.length }} scheduled
          </span>
        </div>
        <p class="text-xs truncate" :class="isDarkMode ? 'text-gray-400' : 'text-gray-600'">
          <template v-if="virtualRoom.participants.length > 0">
            {{ virtualRoom.participants.map(p => p.full_name).slice(0, 3).join(', ') }}
            <span v-if="virtualRoom.participants.length > 3"> +{{ virtualRoom.participants.length - 3 }} more</span>
          </template>
          <template v-else-if="virtualRoom.upcoming_meets && virtualRoom.upcoming_meets.length > 0">
            Next: {{ virtualRoom.upcoming_meets[0].title }}, {{ whenLine(virtualRoom.upcoming_meets[0].work_date, virtualRoom.upcoming_meets[0].start_time) }}
          </template>
          <template v-else>
            Schedule a Meet or hop in anytime for a quick huddle.
          </template>
        </p>
      </div>
    </div>

    <div class="flex items-center gap-2 shrink-0">
      <Button
        variant="subtle"
        size="sm"
        :label="virtualRoom.active_huddle ? 'Open huddle' : 'Schedule'"
        @click="showVirtualRoomModal = true"
      />
      <Button
        v-if="virtualRoom.room_url"
        variant="solid"
        theme="blue"
        size="sm"
        class="enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
        icon-left="video"
        label="Join Meet"
        @click="joinVirtualRoom(true)"
      >
        {{ virtualRoom.is_in_room ? 'Open Meet' : 'Join Meet' }}
      </Button>
    </div>
  </section>
</template>

<script>
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";
import { whenLine } from "../../utils/clockTime.js";

export default {
  name: "DashboardVirtualRoomCard",
  setup() {
    const {
      isDarkMode,
      virtualRoom,
      showVirtualRoomModal,
      joinVirtualRoom,
    } = useWorkstationContext([
      "isDarkMode",
      "virtualRoom",
      "showVirtualRoomModal",
      "joinVirtualRoom",
    ]);
    return {
      whenLine,
      isDarkMode,
      virtualRoom,
      showVirtualRoomModal,
      joinVirtualRoom,
    };
  },
};
</script>
