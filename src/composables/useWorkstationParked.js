import { ref } from "vue";

/**
 * Parked (paused) sessions for urgent task switching + zero-overlap close.
 */
export function useWorkstationParked(w) {
  const {
    postJSON,
    showToast,
    fetchWorkstationData,
    isTracking,
    isSessionElevated,
    startTime,
    trackerNotes,
    trackerProject,
    selectedProject,
    selectedNature,
    trackerBlockName,
    trackerBoundBlock,
    sessionNotesList,
    sessionTasks,
    syncActiveSession,
    restoreActiveSession,
    handleRemoteSessionCleared,
    broadcastSessionCleared,
    cancelSyncDebounce,
    setStoppingSession,
    setLastLocalStop,
  } = w;

  const parkedSessions = ref([]);
  const showParkSwitchModal = ref(false);
  const parkedBusy = ref(false);

  const applyParkedSessions = (list) => {
    if (Array.isArray(list)) {
      parkedSessions.value = list;
    }
  };

  // The running session as the server parks it: the same fields syncActiveSession sends
  const _currentSession = () => ({
    is_tracking: true,
    start_time_ms: startTime.value,
    notes: trackerNotes.value,
    project: selectedProject.value,
    task_nature: selectedNature.value,
    block_name: trackerBlockName.value,
    notes_list: sessionNotesList.value,
    session_tasks: sessionTasks.value,
  });

  // The person chose this session, so a stop made moments ago must not make restore refuse it.
  // restoreActiveSession also swaps the running clock for one that counts from the new start.
  const _applyActive = (active) => {
    if (!active) return;
    setStoppingSession(false);
    setLastLocalStop(0);
    trackerBoundBlock.value = null;
    restoreActiveSession(active);
  };

  // Clears the clock here and in other tabs; the server has already stopped the session
  const _clearRunning = () => {
    handleRemoteSessionCleared({ authoritative: true, silent: true });
    isSessionElevated.value = false;
    trackerProject.value = "";
    trackerBoundBlock.value = null;
    broadcastSessionCleared();
    setLastLocalStop();
  };

  const parkCurrentSession = async () => {
    if (!isTracking.value) return false;
    parkedBusy.value = true;
    try {
      cancelSyncDebounce();
      const res = await postJSON("parked_sessions.park_current_session", {
        current_session: _currentSession(),
      });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        _clearRunning();
        showToast?.("Session parked — fill details & close anytime", "success");
      }
      return true;
    } catch (e) {
      syncActiveSession(true, true);
      showToast?.(e?.message || "Could not park session", "danger");
      return false;
    } finally {
      parkedBusy.value = false;
    }
  };

  const parkAndStartNew = async ({ title = "Urgent Task", project = "", nature = "Work" } = {}) => {
    parkedBusy.value = true;
    try {
      cancelSyncDebounce();
      const res = await postJSON("parked_sessions.park_and_start_session", {
        current_session: _currentSession(),
        new_title: title,
        new_project: project,
        new_nature: nature,
      });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        _applyActive(res.active_session);
        showParkSwitchModal.value = false;
        showToast?.("Previous session parked — urgent session started", "success");
      }
      return { ok: true };
    } catch (e) {
      if (isTracking.value) syncActiveSession(true, true);
      const msg = e?.message || "Could not park session";
      return { ok: false, error: msg };
    } finally {
      parkedBusy.value = false;
    }
  };

  const resumeParkedSession = async (parkId) => {
    parkedBusy.value = true;
    try {
      cancelSyncDebounce();
      const res = await postJSON("parked_sessions.resume_parked_session", {
        park_id: parkId,
        current_session: isTracking.value ? _currentSession() : null,
      });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        _applyActive(res.active_session);
        showToast?.("Parked session resumed", "success");
      }
      return true;
    } catch (e) {
      if (isTracking.value) syncActiveSession(true, true);
      showToast?.(e?.message || "Could not resume session", "danger");
      return false;
    } finally {
      parkedBusy.value = false;
    }
  };

  const closeParkedSession = async (parkId, payload = {}) => {
    parkedBusy.value = true;
    try {
      const res = await postJSON("parked_sessions.close_parked_session", {
        park_id: parkId,
        ...payload,
      });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        if (fetchWorkstationData) await fetchWorkstationData();
        showToast?.(`Parked session logged (${res.hours}h)`, "success");
      }
      return { ok: true };
    } catch (e) {
      const msg = e?.message || "Could not close parked session";
      return { ok: false, error: msg };
    } finally {
      parkedBusy.value = false;
    }
  };

  const discardParkedSession = async (parkId) => {
    parkedBusy.value = true;
    try {
      const res = await postJSON("parked_sessions.discard_parked_session", { park_id: parkId });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        showToast?.("Parked session discarded", "info");
      }
    } catch (e) {
      showToast?.(e?.message || "Could not discard parked session", "danger");
    } finally {
      parkedBusy.value = false;
    }
  };

  Object.assign(w, {
    parkedSessions,
    showParkSwitchModal,
    parkedBusy,
    applyParkedSessions,
    parkCurrentSession,
    parkAndStartNew,
    resumeParkedSession,
    closeParkedSession,
    discardParkedSession,
  });
}
