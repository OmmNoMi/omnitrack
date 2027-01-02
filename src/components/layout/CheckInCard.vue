<template>
  <!-- One question, one line. The same card on the page and in the small window, where it fills
       the window. No tooltips or popovers: those would open on the page behind the window. -->
  <section
    role="dialog"
    :aria-labelledby="idp + 'title'"
    class="flex flex-col gap-2 p-4 text-gray-900 dark:text-gray-100 bg-white dark:bg-[#1E1F22]"
    :class="inWindow ? 'min-h-screen' : 'rounded-2xl border border-gray-200 shadow-lg dark:border-gray-700'"
    @keydown.esc.stop="skipCheckIn"
  >
    <div role="status">
      <h2 :id="idp + 'title'" class="text-base font-semibold">What are you working on?</h2>
      <p class="text-sm truncate text-gray-700 dark:text-gray-300">{{ formattedTime }} on {{ sessionTitle }}</p>
    </div>
    <form
      class="flex items-stretch overflow-hidden rounded-[20px] border bg-gray-50 focus-within:bg-white focus-within:ring-2 dark:bg-[#2B2D30]"
      :class="lineHint ? 'border-red-600 focus-within:ring-red-600/20 dark:border-red-400' : 'border-gray-200 focus-within:border-blue-500 focus-within:ring-blue-500/20 dark:border-gray-700'"
      @submit.prevent="add"
    >
      <input
        ref="field"
        v-model="checkInDraft"
        type="text"
        autocomplete="off"
        aria-label="What you are working on"
        :aria-invalid="lineHint ? 'true' : null"
        :aria-describedby="idp + 'note'"
        placeholder="Type or speak one line"
        class="flex-1 min-w-0 h-10 bg-transparent border-0 shadow-none pl-4 pr-2 text-sm outline-none focus:outline-none focus:ring-0 text-gray-900 placeholder-gray-600 dark:text-white dark:placeholder-gray-400"
        @input="onType"
      />
      <Button
        v-if="canSpeak"
        type="button"
        variant="ghost"
        :icon="listening ? 'square' : 'mic'"
        :label="listening ? 'Stop voice typing' : 'Start voice typing'"
        :aria-pressed="listening ? 'true' : 'false'"
        class="!h-auto !w-10 self-stretch shrink-0 !rounded-none"
        :class="listening ? '!text-red-700 dark:!text-red-300' : ''"
        @click="speak"
      />
      <Button
        type="submit"
        variant="solid"
        theme="blue"
        label="Add this line"
        class="!h-auto self-stretch shrink-0 !rounded-none !px-4 enabled:!bg-blue-700 enabled:hover:!bg-blue-800 enabled:!text-white"
      >Add</Button>
    </form>
    <p :id="idp + 'note'" aria-live="polite" class="min-h-4 text-xs" :class="lineHint || voiceNote ? 'text-red-700 dark:text-red-300' : 'text-gray-700 dark:text-gray-300'">{{ note }}</p>
    <div class="flex justify-end" :class="inWindow ? 'mt-auto' : ''">
      <Button variant="subtle" label="Still on it, nothing to add" @click="skipCheckIn">Still on it</Button>
    </div>
  </section>
</template>

<script>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Button } from 'frappe-ui';
import { useWorkstationContext } from '../../composables/useWorkstationContext.js';
import { useVoiceTyping, voiceSupported } from '../../composables/useVoiceTyping.js';
import { blockTitle } from '../../utils/blockTitle.js';

export default {
  name: 'CheckInCard',
  components: { Button },
  props: { inWindow: { type: Boolean, default: false } },
  setup(props) {
    const ws = useWorkstationContext(['answerCheckIn', 'checkInDraft', 'formattedTime', 'minLogLineChars', 'recordUserActivity', 'skipCheckIn', 'trackerBoundBlock', 'trackerNotes']);
    const { answerCheckIn, checkInDraft, minLogLineChars, recordUserActivity, trackerBoundBlock, trackerNotes } = ws;
    const field = ref(null);
    const lineHint = ref(false);
    const idp = props.inWindow ? 'check-in-window-' : 'check-in-card-';
    const sessionTitle = computed(() => (trackerBoundBlock.value && blockTitle(trackerBoundBlock.value, '')) || trackerNotes.value || 'this session');
    const focusField = () => nextTick(() => { if (field.value) field.value.focus(); });
    const voice = useVoiceTyping({
      getText: () => checkInDraft.value,
      setText: (text) => { checkInDraft.value = text; recordUserActivity(); },
      onDone: focusField,
    });
    const { listening, voiceNote, onDevice, dropVoice, toggleVoice, checkOnDevice } = voice;
    const chars = computed(() => checkInDraft.value.trim().length);
    watch(chars, (n) => { if (n >= minLogLineChars) lineHint.value = false; });
    const canSpeak = voiceSupported();
    const note = computed(() => {
      if (lineHint.value) return `Write at least ${minLogLineChars} characters (${chars.value} so far).`;
      if (voiceNote.value) return voiceNote.value;
      if (listening.value) return 'Listening. Press the square to stop, then Add.';
      if (canSpeak && !onDevice.value) return "Voice typing may use your browser's online speech service.";
      return '';
    });
    const add = () => {
      if (chars.value < minLogLineChars) { lineHint.value = true; focusField(); return; }
      answerCheckIn(checkInDraft.value);
    };
    // Typing takes over from the microphone, or the next word heard would undo it
    const onType = () => { dropVoice(); recordUserActivity(); };
    const speak = () => { lineHint.value = false; recordUserActivity(); toggleVoice(); };
    // On the page the card waits: the person may be typing somewhere else
    onMounted(() => { checkOnDevice(); if (props.inWindow) focusField(); });
    onBeforeUnmount(dropVoice);
    return { ...ws, field, lineHint, idp, sessionTitle, canSpeak, note, add, onType, speak, listening, voiceNote };
  },
};
</script>
