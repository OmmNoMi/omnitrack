<template>
  <!-- The room: who is in it, and the way in -->
  <form v-if="form === 'personal'" novalidate class="border-t border-outline-gray-1 pt-4 space-y-4" aria-label="My Meet link" @submit.prevent="savePersonal">
    <div>
      <label for="vr-personal-url" class="block mb-1 text-sm font-medium text-ink-gray-8">My Meet link</label>
      <TextInput id="vr-personal-url" v-model="personalUrl" type="url" variant="outline" size="md" placeholder="https://meet.google.com/xxx-xxxx-xxx" />
    </div>
    <div>
      <label for="vr-personal-dial" class="block mb-1 text-sm font-medium text-ink-gray-8">Dial-in</label>
      <TextInput id="vr-personal-dial" v-model="personalDial" variant="outline" size="md" placeholder="Optional" autocomplete="off" />
    </div>
    <div class="flex justify-end gap-2">
      <Button variant="ghost" label="Cancel" @click="close" />
      <Button variant="subtle" type="submit" label="Save my link" :loading="virtualRoomLoading" />
    </div>
  </form>
  <form v-else-if="form === 'room'" novalidate class="border-t border-outline-gray-1 pt-4 space-y-4" aria-label="Room settings" @submit.prevent="saveRoom">
    <div>
      <label for="vr-room-name" class="block mb-1 text-sm font-medium text-ink-gray-8">Room name</label>
      <TextInput id="vr-room-name" v-model="draftName" variant="outline" size="md" placeholder="Team Meet" autocomplete="off" />
    </div>
    <div>
      <label for="vr-meet-url" class="block mb-1 text-sm font-medium text-ink-gray-8">Meet link for the room</label>
      <TextInput id="vr-meet-url" v-model="draftUrl" type="url" variant="outline" size="md" placeholder="https://meet.google.com/xxx-xxxx-xxx" />
    </div>
    <div class="flex justify-end gap-2">
      <Button variant="ghost" label="Cancel" @click="close" />
      <Button variant="subtle" type="submit" label="Save room" :loading="virtualRoomLoading" />
    </div>
  </form>
  <div v-else class="border-t border-outline-gray-1 pt-4 flex items-center justify-between gap-3">
    <p class="min-w-0 text-sm text-ink-gray-7 break-words">{{ roomLine }}</p>
    <div class="flex items-center gap-1 shrink-0">
      <Button id="vr-my-link" variant="ghost" icon="link" label="My Meet link" tooltip="My Meet link" @click="open('personal')" />
      <Button v-if="virtualRoom.can_edit && virtualRoom.room_url" id="vr-edit-room" variant="ghost" icon="edit-2" label="Edit room" tooltip="Edit room" @click="open('room')" />
      <Button v-else-if="virtualRoom.can_edit" id="vr-edit-room" variant="subtle" label="Add Meet link" @click="open('room')" />
      <Button v-if="virtualRoom.is_in_room" variant="ghost" label="Leave" @click="leaveVirtualRoom" />
      <Button v-if="virtualRoom.room_url" variant="subtle" icon-left="video" :label="virtualRoom.is_in_room ? 'Open Meet' : 'Join'" @click="joinVirtualRoom(true)" />
    </div>
  </div>
</template>

<script>
import { computed, nextTick, ref, watch } from "vue";
import { useWorkstationContext } from "../../composables/useWorkstationContext.js";

const FIRST_FIELD = { room: "vr-meet-url", personal: "vr-personal-url" };
const OPENER = { room: "vr-edit-room", personal: "vr-my-link" };

export default {
  name: "VirtualRoomLine",
  props: {
    // Which form is in the row's place: "room", "personal", or none
    form: { type: String, default: "" },
  },
  emits: ["update:form"],
  setup(props, { emit }) {
    const {
      currentUser,
      virtualRoom,
      virtualRoomLoading,
      virtualRoomError,
      saveVirtualRoomSettings,
      joinVirtualRoom,
      leaveVirtualRoom,
      savePersonalMeet,
    } = useWorkstationContext([
      "currentUser",
      "virtualRoom",
      "virtualRoomLoading",
      "virtualRoomError",
      "saveVirtualRoomSettings",
      "joinVirtualRoom",
      "leaveVirtualRoom",
      "savePersonalMeet",
    ]);
    const draftName = ref("");
    const draftUrl = ref("");
    const personalUrl = ref("");
    const personalDial = ref("");

    const roomLine = computed(() => {
      const { participants, is_in_room: inRoom, room_url: url, can_edit: canEdit } = virtualRoom.value;
      const others = participants.filter((p) => p.user !== currentUser.value).map((p) => p.full_name);
      if (others.length) {
        if (inRoom) return `In the room: you, ${others.join(", ")}`;
        return `In the room: ${others.join(", ")}`;
      }
      if (inRoom) return "You are the only one in the room.";
      if (url) return "No one is in the room.";
      return canEdit ? "The room has no Meet link yet." : "The room has no Meet link yet. Ask a manager to add one.";
    });

    const open = (which) => {
      draftName.value = virtualRoom.value.room_name || "Team Meet";
      draftUrl.value = virtualRoom.value.room_url || "";
      personalUrl.value = virtualRoom.value.personal_meet_url || "";
      personalDial.value = virtualRoom.value.personal_meet_dial_in || "";
      emit("update:form", which);
    };
    const close = () => emit("update:form", "");
    // The form takes the place of its button, so focus moves into it and back out
    watch(() => props.form, async (now, before) => {
      virtualRoomError.value = "";
      await nextTick();
      document.getElementById(now ? FIRST_FIELD[now] : OPENER[before])?.focus();
    });

    const saveRoom = async () => {
      if (await saveVirtualRoomSettings(draftName.value, draftUrl.value)) close();
    };
    const savePersonal = async () => {
      if (await savePersonalMeet(personalUrl.value, personalDial.value)) close();
    };

    return {
      virtualRoom, virtualRoomLoading, joinVirtualRoom, leaveVirtualRoom,
      draftName, draftUrl, personalUrl, personalDial, roomLine,
      open, close, saveRoom, savePersonal,
    };
  },
};
</script>
