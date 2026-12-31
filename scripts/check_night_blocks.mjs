#!/usr/bin/env node
// A block that runs past midnight is "now" until it ends, and over only after that.
// Runs the dashboard's own rules at fixed clock times (src/utils/blockWindow.js says why).
import { ref } from "vue";
import { useWorkstationDashboard } from "../src/composables/useWorkstationDashboard.js";

const problems = [];
const minsOf = (t) => { const [h, m] = String(t || "").split(":").map(Number); return t ? h * 60 + (m || 0) : -1; };
const nextDay = (iso, n) => new Date(Date.parse(iso) + n * 86400000).toISOString().slice(0, 10);

function at(today, clock, block) {
  const board = useWorkstationDashboard({
    todayDate: ref(today), filteredWorkBlocks: ref([block]), isTracking: ref(false), trackerBlockName: ref(""),
    trackerBoundBlock: ref(null), isDarkMode: ref(false), isNonWorkingNature: () => false,
    getLocalTodayISO: () => today, todayISO: () => today, addDays: nextDay, _minsOf: minsOf, nowMinute: ref(minsOf(clock)),
  });
  board.selectedDashboardDate.value = today;
  if (board.activeOrCurrentBlocks.value.length) return "now";
  return board.isBlockConcluded(block) ? "over" : board.upNextBlock.value ? "next" : "none";
}
const want = (what, got, exp) => { if (got !== exp) problems.push(`${what}: ${got}, want ${exp}`); };

const night = { name: "N", work_date: "2026-10-12", start_time: "22:00:00", end_time: "02:00:00", duration_hours: 4, actual_hours: 0, status: "Planned", sessions: [] };
want("a night block in the afternoon", at("2026-10-12", "15:00", night), "next");
want("a night block at 23:00", at("2026-10-12", "23:00", night), "now");
want("a night block at 01:00 the next morning", at("2026-10-13", "01:00", night), "now");
want("a night block at 02:01 the next morning", at("2026-10-13", "02:01", night), "over");
const toMidnight = { ...night, end_time: "00:00:00" };
want("a block ending at midnight, at 23:00", at("2026-10-12", "23:00", toMidnight), "now");
const day = { ...night, start_time: "09:00:00", end_time: "10:00:00" };
want("a day block before it starts", at("2026-10-12", "08:00", day), "next");
want("a day block while it runs", at("2026-10-12", "09:30", day), "now");
want("a day block after it ends", at("2026-10-12", "10:01", day), "over");

if (problems.length) {
  console.error("Night blocks:\n" + problems.map((p) => `  - ${p}`).join("\n"));
  process.exit(1);
}
console.log("Night blocks: a block past midnight is now until it ends, and only then over.");
