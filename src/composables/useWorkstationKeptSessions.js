/**
 * useWorkstationKeptSessions Composable
 * Start the next session now, without losing the one that was left running: it is put aside on
 * the server with its time ended, and waits on the Dashboard to be logged or discarded
 * (omnitrack/api/kept_sessions.py).
 */
import { ref, onMounted, onUnmounted } from "vue";
import { localISO, toHHMM } from '../utils/clockTime.js';

const DAY_MS = 24 * 3600 * 1000;
const hm = (d) => toHHMM(d.getHours() * 60 + d.getMinutes());

// The entry box's form for a kept session. A stretch of a day or more has no end to offer: the
// box reads two times as hours apart, so the person says when the work ended.
export function keptEntryForm(session) {
  const start = Number(session.startTime), end = Number(session.endedAt) || 0;
  const from = new Date(start);
  const block = session.trackerBlockName;
  const title = String(session.trackerNotes || '').trim();
  return {
    mode: block ? 'add' : 'free',
    // With no block to carry it, what the person called the session is its first line: seen,
    // editable, and never asked for again
    block_title: block ? title : '',
    session_date: localISO(from),
    from_time: hm(from),
    to_time: end - start >= 60000 && end - start < DAY_MS ? hm(new Date(end)) : '',
    log: [...new Set([...(block ? [] : title.split('\n')), ...(session.sessionNotesList || [])].map((l) => String(l).trim()).filter(Boolean))],
    project: session.selectedProject || '',
    nature: session.selectedNature || 'Work',
    session_tasks: session.sessionTasks || [],
    kept_start: start
  };
}

export function useWorkstationKeptSessions(w) {
  const { _errText, currentSessionCopy, isTracking, newSessionPoint, openEntryPanel, openSessionCard, parking, postJSON, putSessionDown, restoreActiveSession, selectedProject, sessionNotesList, setLastLocalStop, setStoppingSession, showInactivityModal, showSessionEndedModal, showToast, workBlocks } = w;

  const keptSessions = ref([]);
  const isStartingNew = ref(false);
  const keptDiscardAsked = ref(0);
  let askedTimer = null;

  const loadKeptSessions = async () => {
    try {
      const res = await fetch(`/api/method/omnitrack.api.get_kept_sessions?_=${Date.now()}`, { cache: 'no-store' });
      const data = await res.json();
      if (res.ok && Array.isArray(data.message)) keptSessions.value = data.message;
    } catch (e) { /* offline: the list stays as it was, and is read again on the next wake */ }
  };

  // endMs: where the old one's work ended, for a session whose clock still runs
  const startNewKeepingOld = async (endMs = null) => {
    if (isStartingNew.value) return;
    isStartingNew.value = true;
    try {
      if (isTracking.value) {
        // A line typed but not added yet is part of the log
        const draft = String(newSessionPoint.value || '').trim();
        if (draft) { sessionNotesList.value.push(draft); newSessionPoint.value = ''; }
        const old = currentSessionCopy();
        let res;
        try {
          res = await postJSON('keep_session_aside', { session_data: old, end_ms: parking.parkedAt.value || Number(endMs) || null });
          if (!res || res.status !== 'kept') throw res;
        } catch (e) {
          // Nothing was ended: the old session is still here, exactly as it was
          showToast('Not started, your session is still here. ' + _errText(e), 'danger');
          return;
        }
        putSessionDown(old.startTime);
        loadKeptSessions();
        if (res.active) {
          // Another device already started the next one: this page shows that session
          setStoppingSession(false);
          setLastLocalStop(0);
          restoreActiveSession(res.active);
          showToast('The old session is kept to log later. Your newer one is already running.', 'info');
          return;
        }
      }
      showSessionEndedModal.value = false;
      showInactivityModal.value = false;
      // The next session is not the old one's project until the person says so
      selectedProject.value = '';
      // Nothing runs now, so this starts one with no block and opens its box
      openSessionCard();
      showToast('New session started. The old one is on the Dashboard to log later.', 'success');
    } finally {
      isStartingNew.value = false;
    }
  };

  const logKeptSession = (session) => {
    const block = session.trackerBlockName
      ? (workBlocks.value || []).find((b) => b.name === session.trackerBlockName) || { name: session.trackerBlockName }
      : null;
    openEntryPanel(keptEntryForm(session), block);
  };

  // Asked once: the second press within six seconds discards, as the running session's own does
  const discardKeptSession = async (session) => {
    if (askedTimer) clearTimeout(askedTimer);
    if (keptDiscardAsked.value !== session.startTime) {
      keptDiscardAsked.value = session.startTime;
      askedTimer = setTimeout(() => { keptDiscardAsked.value = 0; }, 6000);
      return;
    }
    keptDiscardAsked.value = 0;
    try {
      await postJSON('discard_kept_session', { start_time: session.startTime });
      showToast('Session discarded. Nothing was logged.', 'info');
    } catch (e) {
      showToast('Not discarded. ' + _errText(e), 'danger');
    }
    // Awaited: the card moves focus once the row is gone
    await loadKeptSessions();
  };

  const onVisible = () => { if (document.visibilityState === 'visible') loadKeptSessions(); };
  onMounted(() => { loadKeptSessions(); document.addEventListener('visibilitychange', onVisible); });
  onUnmounted(() => { document.removeEventListener('visibilitychange', onVisible); if (askedTimer) clearTimeout(askedTimer); });

  Object.assign(w, { keptSessions, keptDiscardAsked, isStartingNew, loadKeptSessions, startNewKeepingOld, logKeptSession, discardKeptSession });
}
