// The small always-on-top countdown a huddle can float over other windows, where the browser has it.
export function createHuddlePiP({ virtualRoom, huddlePhase, huddleRemainingSeconds, formatCountdown, onExtend, onEnd }) {
  let pipWin = null;

  const renderPiPContent = () => {
    const win = pipWin;
    if (!win || win.closed) return;
    const h = virtualRoom.value.active_huddle;
    if (!h) {
      try { win.close(); } catch (_) {}
      pipWin = null;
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
          ? "Time is up"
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
    if (pipWin && !pipWin.closed) {
      try { pipWin.close(); } catch (_) {}
    }
    pipWin = null;
  };

  const openHuddlePiP = async () => {
    if (typeof window === "undefined" || !("documentPictureInPicture" in window)) return;
    if (pipWin && !pipWin.closed) {
      renderPiPContent();
      return;
    }
    try {
      const opened = await window.documentPictureInPicture.requestWindow({
        width: 248,
        height: 108,
      });
      pipWin = opened;
      pipWin.document.body.style.cssText =
        "margin:0;padding:6px;background:#121316;font-family:system-ui,-apple-system,sans-serif;color:#f3f4f6;";
      pipWin.document.body.innerHTML = `
        <div id="nomi-pip-root" style="border:1.5px solid #4285F4;border-radius:12px;padding:10px 12px;background:#1E1F22;transition:opacity .25s,border-color .25s;display:flex;flex-direction:column;gap:6px;">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
            <span id="nomi-pip-status" style="font-size:11px;color:#9ca3af;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:130px;">Huddle</span>
            <span id="nomi-pip-time" style="font-family:ui-monospace,monospace;font-size:15px;font-weight:700;color:#fff;">00:00</span>
          </div>
          <div style="display:flex;align-items:center;justify-content:flex-end;gap:6px;">
            <button id="nomi-pip-extend" type="button" style="display:none;padding:4px 10px;border-radius:8px;border:none;background:#1D4ED8;color:#fff;font-size:11px;font-weight:600;cursor:pointer;">Add 10 min</button>
            <button id="nomi-pip-save" type="button" style="display:none;padding:4px 10px;border-radius:8px;border:none;background:#15803D;color:#fff;font-size:11px;font-weight:600;cursor:pointer;">End and save</button>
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
        onExtend();
      });
      pipWin.document.getElementById("nomi-pip-save")?.addEventListener("click", () => {
        onEnd();
      });
      pipWin.addEventListener("pagehide", () => {
        pipWin = null;
      });
      renderPiPContent();
    } catch (_) {
      // Browser may block PiP if not triggered by user gesture; in-app pill handles fallback
    }
  };

  return { renderPiPContent, openHuddlePiP, closeHuddlePiP };
}
