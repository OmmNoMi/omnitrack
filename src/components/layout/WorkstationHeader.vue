<template>
  <header
    class="sticky top-0 z-40 border-b px-3 sm:px-6 py-2.5 flex items-center justify-between gap-2 sm:gap-4 transition-colors duration-200 shrink-0"
    :class="isDarkMode ? 'bg-[#1E1F22] border-gray-800' : 'bg-white border-gray-200 shadow-xs'"
  >
    <!-- Authentic Brand Identity -->
    <div class="flex items-center gap-2.5 sm:gap-3 min-w-0">
      <button
        type="button"
        class="focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-xl shrink-0 transition-transform active:scale-95"
        aria-label="OmniTrack workstation dashboard"
        @click="$emit('go-dashboard')"
      >
        <img
          src="/assets/omnitrack/icons/desktop_icons/solid/omnitrack.svg"
          alt=""
          aria-hidden="true"
          class="w-8 h-8 sm:w-9 sm:h-9 rounded-xl shadow-xs object-contain shrink-0"
        />
      </button>
      <div class="flex items-center gap-2 min-w-0">
        <span class="font-semibold text-lg sm:text-xl sm:font-semibold tracking-tight truncate" :class="isDarkMode ? 'text-white' : 'text-gray-900'">
          OmniTrack
        </span>
        <Badge v-if="isClient" theme="blue" variant="subtle">Client Portal</Badge>
      </div>
    </div>

    <!-- Header Controls: team room, Stopwatch & Menu (Pure Frappe UI) -->
    <div class="flex items-center gap-1.5 sm:gap-2 shrink-0">
      <!-- Virtual Co-Working Room / Active Huddle pill: compact icon+count on mobile, Room/Huddle on desktop -->
      <Button
        v-if="!isClient"
        variant="subtle"
        :theme="activeHuddleCountdown ? 'blue' : (virtualRoomInRoom ? 'green' : 'gray')"
        icon-left="video"
        :label="virtualRoomLabel"
        :tooltip="virtualRoomTooltip"
        class="!px-2 sm:!px-2.5 shrink-0"
        :class="activeHuddleCountdown ? '!text-blue-700 dark:!text-blue-300' : (virtualRoomInRoom ? '!text-green-700 dark:!text-green-300' : '')"
        @click="$emit('open-virtual-room')"
      >
        <template #prefix>
          <span
            class="w-2 h-2 rounded-full inline-block shrink-0"
            :class="activeHuddleCountdown ? 'bg-blue-500 animate-pulse' : (virtualRoomCount > 0 ? 'bg-green-500 animate-pulse' : 'bg-gray-400')"
            aria-hidden="true"
          ></span>
        </template>
        <span class="hidden sm:inline mr-1 text-xs font-medium">{{ activeHuddleCountdown ? 'Huddle ·' : 'Room' }}</span>
        <span v-if="activeHuddleCountdown" class="text-xs font-mono tabular-nums font-semibold">
          {{ activeHuddleCountdown }}
        </span>
        <span v-else-if="virtualRoomCount > 0" class="text-xs font-mono tabular-nums font-semibold">
          {{ virtualRoomCount }}
        </span>
      </Button>

      <!-- Header stopwatch: click (or Shift+S) elevates to the session timesheet in full focus -->
      <Button
        v-if="!isClient"
        :variant="isTracking && isSessionElevated ? 'solid' : 'subtle'"
        :theme="isTracking ? (isSessionElevated ? 'blue' : 'red') : 'gray'"
        class="font-mono tabular-nums"
        :class="isTracking && !isSessionElevated ? '!text-red-700 dark:!text-red-300' : ''"
        :icon-right="isTracking && !isSessionElevated ? 'maximize-2' : undefined"
        :label="stopwatchHint"
        :tooltip="stopwatchTip"
        @click="$emit('toggle-focus')"
      >
        <template #prefix>
          <span
            class="w-2 h-2 rounded-full inline-block"
            :class="isTracking ? (isSessionElevated ? 'bg-white animate-pulse' : 'bg-red-500 pulse-record') : 'bg-gray-500'"
            aria-hidden="true"
          ></span>
        </template>
        {{ formattedTime }}
      </Button>

      <!-- Notifications: one quiet icon until the user decides; "blocked" lives in the menu -->
      <Button
        v-if="notificationPermission === 'default'"
        variant="ghost"
        icon="bell"
        label="Enable alerts"
        tooltip="Enable alerts"
        @click="$emit('enable-notifications')"
      />

      <!-- App menu -->
      <Dropdown :options="menuItems" align="end">
        <Button variant="ghost" icon="menu" label="Menu" />
      </Dropdown>
    </div>
  </header>
</template>

<script>
export default {
  name: "WorkstationHeader",
  props: {
    isDarkMode: { type: Boolean, default: false },
    isClient: { type: Boolean, default: false },
    isTracking: { type: Boolean, default: false },
    isSessionElevated: { type: Boolean, default: false },
    formattedTime: { type: String, default: "00:00:00" },
    notificationPermission: { type: String, default: "default" },
    headerMenuItems: { type: Array, default: () => [] },
    hasProjects: { type: Boolean, default: false },
    virtualRoomCount: { type: Number, default: 0 },
    virtualRoomInRoom: { type: Boolean, default: false },
    virtualRoomName: { type: String, default: "Co-Work Room" },
    activeHuddleCountdown: { type: String, default: "" }
  },
  emits: ["go-dashboard", "toggle-focus", "open-raven", "enable-notifications", "navigate", "open-virtual-room"],
  computed: {
    virtualRoomLabel() {
      return this.virtualRoomCount > 0 ? `${this.virtualRoomName} (${this.virtualRoomCount} active)` : this.virtualRoomName;
    },
    virtualRoomTooltip() {
      return this.virtualRoomCount > 0
        ? `${this.virtualRoomName} · ${this.virtualRoomCount} in room`
        : `${this.virtualRoomName} · Join`;
    },
    // Raven is reached from the menu, keeping the header to the clock and the menu
    menuItems() {
      // Pages the bottom bar has no room for, first and apart from the actions
      const pages = [
        ...(this.hasProjects ? [{ label: "Projects", icon: "briefcase", onClick: () => this.$emit("navigate", "projects") }] : []),
        { label: "TimeLog", icon: "clock", onClick: () => this.$emit("navigate", "timesheets") },
      ];
      return [
        { group: "Go to", hideLabel: true, items: pages },
        { label: "Raven chat", icon: "message-circle", onClick: () => this.$emit("open-raven") },
        // Desk is where the rest of Frappe lives; client-portal users have no Desk access
        ...(this.isClient ? [] : [{ label: "OmniTrack Desk", icon: "grid", onClick: () => { window.location.href = "/desk/omnitrack"; } }]),
        ...this.headerMenuItems
      ];
    },
    stopwatchHint() {
      if (!this.isTracking) return "Start session (Shift+S)";
      return this.isSessionElevated ? "Minimize full focus (Shift+S / Esc)" : "Full focus (Shift+S)";
    },
    // Tooltips stay a few words: the action plus its shortcut, nothing the button already shows.
    stopwatchTip() {
      if (!this.isTracking) return "Start · Shift+S";
      return this.isSessionElevated ? "Minimize · Esc" : "Full focus · Shift+S";
    }
  }
};
</script>
