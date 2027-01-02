/**
 * useSessionParking Composable
 * A session left running with no activity for two hours is parked: its clock ends at the last
 * activity and it waits for the person to log it, correct the end or carry on. Nothing is saved
 * or thrown away by parking.
 *
 * The server decides when (omnitrack/utils/session_parking.py), since it also hears the other
 * devices. This page never parks a session itself; it adopts what the server says, and sends
 * back the person's "still working" (resumedFrom, the end that was answered).
 */
import * as Vue from "vue";
const { ref, watch } = Vue;

export const PARKED = 'parked';
const SAME_END_MS = 60 * 60 * 1000;

// Recorded nowhere yet: running, or parked and waiting for an answer
export const isOpen = (status) => status === 'active' || status === PARKED;

// Whether "still working", said about the end `resumed`, was about this end too (session_parking.is_answered)
export const isAnswered = (end, resumed) => !!resumed && end - resumed <= SAME_END_MS;

// What this page holds after hearing `copy`. `held` is its own { endedAt, resumedFrom } for the same session.
export function settleParked(held, copy) {
  const resumedFrom = Math.max(Number(held.resumedFrom) || 0, Number(copy.resumedFrom) || 0);
  const end = Math.max(Number(held.endedAt) || 0, copy.status === PARKED ? Number(copy.endedAt) || 0 : 0);
  return { endedAt: end && !isAnswered(end, resumedFrom) ? end : 0, resumedFrom };
}

export function useSessionParking({ isTracking, startTime, trackerSeconds }) {
  // Where the clock ended (ms), 0 while it runs
  const parkedAt = ref(0);
  const resumedFrom = ref(0);

  // The seconds a session started at startMs shows now
  const clockSeconds = (startMs, skewMs = 0) =>
    Math.max(0, Math.floor(((parkedAt.value || Date.now() + skewMs) - startMs) / 1000));
  const showClock = () => {
    const start = Number(startTime.value) || 0;
    if (start) trackerSeconds.value = clockSeconds(start);
  };

  const fields = () => ({
    status: parkedAt.value ? PARKED : 'active',
    endedAt: parkedAt.value,
    resumedFrom: resumedFrom.value
  });

  // same: the copy is of the session already on this page
  const adopt = (copy, same) => {
    const held = same ? { endedAt: parkedAt.value, resumedFrom: resumedFrom.value } : {};
    const next = settleParked(held, copy || {});
    resumedFrom.value = next.resumedFrom;
    parkedAt.value = next.endedAt;
    if (next.endedAt) showClock();
  };

  // "Still working": the clock runs on from the same start, no time lost
  const resume = () => {
    if (!parkedAt.value) return;
    resumedFrom.value = parkedAt.value;
    parkedAt.value = 0;
    showClock();
  };

  const clear = () => { parkedAt.value = 0; resumedFrom.value = 0; };
  watch(isTracking, (on) => { if (!on) clear(); }, { flush: 'sync' });

  return { parkedAt, resumedFrom, clockSeconds, fields, adopt, resume, clear };
}
