import { ref } from "vue";

/**
 * Voice typing for one text field, with the browser's own speech recognition. It starts only on a
 * press, writes the words into the field as they are heard, and never adds the line: the person
 * reads it first. Speech stays on the device when the browser has that language there; otherwise
 * the browser may send the sound to its own speech service, which the field says before use.
 */
const NOTES = {
  "not-allowed": "The microphone is blocked. Allow it for this site in the browser.",
  "service-not-allowed": "Speech recognition is blocked in this browser.",
  "audio-capture": "No microphone was found.",
  "no-speech": "Nothing was heard. Try again.",
  "network": "The speech service could not be reached. Type the line instead.",
  "language-not-supported": "This browser cannot hear your language. Type the line instead.",
};

export const voiceSupported = () => typeof window !== "undefined" && !!(window.SpeechRecognition || window.webkitSpeechRecognition);

export function useVoiceTyping({ getText, setText, onDone }) {
  const listening = ref(false);
  const voiceNote = ref("");
  const onDevice = ref(false);
  const Recognition = voiceSupported() ? window.SpeechRecognition || window.webkitSpeechRecognition : null;
  const lang = (typeof navigator !== "undefined" && navigator.language) || "en-IN";
  let rec = null;

  const checkOnDevice = async () => {
    if (!Recognition || typeof Recognition.available !== "function") return;
    try { onDevice.value = (await Recognition.available({ langs: [lang], processLocally: true })) === "available"; } catch (_) {}
  };

  const stopVoice = () => { if (rec) rec.stop(); };
  // The field is going away: nothing heard after this may reach it
  const dropVoice = () => {
    const r = rec;
    rec = null;
    listening.value = false;
    if (r) r.abort();
  };
  const startVoice = () => {
    if (!Recognition || rec) return;
    voiceNote.value = "";
    const r = new Recognition();
    const before = getText().trim();
    r.lang = lang;
    r.interimResults = true;
    if (onDevice.value) r.processLocally = true;
    r.onresult = (ev) => {
      if (rec !== r) return;
      const heard = Array.from(ev.results).map((x) => x[0].transcript.trim()).filter(Boolean).join(" ");
      setText([before, heard].filter(Boolean).join(" "));
    };
    r.onerror = (ev) => { if (rec === r && ev.error !== "aborted") voiceNote.value = NOTES[ev.error] || "Voice typing stopped. Try again."; };
    r.onend = () => {
      if (rec !== r) return;
      rec = null;
      listening.value = false;
      if (onDone) onDone();
    };
    rec = r;
    listening.value = true;
    try { r.start(); } catch (_) { dropVoice(); voiceNote.value = "Voice typing could not start. Try again."; }
  };
  const toggleVoice = () => (listening.value ? stopVoice() : startVoice());

  return { listening, voiceNote, onDevice, checkOnDevice, startVoice, stopVoice, dropVoice, toggleVoice };
}
