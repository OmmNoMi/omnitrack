import { ref, computed, onUnmounted } from "vue";
import { createHuddlePiP } from "./huddlePiP.js";
import { createMeetActions } from "./useWorkstationMeet.js";

/**
 * Virtual Co-Working Room (Discord-style Google Meet) + Timed Shared Huddle
 * with Auto-Fade Document Picture-in-Picture Mini-Timer.
 */
export function useWorkstationVirtualRoom(w) {
  const { postJSON, showToast, fetchWorkstationData, csrfToken, currentUser } = w;

  const showVirtualRoomModal = ref(false);
  const virtualRoomLoading = ref(false);
  // Why the last action was refused, shown inside the dialog while it is open
  const virtualRoomError = ref("");
  const refused = (what, e) => {
    const why = `${what}${e?.message ? ` ${e.message}` : ""}`;
    if (showVirtualRoomModal.value) virtualRoomError.value = why;
    else showToast?.(why, "danger");
  };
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
    ended_meets: [],
  });

  const huddleRemainingSeconds = ref(0);
  const pendingSentHuddle = ref(null);

  let heartbeatTimer = null;
  let countdownTimer = null;
  let pollTimer = null;
  let warnedTwoMin = false;
  let pageTitle = ""; // what the tab was called before the countdown took it over
  let sentAtMs = 0;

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
    // ends_at is site time; ends_at_ms is the same moment in every browser's timezone
    const endMs = Number(huddle?.ends_at_ms);
    if (!endMs) return 0;
    return Math.max(0, Math.floor((endMs - Date.now()) / 1000));
  };

  // extendHuddle and endHuddle are defined further down, so they are reached when pressed
  const { renderPiPContent, openHuddlePiP, closeHuddlePiP } = createHuddlePiP({
    virtualRoom, huddlePhase, huddleRemainingSeconds, formatCountdown,
    onExtend: () => extendHuddle(10),
    onEnd: () => endHuddle(true),
  });

  const syncCountdown = () => {
    const h = virtualRoom.value.active_huddle;
    if (!h) {
      clearInterval(countdownTimer);
      countdownTimer = null;
      huddleRemainingSeconds.value = 0;
      warnedTwoMin = false;
      closeHuddlePiP();
      if (pageTitle) document.title = pageTitle;
      pageTitle = "";
      return;
    }
    const tick = () => {
      const rem = computeRemaining(virtualRoom.value.active_huddle);
      huddleRemainingSeconds.value = rem;
      if (virtualRoom.value.active_huddle) {
        pageTitle ||= document.title;
        document.title = rem > 0
          ? `Huddle ${formatCountdown(rem)} · OmniTrack`
          : `Time up · OmniTrack`;
      }
      if (rem > 0 && rem <= 120 && !warnedTwoMin) {
        warnedTwoMin = true;
        if (typeof Notification !== "undefined" && Notification.permission === "granted") {
          try {
            new Notification("Huddle ending in 2 minutes", {
              body: "Add 10 minutes or wrap up.",
            });
          } catch (_) {}
        }
      }
      renderPiPContent();
    };
    tick();
    countdownTimer ||= setInterval(tick, 1000);
  };

  const startHeartbeat = () => {
    if (!virtualRoom.value.is_in_room) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
      return;
    }
    // Every poll lands here. Starting over each time would put the next beat off for ever,
    // and drop someone from the room while they are still in it.
    if (heartbeatTimer) return;
    heartbeatTimer = setInterval(beat, 60000);
    // After a reload the server has this person as just gone, so the first beat cannot wait
    beat();
  };

  const beat = async () => {
    try {
      const res = await postJSON("virtual_room.heartbeat_virtual_room", {});
      if (res?.count && res.count !== virtualRoom.value.participants.length) refreshVirtualRoom();
    } catch (_) {}
  };

  // Closing the tab steps out of the room at once. A normal request is dropped when the page goes.
  const onPageHide = () => {
    if (!virtualRoom.value.is_in_room) return;
    const form = new FormData();
    form.append("tab_closed", "1");
    form.append("csrf_token", csrfToken || "");
    navigator.sendBeacon?.("/api/method/omnitrack.api.virtual_room.leave_virtual_room", form);
  };
  // The Back button can bring the page back as it was, already out of the room
  const onPageShow = (e) => {
    if (e.persisted && virtualRoom.value.is_in_room) beat();
  };
  if (typeof window !== "undefined") {
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);
  }

  // What became of the invite I sent: who said no, or that nobody answered before it ran out
  const noteSentInvite = (h) => {
    const sent = pendingSentHuddle.value;
    if (!sent) return;
    if (!h) {
      // A poll that left before the invite was sent knows nothing of it yet
      if (Date.now() - sentAtMs < 10000) return;
      pendingSentHuddle.value = null;
      showToast?.("Nobody answered, so the invite has ended", "info");
      return;
    }
    if (h.huddle_id !== sent.huddle_id) return;
    const names = (h.declined_names || []).slice((sent.declined_names || []).length);
    if (names.length) showToast?.(`${names.join(" and ")} declined the huddle`, "info");
    pendingSentHuddle.value = h.status === "declined" ? null : h;
  };

  const withoutHuddle = (key, huddle) => {
    const held = virtualRoom.value[key];
    return held?.huddle_id === huddle?.huddle_id ? null : held;
  };
  // No event says an invite ran out (two minutes on the server), and the poll may be a minute late
  const refreshWhenInviteEnds = () => setTimeout(() => refreshVirtualRoom(), 121000);

  // The workstation page has no frappe.realtime, only the socket useWorkstationEod opens and hands over here
  const bindVirtualRoomLive = (live) => {
    // Events sent while the socket was down are gone, so ask once it is up (again)
    live.on("connect", () => refreshVirtualRoom());
    live.on("omnitrack_virtual_room_update", async (data) => {
      if (!Array.isArray(data?.participants)) return;
      virtualRoom.value = { ...virtualRoom.value, participants: data.participants };
      // The list and this tab disagree on whether I am in: another tab of mine joined, left or closed.
      // The server knows which. After a close this tab still counts, so it puts me back.
      const listed = data.participants.some((p) => p.user === currentUser?.value);
      if (listed === virtualRoom.value.is_in_room) return;
      await refreshVirtualRoom();
      if (!listed && virtualRoom.value.is_in_room) beat();
    });
    live.on("omnitrack_huddle_invite", (huddle) => {
      virtualRoom.value = { ...virtualRoom.value, pending_invite: huddle };
      refreshWhenInviteEnds();
    });
    live.on("omnitrack_huddle_declined", noteSentInvite);
    live.on("omnitrack_huddle_started", (huddle) => {
      warnedTwoMin = false;
      pendingSentHuddle.value = null;
      virtualRoom.value = { ...virtualRoom.value, active_huddle: huddle, pending_invite: withoutHuddle("pending_invite", huddle) };
      syncCountdown();
    });
    live.on("omnitrack_huddle_updated", (huddle) => {
      warnedTwoMin = false;
      virtualRoom.value = { ...virtualRoom.value, active_huddle: huddle };
      syncCountdown();
      if (fetchWorkstationData) fetchWorkstationData();
    });
    // Everyone who was invited hears of the end, also someone who said no and is in another huddle
    live.on("omnitrack_huddle_ended", (huddle) => {
      virtualRoom.value = {
        ...virtualRoom.value,
        active_huddle: withoutHuddle("active_huddle", huddle),
        pending_invite: withoutHuddle("pending_invite", huddle),
      };
      syncCountdown();
      if (fetchWorkstationData) fetchWorkstationData();
    });
  };

  const applyVirtualRoomPayload = (payload) => {
    if (!payload) return;
    const before = virtualRoom.value.active_huddle;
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
      ended_meets: Array.isArray(payload.ended_meets) ? payload.ended_meets : [],
    };
    const now = virtualRoom.value.active_huddle;
    // The poll also has to do what the live events do, for when they don't arrive
    if (now) pendingSentHuddle.value = null;
    else if ("sent_invite" in payload) noteSentInvite(payload.sent_invite);
    if (before && (before.huddle_id !== now?.huddle_id || before.ends_at_ms !== now?.ends_at_ms)) {
      fetchWorkstationData?.();
    }
    startHeartbeat();
    syncCountdown();
    if (!pollTimer) {
      pollTimer = setInterval(() => {
        if (typeof document === "undefined" || document.visibilityState === "visible") {
          refreshVirtualRoom();
        }
      }, 60000); // live events do the work; this is for when they don't arrive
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
    virtualRoomError.value = "";
    virtualRoomLoading.value = true;
    try {
      const payload = await postJSON("virtual_room.update_virtual_room_settings", {
        room_name: roomName,
        room_url: roomUrl,
      });
      if (payload) applyVirtualRoomPayload(payload);
      showToast?.("Room link saved", "success");
      return true;
    } catch (e) {
      refused("Not saved.", e);
      return false;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const joinVirtualRoom = async (openMeetTab = true) => {
    virtualRoomError.value = "";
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
      showToast?.("Joined the room", "success");
    } catch (e) {
      refused("Not joined.", e);
    }
  };

  const leaveVirtualRoom = async () => {
    virtualRoomError.value = "";
    try {
      const payload = await postJSON("virtual_room.leave_virtual_room", {});
      if (payload) applyVirtualRoomPayload(payload);
      showToast?.("Left the room", "info");
    } catch (e) {
      refused("You are still in the room.", e);
    }
  };

  const sendHuddleInvite = async (targetUsers, durationMins = 15, topic = "", project = "", task = "", meetUrl = "") => {
    virtualRoomError.value = "";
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
        sentAtMs = Date.now();
        pendingSentHuddle.value = huddle;
        refreshWhenInviteEnds();
        showToast?.("Invite sent", "success");
      }
      return huddle || null;
    } catch (e) {
      refused("Not sent.", e);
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
    virtualRoomError.value = "";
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
        if (fetchWorkstationData) await fetchWorkstationData();
      }
    } catch (e) {
      refused("Not extended.", e);
    }
  };

  const endHuddle = async (saveTimesheet = true) => {
    virtualRoomError.value = "";
    const h = virtualRoom.value.active_huddle;
    if (!h) return;
    try {
      await postJSON("virtual_room.end_huddle", {
        huddle_id: h.huddle_id,
        save_timesheet: saveTimesheet,
      });
      virtualRoom.value = { ...virtualRoom.value, active_huddle: null };
      syncCountdown();
      closeHuddlePiP();
      try { window.focus(); } catch (_) {}
      if (fetchWorkstationData) await fetchWorkstationData();
      // Not one number: whoever came in late has less than the rest
      showToast?.(saveTimesheet ? "Huddle ended. Everyone's own time is saved." : "Huddle closed", "success");
    } catch (e) {
      refused("Not saved, the huddle is still running.", e);
    }
  };

  const {
    previewMeetLink,
    savePersonalMeet,
    scheduleMeet,
    rsvpMeet,
    joinMeet,
    leaveMeet,
    cancelMeet,
    updateMeet,
    crossFileMeetSession,
  } = createMeetActions({
    postJSON,
    showToast,
    refused,
    virtualRoomError,
    virtualRoom,
    virtualRoomLoading,
    refreshVirtualRoom,
    fetchWorkstationData,
  });

  onUnmounted(() => {
    if (heartbeatTimer) { clearInterval(heartbeatTimer); heartbeatTimer = null; }
    if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    window.removeEventListener("pagehide", onPageHide);
    window.removeEventListener("pageshow", onPageShow);
    closeHuddlePiP();
  });

  Object.assign(w, {
    showVirtualRoomModal, virtualRoomLoading, virtualRoomError, virtualRoom, pendingSentHuddle,
    huddleRemainingSeconds, huddlePhase, formatCountdown, applyVirtualRoomPayload, bindVirtualRoomLive,
    refreshVirtualRoom, saveVirtualRoomSettings, joinVirtualRoom, leaveVirtualRoom,
    sendHuddleInvite, respondHuddleInvite, extendHuddle, endHuddle, openHuddlePiP,
    previewMeetLink, savePersonalMeet, scheduleMeet, rsvpMeet, crossFileMeetSession,
    joinMeet, leaveMeet, cancelMeet, updateMeet,
  });
}
