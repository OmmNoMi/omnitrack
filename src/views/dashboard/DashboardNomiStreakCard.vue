<template>
  <section
    v-if="nomiStreak.show_nomi_streak"
    class="rounded-2xl border px-4 py-3.5 flex items-center justify-between gap-4 flex-wrap"
    :class="cardThemeClass"
    aria-label="Nomi Daily Work Streak"
  >
    <div class="flex items-center gap-3.5 min-w-0 flex-1">
      <!-- Custom Animated SVG "Nomi" Mini Robot Pet (evolves across Tiers 0-4 & Holiday) -->
      <div
        class="w-14 h-14 rounded-2xl flex items-center justify-center shrink-0 relative overflow-hidden"
        :class="[
          nomiStreak.tier >= 3 ? 'nomi-hover' : '',
          isDarkMode ? 'bg-[#141518]' : 'bg-white/90 border border-gray-200'
        ]"
      >
        <svg viewBox="0 0 64 64" class="w-12 h-12" aria-hidden="true">
          <!-- Tier 4 Heroic Cape -->
          <path
            v-if="nomiStreak.tier >= 4"
            d="M18 36 L10 56 L54 56 L46 36 Z"
            fill="#673AB7"
            opacity="0.85"
          />

          <!-- Antenna -->
          <line x1="32" y1="8" x2="32" y2="16" :stroke="accentColor" stroke-width="2.5" stroke-linecap="round" />
          <circle
            cx="32"
            cy="7"
            r="3.5"
            :fill="accentColor"
            :class="nomiStreak.alive ? 'nomi-pulse' : ''"
          />

          <!-- Robot Head -->
          <rect x="16" y="16" width="32" height="24" rx="8" :fill="bodyFill" :stroke="accentColor" stroke-width="2" />

          <!-- Tier 3+ Headphones / Visor -->
          <rect v-if="nomiStreak.tier >= 3" x="12" y="22" width="4" height="12" rx="2" fill="#FBBC05" />
          <rect v-if="nomiStreak.tier >= 3" x="48" y="22" width="4" height="12" rx="2" fill="#FBBC05" />

          <!-- Eyes by State -->
          <template v-if="nomiStreak.is_holiday_or_off && !nomiStreak.fed_today">
            <!-- Holiday cozy resting eyes -->
            <path d="M22 28 Q25 31 28 28" fill="none" stroke="#34A853" stroke-width="2.2" stroke-linecap="round" />
            <path d="M36 28 Q39 31 42 28" fill="none" stroke="#34A853" stroke-width="2.2" stroke-linecap="round" />
          </template>
          <template v-else-if="!nomiStreak.alive">
            <!-- Powered down / missed day eyes -->
            <line x1="22" y1="25" x2="27" y2="30" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="27" y1="25" x2="22" y2="30" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="37" y1="25" x2="42" y2="30" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="42" y1="25" x2="37" y2="30" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
          </template>
          <template v-else-if="nomiStreak.tier >= 2">
            <!-- Happy ^_^ eyes -->
            <path d="M22 28 Q25 23 28 28" fill="none" :stroke="accentColor" stroke-width="2.4" stroke-linecap="round" />
            <path d="M36 28 Q39 23 42 28" fill="none" :stroke="accentColor" stroke-width="2.4" stroke-linecap="round" />
          </template>
          <template v-else>
            <!-- Tier 1 blinking eyes -->
            <circle cx="25" cy="27" r="2.6" :fill="accentColor" class="nomi-blink" />
            <circle cx="39" cy="27" r="2.6" :fill="accentColor" class="nomi-blink" />
          </template>

          <!-- Mouth -->
          <path
            v-if="nomiStreak.alive"
            d="M27 33 Q32 37 37 33"
            fill="none"
            :stroke="accentColor"
            stroke-width="2"
            stroke-linecap="round"
          />
          <line v-else x1="28" y1="34" x2="36" y2="34" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />

          <!-- Body -->
          <rect x="21" y="42" width="22" height="14" rx="5" :fill="bodyFill" :stroke="accentColor" stroke-width="1.8" />
          <!-- Tier 2+ Waving Arm -->
          <path
            v-if="nomiStreak.tier >= 2"
            d="M44 45 L53 37"
            :stroke="accentColor"
            stroke-width="3"
            stroke-linecap="round"
            class="nomi-wave"
          />
          <!-- Tier 4 Golden Core -->
          <circle v-if="nomiStreak.tier >= 4" cx="32" cy="49" r="3" fill="#FBBC05" />
        </svg>
      </div>

      <div class="min-w-0 flex-1 space-y-1.5">
        <div class="flex items-center gap-2 flex-wrap">
          <h3 class="text-sm font-semibold" :class="isDarkMode ? 'text-gray-100' : 'text-gray-900'">
            Nomi · {{ streakHeading }}
          </h3>
          <span
            class="px-2 py-0.5 rounded-full text-[11px] font-semibold"
            :class="badgeClass"
          >
            {{ tierLabel }}
          </span>
        </div>

        <p class="text-xs" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
          {{ statusSubtitle }}
        </p>

        <!-- Feed Nomi Progress Bar -->
        <div class="flex items-center gap-2.5 max-w-sm">
          <div class="flex-1 h-2 rounded-full overflow-hidden" :class="isDarkMode ? 'bg-gray-800' : 'bg-gray-200'">
            <div
              class="h-full rounded-full transition-all duration-500"
              :style="{ width: progressPct + '%', backgroundColor: accentColor }"
            ></div>
          </div>
          <span class="font-mono text-[11px] font-semibold tabular-nums shrink-0" :class="isDarkMode ? 'text-gray-300' : 'text-gray-700'">
            {{ nomiStreak.today_hours }}h / {{ nomiStreak.target_hours }}h
          </span>
        </div>
      </div>
    </div>

    <div class="shrink-0">
      <Button
        variant="ghost"
        size="sm"
        icon="eye-off"
        label="Hide Nomi streak"
        tooltip="Can re-enable from Menu"
        @click="toggleNomiStreak"
      />
    </div>
  </section>
