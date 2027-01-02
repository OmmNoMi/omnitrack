import { lazy } from "./workstationBag.js";
import { ref, computed, nextTick, watch } from "vue";
import { WORK } from "../utils/activity.js";
import { hoursMinutes } from "../utils/clockTime.js";
import { useWorkstationTimeline } from "./useWorkstationTimeline.js";
import { useWorkstationAudioSync } from "./useWorkstationAudioSync.js";
import { useWorkstationSessionSync } from "./useWorkstationSessionSync.js";
import { useSessionParking } from "./useSessionParking.js";

/**
 * Computed helpers, timeline and cross-tab session sync.
 * Shares state with its sibling modules through the `w` context bag.
 */
export function useWorkstationSessionClock(w) {
  const { _minToHHMM, _minsOf, activeTab, filteredWorkBlocks, getLocalTodayISO, isTracking, newSessionPoint, nowMinute, postJSON, selectedDashboardDate, selectedEmployee, selectedNature, selectedProject, sessionNotesList, sessionNotesScroll, showToast, startTime, todayDate, todayISO, trackerBlockName, trackerBoundBlock, trackerNature, trackerNotes, trackerProject, trackerSeconds, trackerTimer, triggerHaptic, workBlocks, workFocusBlocks } = w;
  const fetchPlannerData = (...args) => w.fetchPlannerData(...args);
  const fetchWorkstationData = (...args) => w.fetchWorkstationData(...args);
  const focusLogRow = (...args) => w.focusLogRow(...args);
  const focusSessionPointInput = (...args) => w.focusSessionPointInput(...args);
  const toggleTrack = (...args) => w.toggleTrack(...args);
  const hourLabel = lazy(w, 'hourLabel');

  // 7. Computed Helpers
  const currentEmployeeFirstName = computed(() => {
    if (selectedEmployee.value === 'All') return 'Team';
    return (selectedEmployee.value || '').split(' ')[0];
  });
  const formattedTime = computed(() => {
    const hrs = String(Math.floor(trackerSeconds.value / 3600)).padStart(2, '0');
    const mins = String(Math.floor((trackerSeconds.value % 3600) / 60)).padStart(2, '0');
    const secs = String(trackerSeconds.value % 60).padStart(2, '0');
    return `${hrs}:${mins}:${secs}`;
  });
  const bottomBarTimer = computed(() => {
    const s = trackerSeconds.value || 0;
    const hrs = Math.floor(s / 3600);
    const mins = Math.floor((s % 3600) / 60);
    const secs = s % 60;
    const pad = (n) => String(n).padStart(2, '0');

    if (hrs === 0) {
      return {
        isHours: false,
        primary: `${pad(mins)}:${pad(secs)}`,
        sub: 'min:sec',
        mins: pad(mins),
        secs: pad(secs)
      };
    }

    return {
      isHours: true,
      hours: hrs,
      minutes: pad(mins),
      seconds: pad(secs),
      primary: `${hrs}h ${pad(mins)}m`,
      sub: `${pad(secs)}s`
    };
  });
  const paginatedBlocks = computed(() => {
    return filteredWorkBlocks.value.slice(0, 25);
  });
  // Time ordering & block position helpers


  // Google Meet-Style Day Focus Block Groupings & PACI extracted to useWorkstationDashboard


  const parking = useSessionParking({ isTracking, startTime, trackerSeconds });
  const { parkedAt } = parking;
  // Timeline Domain Store Integration
  const timelineStore = useWorkstationTimeline({
    todayDate,
    selectedDashboardDate,
    workFocusBlocks,
    isTracking,
    startTime,
    parkedAt,
    trackerBlockName,
    trackerNotes,
    selectedProject,
    selectedNature,
    nowMinute,
    getLocalTodayISO,
    todayISO,
    _minToHHMM,
    _minsOf,
    hourLabel: (h) => hourLabel(h)
  });
  const {
    timelineZoom,
    timelineZoomOptions,
    timelineTrackWidth,
    onTimelineZoomKey,
    timelineScroller,
    timelineCanScrollLeft,
    timelineCanScrollRight,
    syncTimelineEdges,
    nudgeTimeline,
    dayTimeline,
    scrollTimelineToWork,
    blockLogState,
    blockLogPct
  } = timelineStore;
  const lastActivityTime = ref(Date.now());
  const lastInactivityAlertTime = ref(0);
  const showInactivityModal = ref(false);
  // Activity moves the clock on, but never answers the still-working question: a click or a Tab
  // inside it is the person choosing an answer, and closing on it lost the question (and moved
  // the time its Stop was going to use to now).
  // The server hears of it every few minutes: reading or typing outside the log counts as being
  // there, and it is the server that ends a session left running
  const PRESENCE_MS = 5 * 60 * 1000;
  let _lastPresence = Date.now();
  const recordUserActivity = () => {
    lastActivityTime.value = Date.now();
    if (!isTracking.value || parkedAt.value || Date.now() - _lastPresence < PRESENCE_MS) return;
    _lastPresence = Date.now();
    postJSON('heartbeat_active_session', { start_time: startTime.value }).catch(() => {});
  };
  // Multi-Device Audio Synthesizer, Mobile Notifications & Block Overrun Engine
  const audioSyncStore = useWorkstationAudioSync({
    postJSON,
    showToast,
    isTracking,
    trackerBoundBlock
  });
  const {
    playUpcoming10mChime,
    playStartOnTimeChime,
    playOverrunChime,
    playInactivityChime,
    unlockAudio,
    notificationPermission,
    showNotificationBanner,
    enableNotificationsUserGesture,
    dispatchInactivityNotification,
    lastOverrunAlertTime
  } = audioSyncStore;
  // A clock that has ended is not running over its block
  const checkBlockOverrun = () => { if (!parkedAt.value) audioSyncStore.checkBlockOverrun(); };
  const isProductionEnv = computed(() => {
    if (typeof window === 'undefined') return true;
    const host = (window.location.hostname || '').toLowerCase();
    return host.includes('ommnomi.in') || host.includes('frappecloud.com');
  });
  const isBlockOverrun = computed(() => {
    const _ = trackerSeconds.value;
    if (!isTracking.value || !trackerBoundBlock.value) return false;
    const b = trackerBoundBlock.value;
    if (!b.end_time) return false;
    const [eh, em] = b.end_time.split(':').map(Number);
    if (isNaN(eh) || isNaN(em)) return false;
    const now = new Date(parkedAt.value || Date.now());
    const curMins = now.getHours() * 60 + now.getMinutes();
    const endMins = eh * 60 + em;
    return curMins > endMins;
  });
  const overrunMinutes = computed(() => {
    const _ = trackerSeconds.value;
    if (!isBlockOverrun.value || !trackerBoundBlock.value) return 0;
    const [eh, em] = trackerBoundBlock.value.end_time.split(':').map(Number);
    const now = new Date(parkedAt.value || Date.now());
    const curMins = now.getHours() * 60 + now.getMinutes();
    return Math.max(0, curMins - (eh * 60 + em));
  });
  const earlyStartMinutes = computed(() => {
    const _ = trackerSeconds.value;
    if (!isTracking.value || !trackerBoundBlock.value || !startTime.value) return 0;
    const b = trackerBoundBlock.value;
    if (!b.start_time) return 0;
    const [sh, sm] = b.start_time.split(':').map(Number);
    if (isNaN(sh) || isNaN(sm)) return 0;
    const sDate = new Date(Number(startTime.value));
    const startMins = sDate.getHours() * 60 + sDate.getMinutes();
    const plannedMins = sh * 60 + sm;
    return startMins < plannedMins ? (plannedMins - startMins) : 0;
  });
  const quickExtendActiveBlock = async (mins) => {
    triggerHaptic([30]);
    try {
      const res = await postJSON('extend_active_block_duration', { extend_minutes: mins });
      if (res && res.status === 'success') {
        showToast(`Extended planned block by +${mins}m`, 'success');
        await fetchWorkstationData(selectedEmployee.value);
      } else {
        showToast('Could not extend block: ' + (res.status || 'unknown'), 'warning');
      }
    } catch (e) {
      showToast('Failed to extend block: ' + (e.message || e), 'error');
    }
  };
  const startUnplannedEscalation = () => {
    triggerHaptic([40]);
    // No block: Stop makes a new one, which the server marks unplanned
    selectedNature.value = WORK;
    trackerNature.value = WORK;
    trackerBlockName.value = null;
    trackerNotes.value = 'Urgent Escalation / Ad-hoc Session';
    sessionNotesList.value = [];
    toggleTrack();
    showToast('Started an unplanned session', 'warning');
  };
  // Opening the page is not activity: until something is changed here, the session's own last
  // activity counts, so coming back to a fresh page still asks about the time away
  const lastNoteMs = () => {
    const edited = getLastLocalUpdate() || 0;
    return Math.max(lastActivityTime.value || 0, edited === loadedAt ? 0 : edited) || Date.now();
  };
  // The moment the still-working question is about, held from when it was asked: what the
  // person does while answering is not the time they stepped away.
  const idleSinceMs = ref(0);
  const inactivityIdleSince = computed(() => {
    const _ = trackerSeconds.value;
    return showInactivityModal.value && idleSinceMs.value ? idleSinceMs.value : lastNoteMs();
  });
  const inactivityMinutes = computed(() => {
    const _ = trackerSeconds.value;
    return Math.max(1, Math.floor((Date.now() - inactivityIdleSince.value) / 60000));
  });
  // "Log until": 15 minutes after the last activity, never after now
  const inactivityStopAt = computed(() => {
    const _ = trackerSeconds.value;
    return Math.min(Date.now(), inactivityIdleSince.value + 15 * 60 * 1000);
  });
  watch(isTracking, (tracking) => {
    if (!tracking) {
      showInactivityModal.value = false;
      lastInactivityAlertTime.value = 0;
    }
  });
  // Left running: the clock ended at the last activity, and one question replaces the other
  const showSessionEndedModal = ref(false);
  watch(parkedAt, (end) => {
    showSessionEndedModal.value = !!end;
    if (end) showInactivityModal.value = false;
  });
  const checkInWaiting = () => !!(w.checkInOpen && w.checkInOpen.value);
  const checkInactivity = () => {
    if (!isTracking.value) {
      if (showInactivityModal.value) showInactivityModal.value = false;
      return;
    }
    if (parkedAt.value) return;
    const now = Date.now();
    const act = lastNoteMs();
    const idleMs = now - act;
    const INACTIVITY_MS = 30 * 60 * 1000;
    // Past this the server ends the clock and SessionEndedModal asks instead (session_parking.py)
    const PARK_MS = 120 * 60 * 1000;

    if (idleMs >= INACTIVITY_MS && idleMs < PARK_MS) {
      // Once per quiet stretch: a question still waiting for its answer is not asked again. One
      // stamped in the future was never asked then (an older version used the wrong time zone).
      const asked = lastInactivityAlertTime.value || 0;
      if (asked <= act || asked > now + 5 * 60 * 1000) {
        lastInactivityAlertTime.value = now;
        idleSinceMs.value = act;
        showInactivityModal.value = true;
        // The 25-minute question is still waiting: it has already rung and sent its alert
        const rang = checkInWaiting();
        if (!rang) playInactivityChime();
        showToast(`Nothing logged for ${hoursMinutes(Math.floor(idleMs / 60000))}. Are you still working?`, 'warning');
        if (!rang) dispatchInactivityNotification(`Nothing logged on "${trackerNotes.value || 'the running session'}" for ${hoursMinutes(Math.floor(idleMs / 60000))}.`);
      }
    }
  };
  const confirmStillWorking = () => {
    parking.resume();
    recordUserActivity();
    lastInactivityAlertTime.value = 0;
    showInactivityModal.value = false;
    showSessionEndedModal.value = false;
    isSessionElevated.value = true;
    syncActiveSession(true);
    nextTick(() => {
      focusSessionPointInput();
    });
    showToast('Session open. Add what you have been working on.', 'success');
    if (typeof window !== 'undefined' && 'Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission().then(p => { notificationPermission.value = p; }).catch(() => {});
    }
  };
  // The prompt never stops a session itself: Adjust opens the running session's own box, its end
  // already at the suggested stop (held from when the question was asked), and the person
  // stops it there, or keeps it running
  const adjustInactivitySession = () => {
    const endMs = inactivityStopAt.value;
    showInactivityModal.value = false;
    recordUserActivity();
    w.openAdjustModal({ endMs });
  };
  // The two other answers to a session that was ended for the person: log it up to there (the one
  // stop path, which takes the ended clock), or open its own box with that end to change
  const logEndedSession = () => {
    showSessionEndedModal.value = false;
    return toggleTrack();
  };
  const adjustEndedSession = () => {
    showSessionEndedModal.value = false;
    w.openAdjustModal();
  };
  // Multi-Device Cross-Tab Session Synchronization
  const sessionSyncStore = useWorkstationSessionSync({
    postJSON,
    showToast,
    isTracking,
    showInactivityModal,
    startTime,
    trackerSeconds,
    trackerTimer,
    trackerNotes,
    selectedNature,
    trackerNature,
    selectedProject,
    trackerProject,
    trackerBlockName,
    sessionNotesList,
    sessionTasks: w.sessionTasks,
    sessionNotesScroll,
    workBlocks,
    workFocusBlocks,
    lastActivityTime,
    lastInactivityAlertTime,
    selectedEmployee,
    activeTab,
    fetchWorkstationData: (emp) => { if (typeof fetchWorkstationData === 'function') fetchWorkstationData(emp); },
    fetchPlannerData: async () => { if (typeof fetchPlannerData === 'function') await fetchPlannerData(); },
    checkInactivity: () => { if (typeof checkInactivity === 'function') checkInactivity(); },
    checkBlockOverrun: () => { if (typeof checkBlockOverrun === 'function') checkBlockOverrun(); },
    parking
  });
  const {
    syncActiveSession,
    restoreActiveSession,
    reconcileActiveSession,
    handleRemoteSessionCleared,
    checkRemoteActiveSession,
    markSessionEnded,
    unmarkSessionEnded,
    wasEndedHere,
    broadcastSessionCleared,
    setStoppingSession,
    getIsStoppingSession,
    setLastLocalStop,
    getLastLocalStop,
    setLastLocalUpdate,
    getLastLocalUpdate,
    cancelSyncDebounce,
    linesEditedAt
  } = sessionSyncStore;
  const loadedAt = getLastLocalUpdate();   // the page's own opening, before anything is changed here
  // A timesheet line is often a paragraph, not a phrase: the field grows with the
  // text, Shift+Enter breaks a line, and plain Enter still files the entry.
  const growSessionPoint = () => {
    const el = sessionPointInput.value;
    if (!el || !el.style) return;
    // An empty textarea reports a scrollHeight of two rows, so let CSS own the
    // resting size and only measure once there is something to measure.
    el.style.height = '';
    if (!el.value) return;
    void el.offsetHeight;                 // force the reflow before measuring
    el.style.height = el.scrollHeight + 'px';
  };
  const onSessionPointEnter = (ev) => {
    if (ev.shiftKey || ev.isComposing) return;   // Shift+Enter writes a new line
    ev.preventDefault();
    addSessionPoint();
  };
  // Only leave the field for the log when there is nothing above the caret to
  // move through — otherwise Up is just normal cursor movement in the text.
  const onSessionPointUp = (ev) => {
    const el = ev.currentTarget;
    if (el && el.selectionStart > 0) return;
    ev.preventDefault();
    focusLogRow(sessionNotesList.value.length - 1);
  };
  const addSessionPoint = () => {
    const pt = (newSessionPoint.value || '').trim();
    if (!pt) return;
    sessionNotesList.value.push(pt);
    newSessionPoint.value = '';
    recordUserActivity();
    nextTick(() => { const el = sessionPointInput.value; if (el && el.style) el.style.height = ''; });
    // newest sits at the bottom of the list — keep it in view
    nextTick(() => { if (sessionNotesScroll.value) sessionNotesScroll.value.scrollTop = sessionNotesScroll.value.scrollHeight; });
    syncActiveSession(true);
    triggerHaptic([25]);
  };
  // Chronological order: #1 is the first line of the session and the newest
  // sits last, right above the input. row.i is the real array index.
  const sessionNotesRows = computed(() =>
    (sessionNotesList.value || []).map((t, i) => ({ i: i, t: t, n: i + 1 }))
  );
const isSessionElevated = ref(false);
const sessionPointInput = ref(null);
const plannerAnchor = ref('');

  Object.assign(w, {
    currentEmployeeFirstName,
    formattedTime,
    bottomBarTimer,
    paginatedBlocks,
    timelineZoom,
    timelineZoomOptions,
    timelineTrackWidth,
    onTimelineZoomKey,
    timelineScroller,
    timelineCanScrollLeft,
    timelineCanScrollRight,
    syncTimelineEdges,
    nudgeTimeline,
    dayTimeline,
    blockLogState,
    blockLogPct,
    lastActivityTime,
    lastInactivityAlertTime,
    showInactivityModal,
    recordUserActivity,
    playUpcoming10mChime,
    playStartOnTimeChime,
    playOverrunChime,
    playInactivityChime,
    unlockAudio,
    notificationPermission,
    showNotificationBanner,
    enableNotificationsUserGesture,
    checkBlockOverrun,
    isProductionEnv,
    isBlockOverrun,
    overrunMinutes,
    earlyStartMinutes,
    quickExtendActiveBlock,
    startUnplannedEscalation,
    inactivityMinutes,
    inactivityIdleSince,
    inactivityStopAt,
    checkInactivity,
    confirmStillWorking,
    adjustInactivitySession,
    parking,
    parkedAt,
    showSessionEndedModal,
    logEndedSession,
    adjustEndedSession,
    syncActiveSession,
    restoreActiveSession,
    reconcileActiveSession,
    handleRemoteSessionCleared,
    checkRemoteActiveSession,
    markSessionEnded,
    unmarkSessionEnded,
    wasEndedHere,
    broadcastSessionCleared,
    setStoppingSession,
    getIsStoppingSession,
    setLastLocalStop,
    getLastLocalStop,
    setLastLocalUpdate,
    getLastLocalUpdate,
    cancelSyncDebounce,
    linesEditedAt,
    growSessionPoint,
    onSessionPointEnter,
    onSessionPointUp,
    addSessionPoint,
    sessionNotesRows,
    isSessionElevated,
    sessionPointInput,
    plannerAnchor,
  });
}
