<template>
  <section
    v-if="displayStreak.show_nomi_streak"
    class="rounded-2xl border px-4 py-3.5 flex items-center justify-between gap-4 flex-wrap"
    :class="cardThemeClass"
    aria-label="Nomi Daily Work Streak"
  >
    <div class="flex items-center gap-3.5 min-w-0 flex-1">
      <!-- Day-by-Day Progressive SVG "Nomi" Robot Pet:
           Day 0: Offline | Day 1: Eyes | Day 2: +Face | Day 3: +Hands | Day 4: +Legs | Day 5+: +Robo-Pup Activity -->
      <div
        class="w-16 h-16 rounded-2xl flex items-center justify-center shrink-0 relative overflow-hidden"
        :class="[
          displayStreak.streak >= 5 ? 'nomi-hover' : '',
          isDarkMode ? 'bg-[#141518]' : 'bg-white/90 border border-gray-200'
        ]"
      >
        <svg viewBox="0 0 72 68" class="w-14 h-14" aria-hidden="true">
          <!-- Day 0 / Offline -->
          <template v-if="!displayStreak.alive && !displayStreak.is_holiday_or_off">
            <rect x="20" y="16" width="28" height="22" rx="7" :fill="bodyFill" stroke="#6B7280" stroke-width="1.5" stroke-dasharray="3 2" />
            <line x1="26" y1="24" x2="31" y2="29" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="31" y1="24" x2="26" y2="29" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="37" y1="24" x2="42" y2="29" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="42" y1="24" x2="37" y2="29" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
            <line x1="30" y1="33" x2="38" y2="33" stroke="#9CA3AF" stroke-width="2" stroke-linecap="round" />
          </template>

          <!-- Holiday / Day Off Resting -->
          <template v-else-if="displayStreak.is_holiday_or_off && !displayStreak.fed_today">
            <rect x="20" y="16" width="28" height="22" rx="7" :fill="bodyFill" stroke="#34A853" stroke-width="2" />
            <path d="M25 27 Q28 30 31 27" fill="none" stroke="#34A853" stroke-width="2.2" stroke-linecap="round" />
            <path d="M37 27 Q40 30 43 27" fill="none" stroke="#34A853" stroke-width="2.2" stroke-linecap="round" />
            <path d="M29 33 Q34 36 39 33" fill="none" stroke="#34A853" stroke-width="2" stroke-linecap="round" />
          </template>

          <!-- Alive Day 1..5+ -->
          <template v-else>
            <!-- Day 2+: Antenna + Head/Face -->
            <template v-if="displayStreak.streak >= 2">
              <line x1="34" y1="7" x2="34" y2="14" :stroke="accentColor" stroke-width="2.2" stroke-linecap="round" />
              <circle cx="34" cy="6" r="3" :fill="accentColor" class="nomi-pulse" />
              <rect x="20" y="14" width="28" height="22" rx="7" :fill="bodyFill" :stroke="accentColor" stroke-width="2" />
              <!-- Smile -->
              <path d="M29 30 Q34 34 39 30" fill="none" :stroke="accentColor" stroke-width="2" stroke-linecap="round" />
            </template>

            <!-- Day 1+: Glowing Blinking Eyes (Day 1 = ONLY Eyes!) -->
            <circle cx="28" cy="24" r="2.8" :fill="accentColor" class="nomi-blink" />
            <circle cx="40" cy="24" r="2.8" :fill="accentColor" class="nomi-blink" />

            <!-- Day 3+: Torso + Waving Hands/Arms -->
            <template v-if="displayStreak.streak >= 3">
              <rect x="24" y="38" width="20" height="14" rx="5" :fill="bodyFill" :stroke="accentColor" stroke-width="1.8" />
              <path d="M24 42 L15 47" :stroke="accentColor" stroke-width="2.8" stroke-linecap="round" />
              <path d="M44 42 L53 34" :stroke="accentColor" stroke-width="2.8" stroke-linecap="round" class="nomi-wave" />
            </template>

            <!-- Day 4+: Legs & Feet (bouncing) -->
            <template v-if="displayStreak.streak >= 4">
              <line x1="29" y1="52" x2="29" y2="61" :stroke="accentColor" stroke-width="2.8" stroke-linecap="round" class="nomi-step-l" />
              <line x1="39" y1="52" x2="39" y2="61" :stroke="accentColor" stroke-width="2.8" stroke-linecap="round" class="nomi-step-r" />
              <rect x="25" y="60" width="7" height="3.5" rx="1.5" :fill="accentColor" />
              <rect x="36" y="60" width="7" height="3.5" rx="1.5" :fill="accentColor" />
            </template>

            <!-- Day 5+: Cute Mini Robo-Pup Companion wagging tail! -->
            <g v-if="displayStreak.streak >= 5" class="nomi-pup">
              <!-- Dog Body -->
              <rect x="49" y="50" width="14" height="9" rx="3.5" fill="#FBBC05" />
              <!-- Dog Head & Ear -->
              <circle cx="62" cy="48" r="4.5" fill="#FBBC05" />
              <path d="M60 44 L58 49" stroke="#B45309" stroke-width="2" stroke-linecap="round" />
              <!-- Dog Eye -->
              <circle cx="63.5" cy="47.5" r="1" fill="#1F2937" />
              <!-- Wagging Tail -->
              <path d="M49 52 L45 47" stroke="#FBBC05" stroke-width="2.2" stroke-linecap="round" class="nomi-tail" />
              <!-- Dog Legs -->
              <line x1="52" y1="59" x2="52" y2="63" stroke="#D97706" stroke-width="2" stroke-linecap="round" />
              <line x1="60" y1="59" x2="60" y2="63" stroke="#D97706" stroke-width="2" stroke-linecap="round" />
            </g>
          </template>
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
            {{ displayStreak.today_hours }}h / {{ displayStreak.target_hours }}h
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

    const previewDay = computed(() => {
      if (typeof window === "undefined") return null;
      const hashQuery = window.location.hash.split("?")[1] || "";
      const params = new URLSearchParams(window.location.search || hashQuery);
      const raw = params.get("nomi_preview");
      if (raw === null) return null;
      const n = Number(raw);
      return Number.isFinite(n) && n >= 0 ? n : null;
    });

    const displayStreak = computed(() => {
      const base = nomiStreak.value;
      if (previewDay.value === null) return base;
      const d = previewDay.value;
      return {
        ...base,
        streak: d,
        alive: d > 0,
        fed_today: d > 0,
        is_holiday_or_off: false,
        today_hours: d > 0 ? base.target_hours : 0,
      };
    });

    const accentColor = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) return "#34A853";
      const s = st.streak;
      if (s >= 5) return "#673AB7";
      if (s === 4) return "#FBBC05";
      if (s === 3) return "#34A853";
      if (s >= 1) return "#4285F4";
      return "#9CA3AF";
    });

    const bodyFill = computed(() => (isDarkMode.value ? "#1E1F22" : "#F8F9FA"));

    const progressPct = computed(() => {
      const target = displayStreak.value.target_hours || 6;
      return Math.min(100, Math.round((displayStreak.value.today_hours / target) * 100));
    });

    const streakHeading = computed(() => {
      const s = displayStreak.value.streak;
      if (s === 0) return "Powered Down";
      return `${s} Day${s === 1 ? "" : "s"} Streak`;
    });

    const tierLabel = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) return "Holiday Protected";
      const s = st.streak;
      if (s >= 5) return "Day 5+ · Nomi & Pup";
      if (s === 4) return "Day 4 · Legs Unlocked";
      if (s === 3) return "Day 3 · Hands Unlocked";
      if (s === 2) return "Day 2 · Face Unlocked";
      if (s === 1) return "Day 1 · Eyes Unlocked";
      return "Offline";
    });

    const statusSubtitle = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) {
        return "Holiday / Day Off — Nomi is resting safely and your streak is protected.";
      }
      if (st.fed_today) {
        if (st.streak === 1) return "Day 1 complete! Eyes unlocked — tomorrow unlocks Nomi's face.";
        if (st.streak === 2) return "Day 2 complete! Face & smile unlocked — tomorrow unlocks hands.";
        if (st.streak === 3) return "Day 3 complete! Hands unlocked — tomorrow unlocks legs.";
        if (st.streak === 4) return "Day 4 complete! Legs unlocked — tomorrow unlocks a Robo-Pup friend!";
        return `Day ${st.streak}! Nomi & Robo-Pup are thriving together!`;
      }
      if (!st.alive && st.missed_recent) {
        return `Missed a working day — hit ${st.target_hours}h today to reboot Nomi from Day 1.`;
      }
      if (!st.alive) {
        return `Log ${st.target_hours}h today to unlock Day 1 (Nomi's Eyes)!`;
      }
      const left = Math.max(0, Number((st.target_hours - st.today_hours).toFixed(1)));
      return `Log ${left}h more today to feed Nomi and level up to Day ${st.streak + 1}.`;
    });

    const cardThemeClass = computed(() => {
      if (isDarkMode.value) return "bg-[#1E1F22] border-gray-800";
      return "bg-white border-gray-200 shadow-xs";
    });

    const badgeClass = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) {
        return "bg-green-500/15 text-green-700 dark:text-green-300";
      }
      const s = st.streak;
      if (s >= 5) return "bg-purple-500/15 text-purple-700 dark:text-purple-300";
      if (s === 4) return "bg-amber-500/15 text-amber-800 dark:text-amber-300";
      if (s === 3) return "bg-green-500/15 text-green-700 dark:text-green-300";
      if (s >= 1) return "bg-blue-500/15 text-blue-700 dark:text-blue-300";
      return "bg-gray-500/15 text-gray-700 dark:text-gray-300";
    });

    return {
      isDarkMode,
      displayStreak,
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
  50% { transform: rotate(-18deg); }
}
@keyframes nomiHover {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-2.5px); }
}
@keyframes nomiTail {
  0%, 100% { transform: rotate(0deg); }
  50% { transform: rotate(22deg); }
}
@keyframes nomiStep {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-2px); }
}
.nomi-pulse { transform-origin: 34px 6px; animation: nomiPulse 1.8s ease-in-out infinite; }
.nomi-blink { transform-origin: center 24px; animation: nomiBlink 3.4s ease-in-out infinite; }
.nomi-wave { transform-origin: 44px 42px; animation: nomiWave 1.3s ease-in-out infinite; }
.nomi-hover { animation: nomiHover 2.2s ease-in-out infinite; }
.nomi-tail { transform-origin: 49px 52px; animation: nomiTail 0.6s ease-in-out infinite; }
.nomi-step-l { animation: nomiStep 1.2s ease-in-out infinite; }
.nomi-step-r { animation: nomiStep 1.2s ease-in-out 0.6s infinite; }
</style>
