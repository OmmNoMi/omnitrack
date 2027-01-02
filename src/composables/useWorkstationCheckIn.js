import { ref, shallowRef, watch } from "vue";

/**
 * The check-in: every 25 minutes without a new line (one Pomodoro), a running session asks what
 * the person is working on. It takes one line, typed or spoken, and goes away until the next one.
 *
 * It shows as a card on the page, and in a small window on top of every app (Document
 * Picture-in-Picture, Chrome and Edge) that closes itself once answered. A browser opens that
 * window only on a click, so a check-in that comes up while the page is behind sends an alert,
 * and a click on the alert opens the window. The alert is the page's own (new Notification): a
 * click on a service worker's alert does not count as a click on the page.
 */
export const CHECK_IN_MS = 25 * 60 * 1000;
const OFF_KEY = "omnitrack:check_ins";
const SEEN_KEY = "omnitrack:check_in_seen";
const ASKED_KEY = "omnitrack:check_in_asked";

const load = (key) => { try { return localStorage.getItem(key); } catch (_) { return null; } };
const save = (key, v) => { try { localStorage.setItem(key, v); } catch (_) {} };

export function useWorkstationCheckIn(w) {
  const { isTracking, isDarkMode, parkedAt, startTime, trackerSeconds, trackerNature, isSessionElevated, showInactivityModal } = w;

  const pipSupported = typeof window !== "undefined" && "documentPictureInPicture" in window;
  const checkInsOn = ref(load(OFF_KEY) !== "0");
  const checkInOpen = ref(false);
  // Kept here, so words typed on the card are still there when the window opens
  const checkInDraft = ref("");
  // The small window's body, the Teleport target; null while it is closed
  const checkInBody = shallowRef(null);
  let byHand = false;
  let pipWin = null;
  let closingOurselves = false;
  let alertShown = null;

  // The last answer is shared by every tab of this browser and belongs to one session
  const sessionKey = () => String(Number(startTime.value) || 0);
  const seenAt = () => {
    const [key, at] = (load(SEEN_KEY) || "").split(":");
    return key === sessionKey() ? Number(at) || 0 : 0;
  };
  // The quiet stretch starts at the last line, here or on another device, or the last check-in
  const quietSince = () => Math.min(Date.now(), Math.max(Number(startTime.value) || 0, w.linesEditedAt() || 0, seenAt()));
  const isDue = () => checkInsOn.value && !w.isNonWorkingNature(trackerNature.value) && Date.now() - quietSince() >= CHECK_IN_MS;

  const copyStyles = (doc) => {
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        const style = doc.createElement("style");
        style.textContent = Array.from(sheet.cssRules).map((r) => r.cssText).join("\n");
        doc.head.appendChild(style);
      } catch (_) {
        // A sheet from another origin cannot be read; link it instead
        if (!sheet.href) continue;
        const link = doc.createElement("link");
        link.rel = "stylesheet";
        link.href = sheet.href;
        doc.head.appendChild(link);
      }
    }
  };
  const themeWindow = () => {
    if (!pipWin || pipWin.closed) return;
    const root = pipWin.document.documentElement;
    root.setAttribute("data-theme", isDarkMode.value ? "dark" : "light");
    root.classList.toggle("dark", isDarkMode.value);
    pipWin.document.body.style.backgroundColor = isDarkMode.value ? "#1E1F22" : "#FFFFFF";
  };

  const closeWindow = () => {
    const win = pipWin;
    pipWin = null;
    checkInBody.value = null;
    if (!win || win.closed) return;
    closingOurselves = true;
    try { win.close(); } catch (_) {}
  };

  // requestWindow comes first: it has to run while the click still counts
  const openCheckInWindow = async () => {
    if (!pipSupported || pipWin) return !!pipWin;
    let win;
    try {
      win = await window.documentPictureInPicture.requestWindow({ width: 360, height: 250 });
    } catch (_) {
      return false;
    }
    closingOurselves = false;
    // Answered or stopped while the window was opening
    if (!checkInOpen.value) { win.close(); return false; }
    pipWin = win;
    win.document.title = "OmniTrack";
    win.document.documentElement.lang = document.documentElement.lang || "en";
    copyStyles(win.document);
    win.document.body.style.margin = "0";
    themeWindow();
    // Closed with its own button: the same answer as Not now
    win.addEventListener("pagehide", () => {
      if (closingOurselves || pipWin !== win) return;
      pipWin = null;
      checkInBody.value = null;
      skipCheckIn();
    });
    checkInBody.value = win.document.body;
    return true;
  };

  const close = () => {
    byHand = false;
    checkInOpen.value = false;
    closeWindow();
    if (alertShown) { try { alertShown.close(); } catch (_) {} }
    alertShown = null;
  };

  const sendAlert = () => {
    if (typeof Notification === "undefined" || Notification.permission !== "granted") return;
    if (!document.hidden && document.hasFocus()) return;
    const title = "What are you working on?";
    const body = pipSupported ? "Click to write one line in a small window." : "Click to add one line to the session.";
    try {
      const alert = new Notification(title, { body, tag: "omnitrack-check-in", requireInteraction: true, icon: "/assets/omnitrack/icons/desktop_icons/solid/omnitrack.svg" });
      alert.onclick = async () => {
        const opened = checkInOpen.value && await openCheckInWindow();
        w.recordUserActivity();
        if (!opened) window.focus();
        alert.close();
      };
      alertShown = alert;
    } catch (_) {
      // Phones allow only the service worker's alert; a tap on it opens the page and its card
      w.dispatchInactivityNotification("Add one line to the session.", "omnitrack-check-in", title);
    }
  };

  // Every second of a running session. Several tabs may be open: the first one to ask makes the
  // sound, and an answer in any of them, or a line from another device, closes the rest.
  const checkIn = () => {
    if (!isTracking.value || parkedAt.value) { if (checkInOpen.value) close(); return; }
    const due = isDue();
    if (!due && !byHand) { if (checkInOpen.value) close(); return; }
    if (checkInOpen.value) return;
    checkInOpen.value = true;
    const stretch = sessionKey() + ":" + quietSince();
    // The still-working question is already on the page and has made its own sound
    if (byHand || showInactivityModal.value || load(ASKED_KEY) === stretch) return;
    save(ASKED_KEY, stretch);
    w.playInactivityChime();
    // The session popup is open, so its own field is the one to use and no card shows
    if (isSessionElevated.value) w.showToast("What are you working on? Add a line to the log.", "info");
    sendAlert();
  };

  // Both answers mean the person is there, so they answer the still-working question too
  const settle = () => {
    save(SEEN_KEY, sessionKey() + ":" + Date.now());
    w.recordUserActivity();
    close();
    showInactivityModal.value = false;
  };
  const answerCheckIn = (text) => {
    w.appendSessionLine(text);
    checkInDraft.value = "";
    settle();
  };
  const skipCheckIn = () => settle();

  // From the menu: a click, so the window can open at once
  const checkInNow = () => {
    if (!isTracking.value || parkedAt.value) return;
    byHand = true;
    checkInOpen.value = true;
    return openCheckInWindow();
  };
  const toggleCheckIns = () => {
    checkInsOn.value = !checkInsOn.value;
    save(OFF_KEY, checkInsOn.value ? "1" : "0");
    checkIn();
    w.showToast(checkInsOn.value ? "Reminders are on: after 25 minutes without a new line." : "25-minute reminders are off in this browser.", "info");
  };

  watch([isTracking, parkedAt, trackerSeconds], checkIn);
  watch(startTime, (now, before) => { if (Number(before)) checkInDraft.value = ""; });
  // Answered in the still-working dialog instead
  watch(showInactivityModal, (open) => { if (!open && checkInOpen.value && isTracking.value && !parkedAt.value) settle(); });
  watch(isDarkMode, themeWindow);

  Object.assign(w, { checkInsOn, checkInOpen, checkInDraft, checkInBody, checkIn, checkInNow, answerCheckIn, skipCheckIn, toggleCheckIns });
}