</template>

<script>
import { computed } from "vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

export default {
  name: "DashboardNomiStreakCard",
  setup() {
    const { isDarkMode, nomiStreak, toggleNomiStreak } = useWorkstationContext([
      "isDarkMode",
      "nomiStreak",
      "toggleNomiStreak",
    ]);

    const accentColor = computed(() => {
      if (nomiStreak.value.is_holiday_or_off && !nomiStreak.value.fed_today) return "#34A853";
      const t = nomiStreak.value.tier;
      if (t >= 4) return "#FBBC05";
      if (t === 3) return "#673AB7";
      if (t === 2) return "#34A853";
      if (t === 1) return "#4285F4";
      return "#9CA3AF";
    });

    const bodyFill = computed(() => (isDarkMode.value ? "#1E1F22" : "#F8F9FA"));

    const progressPct = computed(() => {
      const target = nomiStreak.value.target_hours || 6;
      return Math.min(100, Math.round((nomiStreak.value.today_hours / target) * 100));
    });

    const streakHeading = computed(() => {
      const s = nomiStreak.value.streak;
      if (s === 0) return "Powered Down";
      return `${s} Day${s === 1 ? "" : "s"} Streak`;
    });

    const tierLabel = computed(() => {
      if (nomiStreak.value.is_holiday_or_off && !nomiStreak.value.fed_today) return "Holiday Protected";
      const t = nomiStreak.value.tier;
      if (t >= 4) return "Lv.4 Super Nomi";
      if (t === 3) return "Lv.3 Hover Mode";
      if (t === 2) return "Lv.2 Energized";
      if (t === 1) return "Lv.1 Awakening";
      return "Offline";
    });

    const statusSubtitle = computed(() => {
      const st = nomiStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) {
        return "Holiday / Day Off — Nomi is resting safely and your streak is protected.";
      }
      if (st.fed_today) {
        return "Nomi is fed for today! Keep your momentum going tomorrow.";
      }
      if (!st.alive && st.missed_recent) {
        return `Missed a working day — hit ${st.target_hours}h today to reboot Nomi from Day 1.`;
      }
      if (!st.alive) {
        return `Log ${st.target_hours}h today to feed Nomi and start your Day 1 streak!`;
      }
      const left = Math.max(0, Number((st.target_hours - st.today_hours).toFixed(1)));
      return `Log ${left}h more today to feed Nomi and keep your ${st.streak}-day streak alive.`;
    });

    const cardThemeClass = computed(() => {
      if (isDarkMode.value) return "bg-[#1E1F22] border-gray-800";
      return "bg-white border-gray-200 shadow-xs";
    });

    const badgeClass = computed(() => {
      if (nomiStreak.value.is_holiday_or_off && !nomiStreak.value.fed_today) {
        return "bg-green-500/15 text-green-700 dark:text-green-300";
      }
      const t = nomiStreak.value.tier;
      if (t >= 4) return "bg-amber-500/15 text-amber-800 dark:text-amber-300";
      if (t === 3) return "bg-purple-500/15 text-purple-700 dark:text-purple-300";
      if (t === 2) return "bg-green-500/15 text-green-700 dark:text-green-300";
      if (t === 1) return "bg-blue-500/15 text-blue-700 dark:text-blue-300";
      return "bg-gray-500/15 text-gray-700 dark:text-gray-300";
    });

    return {
      isDarkMode,
      nomiStreak,
      toggleNomiStreak,
      accentColor,
      bodyFill,
      progressPct,
      streakHeading,
      tierLabel,
      statusSubtitle,
      cardThemeClass,
      badgeClass,
    };
  },
};
</script>

<style scoped>
@keyframes nomiPulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.25); opacity: 0.75; }
}
@keyframes nomiBlink {
  0%, 92%, 100% { transform: scaleY(1); }
  96% { transform: scaleY(0.15); }
}
@keyframes nomiWave {
  0%, 100% { transform: rotate(0deg); }
  50% { transform: rotate(-16deg); }
}
@keyframes nomiHover {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-3px); }
}
.nomi-pulse { transform-origin: 32px 7px; animation: nomiPulse 1.8s ease-in-out infinite; }
.nomi-blink { transform-origin: center 27px; animation: nomiBlink 3.6s ease-in-out infinite; }
.nomi-wave { transform-origin: 44px 45px; animation: nomiWave 1.4s ease-in-out infinite; }
.nomi-hover { animation: nomiHover 2.2s ease-in-out infinite; }
</style>
