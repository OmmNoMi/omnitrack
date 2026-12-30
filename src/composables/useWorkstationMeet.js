export function createMeetActions({ postJSON, showToast, refused, virtualRoomError, virtualRoom, virtualRoomLoading, refreshVirtualRoom, fetchWorkstationData }) {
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
    virtualRoomError.value = "";
    virtualRoomLoading.value = true;
    try {
      const res = await postJSON("meet.save_personal_meet_url", { join_url: joinUrl, dial_in: dialIn });
      virtualRoom.value = {
        ...virtualRoom.value,
        personal_meet_url: res?.personal_meet_url || "",
        personal_meet_dial_in: res?.personal_meet_dial_in || "",
      };
      showToast?.("Your Meet link is saved", "success");
      return true;
    } catch (e) {
      refused("Not saved.", e);
      return false;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const scheduleMeet = async (payload) => {
    virtualRoomError.value = "";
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
        showToast?.(count > 1 ? `${count} Meets scheduled` : "Meet scheduled", "success");
      }
      return res;
    } catch (e) {
      refused("Not scheduled.", e);
      return null;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  const rsvpMeet = async (blockName, status, cancelReason = "") => {
    virtualRoomError.value = "";
    try {
      await postJSON("meet.rsvp_meet", { block_name: blockName, status, cancel_reason: cancelReason || undefined });
      await refreshVirtualRoom();
      if (fetchWorkstationData) await fetchWorkstationData();
      showToast?.(`Reply saved: ${status === "Tentative" ? "Maybe" : status}`, "success");
    } catch (e) {
      refused("Your reply was not saved.", e);
    }
  };

  const crossFileMeetSession = async (blockName, fromTime, toTime, notes, targetUsers = null) => {
    virtualRoomError.value = "";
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
      showToast?.(count ? "Time logged, waiting for approval" : "Nothing new to log", "success");
      return res;
    } catch (e) {
      refused("Not logged.", e);
      return null;
    } finally {
      virtualRoomLoading.value = false;
    }
  };

  return { previewMeetLink, savePersonalMeet, scheduleMeet, rsvpMeet, crossFileMeetSession };
}
