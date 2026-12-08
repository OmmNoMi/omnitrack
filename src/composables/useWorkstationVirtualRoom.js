import { ref, computed, onUnmounted } from "vue";

/**
 * Virtual Co-Working Room (Discord-style Google Meet) + Timed Shared Huddle
 * with Auto-Fade Document Picture-in-Picture Mini-Timer.
 */
export function useWorkstationVirtualRoom(w) {
  const { postJSON, showToast, fetchWorkstationData } = w;

  const showVirtualRoomModal = ref(false);
  const virtualRoomLoading = ref(false);
  const virtualRoom = ref({
    room_name: "Team Meet",
    room_url: "",
    room_provider: "",
    can_edit: false,
    participants: [],
    is_in_room: false,
    active_huddle: null,
    pending_invite: null,
    preset_durations: [15, 30, 45],
    personal_meet_url: "",
    personal_meet_dial_in: "",
    upcoming_meets: [],
  });

  const huddleRemainingSeconds = ref(0);
  const pendingSentHuddle = ref(null);
  const pipWindowRef = ref(null);

  let heartbeatTimer = null;
  let countdownTimer = null;
  let pollTimer = null;
  let realtimeBound = false;
  let warnedTwoMin = false;

  const huddlePhase = computed(() => {
    if (!virtualRoom.value.active_huddle) return "idle";
    if (huddleRemainingSeconds.value <= 0) return "expired";
    if (huddleRemainingSeconds.value <= 120) return "urgent";
    return "faded";
  });

  const formatCountdown = (totalSecs) => {
    const s = Math.max(0, Math.floor(totalSecs || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  };

  const computeRemaining = (huddle) => {
    if (!huddle || !huddle.ends_at) return 0;
    const endMs = new Date(String(huddle.ends_at).replace(" ", "T")).getTime();
    if (Number.isNaN(endMs)) return 0;
    return Math.max(0, Math.floor((endMs - Date.now()) / 1000));
  };

  const renderPiPContent = () => {
    const win = pipWindowRef.value;
    if (!win || win.closed) return;
    const h = virtualRoom.value.active_huddle;
    if (!h) {
      try { win.close(); } catch (_) {}
      pipWindowRef.value = null;
      return;
    }

    const phase = huddlePhase.value;
    const timeText = formatCountdown(huddleRemainingSeconds.value);
    const root = win.document.getElementById("nomi-pip-root");
    if (!root) return;

    root.style.opacity = phase === "faded" ? "0.55" : "1";
    root.style.borderColor =
      phase === "expired" ? "#EA4335" : phase === "urgent" ? "#FBBC05" : "#4285F4";

    const timerEl = win.document.getElementById("nomi-pip-time");
    const statusEl = win.document.getElementById("nomi-pip-status");
    const extendBtn = win.document.getElementById("nomi-pip-extend");
    const saveBtn = win.document.getElementById("nomi-pip-save");

    if (timerEl) timerEl.textContent = phase === "expired" ? "00:00" : timeText;
    if (statusEl) {
      statusEl.textContent =
        phase === "expired"
          ? "Time up — Save & Exit"
          : phase === "urgent"
          ? "Ending soon"
          : h.topic || "Huddle";
    }
    if (extendBtn) {
      extendBtn.style.display = phase === "urgent" ? "inline-flex" : "none";
    }
    if (saveBtn) {
      saveBtn.style.display = phase === "expired" ? "inline-flex" : "none";
    }
  };

  const closeHuddlePiP = () => {
    if (pipWindowRef.value && !pipWindowRef.value.closed) {
      try { pipWindowRef.value.close(); } catch (_) {}
    }
    pipWindowRef.value = null;
    if (document.title.startsWith("Huddle ") || document.title.startsWith("Time up ")) {
      document.title = "OmniTrack Workstation | OmmNoMi";
    }
  };

  const openHuddlePiP = async () => {
    if (typeof window === "undefined" || !("documentPictureInPicture" in window)) return;
    if (pipWindowRef.value && !pipWindowRef.value.closed) {
      renderPiPContent();
      return;
    }
    try {
      const pipWin = await window.documentPictureInPicture.requestWindow({
        width: 248,
        height: 108,
      });
      pipWindowRef.value = pipWin;
      pipWin.document.body.style.cssText =
        "margin:0;padding:6px;background:#121316;font-family:system-ui,-apple-system,sans-serif;color:#f3f4f6;";
      pipWin.document.body.innerHTML = `
        <div id="nomi-pip-root" style="border:1.5px solid #4285F4;border-radius:12px;padding:10px 12px;background:#1E1F22;transition:opacity .25s,border-color .25s;display:flex;flex-direction:column;gap:6px;">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
            <span id="nomi-pip-status" style="font-size:11px;color:#9ca3af;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:130px;">Huddle</span>
            <span id="nomi-pip-time" style="font-family:ui-monospace,monospace;font-size:15px;font-weight:700;color:#fff;">00:00</span>
          </div>
          <div style="display:flex;align-items:center;justify-content:flex-end;gap:6px;">
            <button id="nomi-pip-extend" type="button" style="display:none;padding:4px 10px;border-radius:8px;border:none;background:#4285F4;color:#fff;font-size:11px;font-weight:600;cursor:pointer;">+10m Extend</button>
            <button id="nomi-pip-save" type="button" style="display:none;padding:4px 10px;border-radius:8px;border:none;background:#34A853;color:#fff;font-size:11px;font-weight:600;cursor:pointer;">Save &amp; Exit</button>
          </div>
        </div>
      `;
      const root = pipWin.document.getElementById("nomi-pip-root");
      if (root) {
        root.addEventListener("mouseenter", () => { root.style.opacity = "1"; });
        root.addEventListener("mouseleave", () => {
          if (huddlePhase.value === "faded") root.style.opacity = "0.55";
        });
      }
      pipWin.document.getElementById("nomi-pip-extend")?.addEventListener("click", () => {
        extendHuddle(10);
      });
      pipWin.document.getElementById("nomi-pip-save")?.addEventListener("click", () => {
        endHuddle(true);
      });
      pipWin.addEventListener("pagehide", () => {
        pipWindowRef.value = null;
      });
      renderPiPContent();
    } catch (_) {
      // Browser may block PiP if not triggered by user gesture; in-app pill handles fallback
    }
  };

  const syncCountdown = () => {
    if (countdownTimer) {
      clearInterval(countdownTimer);
      countdownTimer = null;
    }
    const h = virtualRoom.value.active_huddle;
    if (!h) {
      huddleRemainingSeconds.value = 0;
      warnedTwoMin = false;
      closeHuddlePiP();
      return;
    }
    const tick = () => {
      const rem = computeRemaining(virtualRoom.value.active_huddle);
      huddleRemainingSeconds.value = rem;
      if (virtualRoom.value.active_huddle) {
        document.title = rem > 0
          ? `Huddle ${formatCountdown(rem)} · OmniTrack`
          : `Time up · OmniTrack`;
      }
      if (rem > 0 && rem <= 120 && !warnedTwoMin) {
        warnedTwoMin = true;
        if (typeof Notification !== "undefined" && Notification.permission === "granted") {
          try {
            new Notification("Huddle ending in 2 minutes", {
              body: "Extend +10m or wrap up your meeting.",
            });
          } catch (_) {}
        }
      }
      renderPiPContent();
    };
    tick();
    countdownTimer = setInterval(tick, 1000);
  };

  const startHeartbeat = () => {
    if (heartbeatTimer) clearInterval(heartbeatTimer);
    if (!virtualRoom.value.is_in_room) return;
    heartbeatTimer = setInterval(async () => {
      try {
        await postJSON("virtual_room.heartbeat_virtual_room", {});
      } catch (_) {}
    }, 60000);
  };

  const bindRealtime = () => {
    if (realtimeBound || typeof window === "undefined") return;
    if (!window.frappe || !window.frappe.realtime) return;
    realtimeBound = true;

    window.frappe.realtime.on("omnitrack_virtual_room_update", (data) => {
      if (data && Array.isArray(data.participants)) {
        virtualRoom.value = { ...virtualRoom.value, participants: data.participants };
      }
    });
    window.frappe.realtime.on("omnitrack_huddle_invite", (huddle) => {
      virtualRoom.value = { ...virtualRoom.value, pending_invite: huddle };
    });
    window.frappe.realtime.on("omnitrack_huddle_started", (huddle) => {
      warnedTwoMin = false;
      pendingSentHuddle.value = null;
      virtualRoom.value = { ...virtualRoom.value, active_huddle: huddle, pending_invite: null };
      syncCountdown();
    });
    window.frappe.realtime.on("omnitrack_huddle_updated", (huddle) => {
      warnedTwoMin = false;
      virtualRoom.value = { ...virtualRoom.value, active_huddle: huddle };
      syncCountdown();
    });
    window.frappe.realtime.on("omnitrack_huddle_ended", () => {
      virtualRoom.value = { ...virtualRoom.value, active_huddle: null };
      syncCountdown();
      if (fetchWorkstationData) fetchWorkstationData();
    });
  };

  const applyVirtualRoomPayload = (payload) => {
    if (!payload) return;
    virtualRoom.value = {
      room_name: payload.room_name || "Team Meet",
      room_url: payload.room_url || "",
      room_provider: payload.room_provider || "",
      can_edit: !!payload.can_edit,
      participants: payload.participants || [],
      is_in_room: !!payload.is_in_room,
      active_huddle: payload.active_huddle || null,
      pending_invite: payload.pending_invite || null,
      preset_durations: Array.isArray(payload.preset_durations) && payload.preset_durations.length
        ? payload.preset_durations
        : [15, 30, 45],
      personal_meet_url: payload.personal_meet_url || "",
      personal_meet_dial_in: payload.personal_meet_dial_in || "",
      upcoming_meets: Array.isArray(payload.upcoming_meets) ? payload.upcoming_meets : [],
    };
    bindRealtime();
    startHeartbeat();
    syncCountdown();
    if (!pollTimer) {
      pollTimer = setInterval(() => {
        if (typeof document === "undefined" || document.visibilityState === "visible") {
          refreshVirtualRoom();
        }
      }, 15000);
    }
  };

  const refreshVirtualRoom = async () => {
    try {
      const res = await fetch(`/api/method/omnitrack.api.virtual_room.get_virtual_room_status?_=${Date.now()}`, {
        cache: "no-store",
      });
      const data = await res.json();
      if (data && data.message) applyVirtualRoomPayload(data.message);
    } catch (_) {}
  };

  const saveVirtualRoomSettings = async (roomName, roomUrl) => {
    virtualRoomLoading.value = true;
    try {
      const payload = await postJSON("virtual_room.update_virtual_room_settings", {
        room_name: roomName,
        room_url: roomUrl,
      });
      if (payload) applyVirtualRoomPayload(payload);
      showToast?.("Virtual Room link saved", "success");
      return true;
    } catch (e) {
      showToast?.(e?.message || "Could not update room settings", "danger");
      return false;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const joinVirtualRoom = async (openMeetTab = true) => {
    if (openMeetTab && !virtualRoom.value.room_url) {
      showToast?.("No Meet link configured yet. Set a project, client, personal, or team link first.", "warning");
      return;
    }
    if (openMeetTab && virtualRoom.value.room_url) {
      window.open(virtualRoom.value.room_url, "_blank", "noopener");
    }
    try {
      const payload = await postJSON("virtual_room.join_virtual_room", {});
      if (payload) applyVirtualRoomPayload(payload);
      showToast?.("Joined Virtual Room", "success");
    } catch (e) {
      showToast?.(e?.message || "Failed to join room", "danger");
    }
  };

  const leaveVirtualRoom = async () => {
    try {
      const payload = await postJSON("virtual_room.leave_virtual_room", {});
      if (payload) applyVirtualRoomPayload(payload);
      showToast?.("Left Virtual Room", "info");
    } catch (_) {}
  };

  const sendHuddleInvite = async (targetUsers, durationMins = 15, topic = "", project = "", task = "", meetUrl = "") => {
    virtualRoomLoading.value = true;
    try {
      const list = Array.isArray(targetUsers) ? targetUsers : [targetUsers].filter(Boolean);
      const huddle = await postJSON("virtual_room.send_huddle_invite", {
        target_users: list,
        duration_mins: durationMins,
        topic,
        project: project || null,
        task: task || null,
        meet_url: meetUrl || null,
      });
      if (huddle) {
        pendingSentHuddle.value = huddle;
        showToast?.(`Huddle invite (${durationMins}m) sent to ${list.length} teammate(s)`, "success");
      }
      return huddle || null;
    } catch (e) {
      showToast?.(e?.message || "Could not send huddle invite", "danger");
      return null;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const respondHuddleInvite = async (huddleId, accept = true) => {
    // Open Google Meet synchronously on click before any await so Safari/Firefox/Chrome do not block the popup.
    // Deliberate trade-off: omit "noopener" so we keep the window handle to close it if the server call fails,
    // and clear meetWin.opener = null immediately (shares browsing context group briefly during load).
    const invite = virtualRoom.value.pending_invite;
    const preUrl = accept ? (invite?.meet_url || virtualRoom.value.room_url) : null;
    const meetWin = preUrl ? window.open(preUrl, "_blank") : null;
    if (meetWin) {
      try { meetWin.opener = null; } catch (_) {}
    }
    try {
      const h = await postJSON("virtual_room.respond_huddle_invite", {
        huddle_id: huddleId,
        accept,
      });
      if (accept && h) {
        warnedTwoMin = false;
        pendingSentHuddle.value = null;
        virtualRoom.value = { ...virtualRoom.value, active_huddle: h, pending_invite: null };
        syncCountdown();
        await openHuddlePiP();
        const urlToOpen = h.meet_url || virtualRoom.value.room_url;
        if (!meetWin && urlToOpen) {
          const fallbackWin = window.open(urlToOpen, "_blank");
          if (fallbackWin) {
            try { fallbackWin.opener = null; } catch (_) {}
          }
        }
        showToast?.(`Huddle started (${h.duration_mins}m) — timer running`, "success");
      } else {
        if (meetWin && !meetWin.closed) meetWin.close();
        virtualRoom.value = { ...virtualRoom.value, pending_invite: null };
      }
    } catch (e) {
      if (meetWin && !meetWin.closed) meetWin.close();
      showToast?.(e?.message || "Could not respond to huddle", "danger");
    }
  };

  const extendHuddle = async (extraMins = 10) => {
    const h = virtualRoom.value.active_huddle;
    if (!h) return;
    try {
      const updated = await postJSON("virtual_room.extend_huddle", {
        huddle_id: h.huddle_id,
        extra_mins: extraMins,
      });
      if (updated) {
        warnedTwoMin = false;
        virtualRoom.value = { ...virtualRoom.value, active_huddle: updated };
        syncCountdown();
        showToast?.(`Huddle extended +${extraMins}m`, "success");
      }
    } catch (e) {
      showToast?.(e?.message || "Could not extend huddle", "danger");
    }
  };

  const endHuddle = async (saveTimesheet = true) => {
    const h = virtualRoom.value.active_huddle;
    if (!h) return;
    try {
      const ended = await postJSON("virtual_room.end_huddle", {
        huddle_id: h.huddle_id,
        save_timesheet: saveTimesheet,
      });
      virtualRoom.value = { ...virtualRoom.value, active_huddle: null };
      syncCountdown();
      closeHuddlePiP();
      try { window.focus(); } catch (_) {}
      if (fetchWorkstationData) await fetchWorkstationData();
      const hrs = Number(ended?.actual_hours || 0);
      const durLabel = hrs >= 1 ? `${hrs}h` : `${Math.max(1, Math.round(hrs * 60))}m`;
      showToast?.(
        saveTimesheet ? `Huddle saved (${durLabel} logged for all)` : "Huddle closed",
        "success"
      );
    } catch (e) {
      showToast?.(e?.message || "Could not close huddle", "danger");
    }
  };

  const previewMeetLink = async (project = "", customUrl = "", customDialIn = "") => {
    try {
      const res = await postJSON("meet.preview_meet_link", { project: project || null, custom_url: customUrl || null, custom_dial_in: customDialIn || null });
      return res && typeof res === "object" ? res : { url: "", dial_in: "", source_label: "Not configured", provider: "" };
    } catch (_) {
      return { url: "", dial_in: "", source_label: "Not configured", provider: "" };
    }
  };

  const savePersonalMeet = async (joinUrl = "", dialIn = "") => {
    virtualRoomLoading.value = true;
    try {
      const res = await postJSON("meet.save_personal_meet_url", { join_url: joinUrl, dial_in: dialIn });
      virtualRoom.value = { ...virtualRoom.value, personal_meet_url: res?.personal_meet_url || "", personal_meet_dial_in: res?.personal_meet_dial_in || "" };
      showToast?.("Personal Meet link saved", "success");
      return true;
    } catch (e) {
      showToast?.(e?.message || "Could not save personal Meet link", "danger");
      return false;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const scheduleMeet = async (payload) => {
    virtualRoomLoading.value = true;
    try {
      const res = await postJSON("meet.schedule_meet", payload);
      await refreshVirtualRoom();
      if (fetchWorkstationData) await fetchWorkstationData();
      showToast?.(`Meet scheduled (${res?.occurrence_count || 1} session${(res?.occurrence_count || 1) > 1 ? "s" : ""})`, "success");
      return res;
    } catch (e) {
      showToast?.(e?.message || "Could not schedule Meet", "danger");
      return null;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const rsvpMeet = async (blockName, status, cancelReason = "") => {
    try {
      await postJSON("meet.rsvp_meet", { block_name: blockName, status, cancel_reason: cancelReason || undefined });
      await refreshVirtualRoom();
      if (fetchWorkstationData) await fetchWorkstationData();
      showToast?.(`RSVP updated: ${status}`, "success");
    } catch (e) {
      showToast?.(e?.message || "Could not update RSVP", "danger");
    }
  };

  const crossFileMeetSession = async (blockName, fromTime, toTime, notes, targetUsers = null) => {
    virtualRoomLoading.value = true;
    try {
      const res = await postJSON("meet.cross_file_meet_session", { block_name: blockName, from_time: fromTime, to_time: toTime, notes, target_users: targetUsers });
      if (fetchWorkstationData) await fetchWorkstationData();
      const count = (res?.updated_blocks || []).length;
      showToast?.(`Cross-filed ${count} session${count === 1 ? "" : "s"} (Pending Approval)`, "success");
      return res;
    } catch (e) {
      showToast?.(e?.message || "Could not cross-file work session", "danger");
      return null;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  onUnmounted(() => {
    if (heartbeatTimer) { clearInterval(heartbeatTimer); heartbeatTimer = null; }
    if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    closeHuddlePiP();
  });

  Object.assign(w, {
    showVirtualRoomModal, virtualRoomLoading, virtualRoom, pendingSentHuddle,
    huddleRemainingSeconds, huddlePhase, formatCountdown, applyVirtualRoomPayload,
    refreshVirtualRoom, saveVirtualRoomSettings, joinVirtualRoom, leaveVirtualRoom,
    sendHuddleInvite, respondHuddleInvite, extendHuddle, endHuddle, openHuddlePiP,
    previewMeetLink, savePersonalMeet, scheduleMeet, rsvpMeet, crossFileMeetSession,
  });
}
