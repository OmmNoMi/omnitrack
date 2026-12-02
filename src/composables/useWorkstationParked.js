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
    trackerSeconds,
    trackerNotes,
    trackerProject,
    trackerNature,
    trackerBlockName,
    trackerBoundBlock,
    sessionNotesList,
  } = w;

  const parkedSessions = ref([]);
  const showParkSwitchModal = ref(false);
  const parkedBusy = ref(false);

  const applyParkedSessions = (list) => {
    if (Array.isArray(list)) {
      parkedSessions.value = list;
    }
  };

  const _applyActive = (active) => {
    if (!active) return;
    isTracking.value = true;
    startTime.value = Number(active.start_time_ms) || Date.now();
    trackerSeconds.value = Math.max(0, Math.floor((Date.now() - startTime.value) / 1000));
    trackerNotes.value = active.notes || "";
    trackerProject.value = active.project || "";
    trackerNature.value = active.task_nature || "Work";
    trackerBlockName.value = active.block_name || "";
    trackerBoundBlock.value = null;
    sessionNotesList.value = Array.isArray(active.notes_list) ? [...active.notes_list] : [];
  };

  const parkCurrentSession = async () => {
    if (!isTracking.value) return false;
    parkedBusy.value = true;
    try {
      const res = await postJSON("parked_sessions.park_current_session", {
        current_session: {
          start_time_ms: startTime.value,
          notes: trackerNotes.value,
          project: trackerProject.value,
          task_nature: trackerNature.value,
          block_name: trackerBlockName.value,
          notes_list: sessionNotesList.value,
        },
      });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        isTracking.value = false;
        isSessionElevated.value = false;
        trackerSeconds.value = 0;
        trackerNotes.value = "";
        trackerProject.value = "";
        trackerBlockName.value = "";
        trackerBoundBlock.value = null;
        sessionNotesList.value = [];
        showToast?.("Session parked — fill details & close anytime", "success");
      }
      return true;
    } catch (e) {
      showToast?.(e?.message || "Could not park session", "danger");
      return false;
    } finally {
      parkedBusy.value = false;
    }
  };

  const parkAndStartNew = async ({ title = "Urgent Task", project = "", nature = "Work" } = {}) => {
    parkedBusy.value = true;
    try {
      const res = await postJSON("parked_sessions.park_and_start_session", {
        current_session: {
          start_time_ms: startTime.value,
          notes: trackerNotes.value,
          project: trackerProject.value,
          task_nature: trackerNature.value,
          block_name: trackerBlockName.value,
          notes_list: sessionNotesList.value,
        },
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
      return true;
    } catch (e) {
      showToast?.(e?.message || "Could not park session", "danger");
      return false;
    } finally {
      parkedBusy.value = false;
    }
  };

  const resumeParkedSession = async (parkId) => {
    parkedBusy.value = true;
    try {
      const res = await postJSON("parked_sessions.resume_parked_session", {
        park_id: parkId,
        current_session: isTracking.value
          ? {
              is_tracking: true,
              start_time_ms: startTime.value,
              notes: trackerNotes.value,
              project: trackerProject.value,
              task_nature: trackerNature.value,
              block_name: trackerBlockName.value,
              notes_list: sessionNotesList.value,
            }
          : null,
      });
      if (res) {
        applyParkedSessions(res.parked_sessions || []);
        _applyActive(res.active_session);
        showToast?.("Parked session resumed", "success");
      }
      return true;
    } catch (e) {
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
      showToast?.(msg, "danger");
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
