import { computed, nextTick, ref } from "vue";

/** The Meet its organiser is changing under the Upcoming tab, held as it was when they opened it. */
export function useMeetEdit({ onUpcoming, updateMeet, clearError }) {
  const editing = ref(null);
  const editingNow = computed(() => onUpcoming() && Boolean(editing.value));

  // The list comes back, and focus with it: to the button that opened the form if it is still there
  const stopEditing = async () => {
    const name = editing.value?.name;
    clearError();
    editing.value = null;
    await nextTick();
    (document.getElementById(`edit-open-${name}`) || document.getElementById("vr-tab-upcoming"))?.focus();
  };

  const saveEdit = async (payload) => {
    const done = await updateMeet(payload);
    if (!done) return false;
    await stopEditing();
    return true;
  };

  return { editing, editingNow, stopEditing, saveEdit };
}
