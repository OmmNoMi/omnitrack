// A log line without the bullet it is saved with.
export const withoutBullet = (line) => String(line || '').replace(/^\s*[•*-]\s+/, '').trim();

// A block's name, the same everywhere. The title it was given is work_item_label (the plan and
// edit dialogs write it; the server serves it, or the main task's subject, as task_subject).
// Without one, the first line of its notes, without the bullet a log line is saved with.
// Never a task picked over the title the person typed.
export function blockTitle(b, fallback = 'Work block') {
  if (!b) return fallback;
  const given = String(b.task_subject || b.work_item_label || '').trim();
  // With no title the server serves the notes as task_subject
  if (given && given !== String(b.deliverable_notes || '').trim()) return given;
  const firstLine = String(b.deliverable_notes || '').split('\n').map(withoutBullet).find(Boolean);
  return firstLine || fallback;
}
