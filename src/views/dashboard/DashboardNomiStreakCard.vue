<template>
  <section
    v-if="displayStreak.show_nomi_streak"
    class="rounded-2xl border px-4 py-3.5 flex items-center justify-between gap-4 flex-wrap"
    :class="cardThemeClass"
    aria-label="Nomi Daily Work Streak"
  >
    <div class="flex items-center gap-3.5 min-w-0 flex-1">
      <!-- Single Living Puppy Pet ("Nomi") evolving Day 0 -> Day 5+ -->
      <div
        class="w-16 h-16 rounded-2xl flex items-center justify-center shrink-0 relative overflow-hidden"
        :class="[
          displayStreak.streak >= 5 ? 'pup-bounce' : '',
          isDarkMode ? 'bg-[#141518]' : 'bg-white/90 border border-gray-200'
        ]"
      >
        <svg viewBox="0 0 64 64" class="w-14 h-14" aria-hidden="true">
          <!-- Day 0 / Missed Working Day: Sleeping Curled Puppy -->
          <template v-if="!displayStreak.alive && !displayStreak.is_holiday_or_off">
            <ellipse cx="32" cy="40" rx="17" ry="10" fill="#4B5563" opacity="0.55" />
            <circle cx="24" cy="36" r="8" fill="#6B7280" />
            <path d="M18 33 Q15 39 18 42" fill="#4B5563" />
            <path d="M21 36 Q24 38 27 36" fill="none" stroke="#E5E7EB" stroke-width="1.6" stroke-linecap="round" />
            <text x="38" y="24" font-size="8" font-weight="700" fill="#9CA3AF">z</text>
            <text x="44" y="18" font-size="10" font-weight="700" fill="#9CA3AF">Z</text>
          </template>

          <!-- Holiday / Day Off: Cozy Resting Puppy -->
          <template v-else-if="displayStreak.is_holiday_or_off && !displayStreak.fed_today">
            <ellipse cx="32" cy="40" rx="16" ry="9" fill="#34A853" opacity="0.25" />
            <circle cx="32" cy="30" r="12" fill="#F59E0B" />
            <ellipse cx="20" cy="30" rx="4" ry="7" fill="#B45309" />
            <ellipse cx="44" cy="30" rx="4" ry="7" fill="#B45309" />
            <path d="M26 29 Q28.5 32 31 29" fill="none" stroke="#1F2937" stroke-width="1.8" stroke-linecap="round" />
            <path d="M33 29 Q35.5 32 38 29" fill="none" stroke="#1F2937" stroke-width="1.8" stroke-linecap="round" />
            <ellipse cx="32" cy="33" rx="2.5" ry="1.8" fill="#1F2937" />
          </template>

          <!-- Alive Day 1..5+ (Single Living Puppy) -->
          <template v-else>
            <!-- Day 4+: Full Body & Wagging Tail -->
            <template v-if="displayStreak.streak >= 4">
              <path d="M22 44 Q13 38 15 31" fill="none" :stroke="furDark" stroke-width="3.5" stroke-linecap="round" class="pup-tail" />
              <ellipse cx="32" cy="45" rx="12" ry="10" :fill="furMain" />
              <ellipse cx="32" cy="46" rx="7" ry="7" :fill="furBelly" />
              <!-- Legs / Hind Paws -->
              <ellipse cx="23" cy="54" rx="4.5" ry="2.8" :fill="furDark" />
              <ellipse cx="41" cy="54" rx="4.5" ry="2.8" :fill="furDark" />
            </template>

            <!-- Day 3+: Front Paws -->
            <template v-if="displayStreak.streak >= 3">
              <ellipse cx="26" cy="51" rx="3.5" ry="4" :fill="furBelly" stroke="#D97706" stroke-width="1.2" />
              <ellipse cx="38" cy="51" rx="3.5" ry="4" :fill="furBelly" stroke="#D97706" stroke-width="1.2" class="pup-paw" />
            </template>

            <!-- Day 2+: Puppy Head, Floppy Ears, Nose & Happy Tongue -->
            <template v-if="displayStreak.streak >= 2">
              <ellipse cx="19" cy="26" rx="4.5" ry="8.5" :fill="furDark" transform="rotate(10 19 26)" />
              <ellipse cx="45" cy="26" rx="4.5" ry="8.5" :fill="furDark" transform="rotate(-10 45 26)" />
              <circle cx="32" cy="25" r="12.5" :fill="furMain" />
              <ellipse cx="32" cy="29" rx="7" ry="5" :fill="furBelly" />
              <ellipse cx="32" cy="27.5" rx="2.6" ry="1.8" fill="#1F2937" />
              <path d="M29.5 30.5 Q32 33 34.5 30.5" fill="none" stroke="#1F2937" stroke-width="1.6" stroke-linecap="round" />
              <path d="M31 32 Q32 36 33.5 32" fill="#EA4335" />
            </template>

            <!-- Day 1+: Expressive Blinking Puppy Eyes (Day 1 = ONLY Eyes + tiny nose!) -->
            <circle cx="27" cy="23" r="2.5" :fill="displayStreak.streak === 1 ? '#4285F4' : '#1F2937'" class="pup-blink" />
            <circle cx="37" cy="23" r="2.5" :fill="displayStreak.streak === 1 ? '#4285F4' : '#1F2937'" class="pup-blink" />
            <circle cx="27.8" cy="22.2" r="0.8" fill="#FFFFFF" />
            <circle cx="37.8" cy="22.2" r="0.8" fill="#FFFFFF" />

            <!-- Day 5+: Playful Activity — Bouncing Red Ball! -->
            <g v-if="displayStreak.streak >= 5" class="pup-ball">
              <circle cx="52" cy="52" r="5" fill="#EA4335" />
              <path d="M49 50 Q52 48 55 50" fill="none" stroke="#FFFFFF" stroke-width="1.2" stroke-linecap="round" opacity="0.8" />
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

    const furMain = "#F59E0B";
    const furDark = "#B45309";
    const furBelly = "#FEF3C7";

    const accentColor = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) return "#34A853";
      const s = st.streak;
      if (s >= 5) return "#EA4335";
      if (s === 4) return "#F59E0B";
      if (s === 3) return "#34A853";
      if (s >= 1) return "#4285F4";
      return "#9CA3AF";
    });

    const progressPct = computed(() => {
      const target = displayStreak.value.target_hours || 6;
      return Math.min(100, Math.round((displayStreak.value.today_hours / target) * 100));
    });

    const streakHeading = computed(() => {
      const s = displayStreak.value.streak;
      if (s === 0) return "Sleeping";
      return `${s} Day${s === 1 ? "" : "s"} Streak`;
    });

    const tierLabel = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) return "Holiday Protected";
      const s = st.streak;
      if (s >= 5) return "Day 5+ · Playtime";
      if (s === 4) return "Day 4 · Full Pup & Tail";
      if (s === 3) return "Day 3 · Paws Unlocked";
      if (s === 2) return "Day 2 · Face & Ears";
      if (s === 1) return "Day 1 · Eyes Awake";
      return "Offline";
    });

    const statusSubtitle = computed(() => {
      const st = displayStreak.value;
      if (st.is_holiday_or_off && !st.fed_today) {
        return "Holiday / Day Off — Nomi is resting safely and your streak is protected.";
      }
      if (st.fed_today) {
        if (st.streak === 1) return "Day 1 complete! Eyes awake — tomorrow unlocks Nomi's face & ears.";
        if (st.streak === 2) return "Day 2 complete! Face & ears unlocked — tomorrow unlocks paws.";
        if (st.streak === 3) return "Day 3 complete! Paws unlocked — tomorrow unlocks full body & tail.";
        if (st.streak === 4) return "Day 4 complete! Full pup unlocked — tomorrow unlocks playtime!";
        return `Day ${st.streak}! Nomi is happily playing with the ball!`;
      }
      if (!st.alive && st.missed_recent) {
        return `Missed a working day — hit ${st.target_hours}h today to wake Nomi from Day 1.`;
      }
      if (!st.alive) {
        return `Log ${st.target_hours}h today to wake Nomi (Day 1: Eyes)!`;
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
      if (s >= 5) return "bg-red-500/15 text-red-700 dark:text-red-300";
      if (s === 4) return "bg-amber-500/15 text-amber-800 dark:text-amber-300";
      if (s === 3) return "bg-green-500/15 text-green-700 dark:text-green-300";
      if (s >= 1) return "bg-blue-500/15 text-blue-700 dark:text-blue-300";
      return "bg-gray-500/15 text-gray-700 dark:text-gray-300";
    });

    return {
      isDarkMode,
      displayStreak,
      toggleNomiStreak,
      furMain,
      furDark,
      furBelly,
      accentColor,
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
@keyframes pupBlink {
  0%, 92%, 100% { transform: scaleY(1); }
  96% { transform: scaleY(0.15); }
}
@keyframes pupTail {
  0%, 100% { transform: rotate(0deg); }
  50% { transform: rotate(22deg); }
}
@keyframes pupPaw {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-2.5px); }
}
@keyframes pupBall {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-6px); }
}
@keyframes pupBounce {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-2px); }
}
.pup-blink { transform-origin: center 23px; animation: pupBlink 3.4s ease-in-out infinite; }
.pup-tail { transform-origin: 22px 44px; animation: pupTail 0.55s ease-in-out infinite; }
.pup-paw { animation: pupPaw 1s ease-in-out infinite; }
.pup-ball { animation: pupBall 0.9s ease-in-out infinite; }
.pup-bounce { animation: pupBounce 1.8s ease-in-out infinite; }
</style>
