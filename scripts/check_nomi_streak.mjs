// The streak card: hidden until the server has said yes, and the menu switch sends what it shows
import path from "path";
import { fileURLToPath, pathToFileURL } from "url";

const file = "src/composables/useWorkstationStreak.js";
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const { useWorkstationStreak } = await import(pathToFileURL(path.join(root, file)));

const problems = [], sent = [], said = [];
let answer = async () => ({});
const w = {
  postJSON: (method, args) => { sent.push([method, args]); return answer(); },
  showToast: (text, kind) => said.push([text, kind]),
};
useWorkstationStreak(w);

if (w.nomiStreak.value.show_nomi_streak) problems.push("the card must not flash before the server has answered");
w.applyNomiStreak(null); // the server sends nothing when the streak fails
if (w.nomiStreak.value.show_nomi_streak) problems.push("a failed streak must leave the card out");

w.applyNomiStreak({ streak: "3", tier: 3, alive: 1, today_hours: 2, target_hours: 8, show_nomi_streak: true });
const { streak, alive, target_hours } = w.nomiStreak.value;
if (streak !== 3 || alive !== true || target_hours !== 8) problems.push("the card shows the server's numbers");

answer = async () => ({ show_nomi_streak: false });
await w.toggleNomiStreak();
if (sent[0]?.[0] !== "streak.toggle_nomi_streak" || sent[0][1].enabled !== false) problems.push("the switch asks for the opposite of what is shown");
if (w.nomiStreak.value.show_nomi_streak) problems.push("switching off hides the card at once");

answer = async () => { throw new Error("Not saved"); };
await w.toggleNomiStreak();
if (w.nomiStreak.value.show_nomi_streak || said.at(-1)?.join() !== "Not saved,danger") problems.push("a refused switch says why and changes nothing");

if (problems.length) {
  console.error("Nomi streak:\n" + problems.map((p) => `  - ${file}: ${p}`).join("\n"));
  process.exit(1);
}
console.log("Nomi streak: hidden until known, and the switch does what it says.");
