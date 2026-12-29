export function createMeetActions({ postJSON, showToast, virtualRoom, virtualRoomLoading, refreshVirtualRoom, fetchWorkstationData }) {
  const previewMeetLink = async (project = "", customUrl = "", customDialIn = "") => {
    try {
      const res = await postJSON("meet.preview_meet_link", {
        project: project || null,
        custom_url: customUrl || null,
        custom_dial_in: customDialIn || null,
      });
      return res && typeof res === "object"
        ? res
        : { url: "", dial_in: "", source_label: "Not configured", provider: "" };
    } catch (_) {
      return { url: "", dial_in: "", source_label: "Not configured", provider: "" };
    }
  };

  const savePersonalMeet = async (joinUrl = "", dialIn = "") => {
    virtualRoomLoading.value = true;
    try {
      const res = await postJSON("meet.save_personal_meet_url", { join_url: joinUrl, dial_in: dialIn });
      virtualRoom.value = {
        ...virtualRoom.value,
        personal_meet_url: res?.personal_meet_url || "",
        personal_meet_dial_in: res?.personal_meet_dial_in || "",
      };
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
      const count = res?.occurrence_count || 1;
      if (res?.cut_short) {
        showToast?.(
          `Meet scheduled ${count} times, up to ${res.last_date}. A series stops at ${res.max_occurrences} Meets or ${res.max_repeat_days} days, so schedule the later dates separately.`,
          "warning",
          { duration: 9000 },
        );
      } else {
        showToast?.(`Meet scheduled (${count} session${count > 1 ? "s" : ""})`, "success");
      }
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
      const res = await postJSON("meet.cross_file_meet_session", {
        block_name: blockName,
        from_time: fromTime,
        to_time: toTime,
        notes,
        target_users: targetUsers,
      });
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

  return { previewMeetLink, savePersonalMeet, scheduleMeet, rsvpMeet, crossFileMeetSession };
}
