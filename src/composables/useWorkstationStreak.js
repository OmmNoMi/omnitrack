import { ref } from "vue";

/**
 * Evolving Daily Work Streak ("Nomi" Living Puppy Pet) with Holiday Protection
 * and per-user opt-out toggle in the 3-line Menu.
 */
export function useWorkstationStreak(w) {
  const { postJSON, showToast } = w;

  const nomiStreak = ref({
    streak: 0,
    tier: 0,
    alive: false,
    missed_recent: false,
    fed_today: false,
    is_holiday_or_off: false,
    today_hours: 0,
    target_hours: 6.0,
    show_nomi_streak: false,
  });

  const applyNomiStreak = (payload) => {
    if (!payload) return;
    nomiStreak.value = {
      streak: Number(payload.streak || 0),
      tier: Number(payload.tier || 0),
      alive: !!payload.alive,
      missed_recent: !!payload.missed_recent,
      fed_today: !!payload.fed_today,
      is_holiday_or_off: !!payload.is_holiday_or_off,
      today_hours: Number(payload.today_hours || 0),
      target_hours: Number(payload.target_hours || 6.0),
      show_nomi_streak: payload.show_nomi_streak !== false,
    };
  };

  const toggleNomiStreak = async () => {
    const next = !nomiStreak.value.show_nomi_streak;
    try {
      const res = await postJSON("streak.toggle_nomi_streak", { enabled: next });
      if (res) applyNomiStreak(res);
      showToast?.(next ? "Nomi Streak enabled" : "Nomi Streak hidden", "info");
    } catch (e) {
      showToast?.(e?.message || "Could not update Nomi preference", "danger");
    }
  };

  Object.assign(w, {
    nomiStreak,
    applyNomiStreak,
    toggleNomiStreak,
  });
}
