import { isOpen } from "./useSessionParking.js";

/**
 * Starting from a reminder. The alert only asks; the page starts, through the same paths as its
 * own Start buttons, and never over a session that is open here or on another device.
 */
export function useStartFromAlert(w) {
  const { _errText, fetchWorkstationData, isTracking, openSessionCard, postJSON, reconcileActiveSession, selectedEmployee, showToast, startFocusBlock, trackerBlockName, workBlocks } = w;

  // An alert can open a page that has not yet heard of a session started elsewhere
  const adoptRunning = async () => {
    if (isTracking.value) return;
    const active = await postJSON('get_active_session', {});
    if (active && isOpen(active.status) && !isTracking.value) reconcileActiveSession(active);
  };

  const startFromAlert = async (blockName = '') => {
    try {
      await adoptRunning();
      // Without a block: start one, or show the one that is open
      if (!blockName || (isTracking.value && trackerBlockName.value === blockName)) { openSessionCard(); return; }
      const find = () => (workBlocks.value || []).find((b) => b.name === blockName);
      if (!find()) await fetchWorkstationData(selectedEmployee.value);
      const block = find();
      if (block) startFocusBlock(block);
      else showToast('That planned block is no longer on today\u2019s list', 'warning');
    } catch (e) {
      showToast('Not started: ' + _errText(e), 'warning');
    }
  };

  // A reminder read hours later must not start a clock by itself, so this asks once more
  const offerStart = async (data = {}) => {
    try { await adoptRunning(); } catch (e) { /* offline: the button says so when pressed */ }
    if (isTracking.value) return;
    showToast(data.title || 'No timer is running', 'info', { action: { label: 'Start session', onClick: () => startFromAlert() }, duration: 20000 });
  };

  return { startFromAlert, offerStart };
}
