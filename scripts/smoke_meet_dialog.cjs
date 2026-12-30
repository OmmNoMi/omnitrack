/**
 * The Team Meet dialog, used the way a person uses it, on the built bundle: the three tabs, the
 * form, the RSVP buttons, changing a Meet, and axe-core on the real DOM of each view.
 * Called by test_spa_smoke.cjs, which owns the jsdom window and the fetch stub.
 */
const axe = require('axe-core');

async function smokeMeetDialog({ w, state, check, tick, replies, posts, room }) {
  const doc = w.document;
  const id = (x) => doc.getElementById(x);
  const dialog = () => doc.querySelector('[role="dialog"]');
  const text = () => (dialog() ? dialog().textContent : '');
  const button = (name) => [...dialog().querySelectorAll('button')].find((b) => (b.getAttribute('aria-label') || b.textContent).trim() === name);
  const visible = (el) => { for (let n = el; n && n.style; n = n.parentElement) if (n.style.display === 'none') return false; return !!el; };
  const key = (el, k) => el.dispatchEvent(new w.KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
  const type = (el, v) => { el.value = v; el.dispatchEvent(new w.Event('input', { bubbles: true })); el.dispatchEvent(new w.Event('change', { bubbles: true })); };
  const sent = (method) => posts.filter((p) => p.method === method).map((p) => p.body);

  if (!w.axe) w.eval(axe.source);
  const audit = async (view) => {
    const { violations } = await w.axe.run(dialog(), {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] },
      // jsdom has no layout or stylesheet to measure these with
      rules: { 'color-contrast': { enabled: false }, 'target-size': { enabled: false } }
    });
    check(`Meet dialog, ${view}: axe-core finds nothing`, violations.length === 0, violations.map((v) => `${v.id} at ${v.nodes[0].target}`).join('; '));
  };
  // Every field people type or pick in has a <label for> or an aria-label of its own
  const unnamed = (form) => [...form.querySelectorAll('input:not([type=hidden]), textarea')].filter((f) => !f.getAttribute('aria-label') && !f.getAttribute('aria-labelledby') && !(f.id && form.querySelector(`label[for="${f.id}"]`)));

  const copy = (v) => JSON.parse(JSON.stringify(v));
  replies['virtual_room.get_virtual_room_status'] = room;
  replies['meet.preview_meet_link'] = { url: 'https://meet.example.com/team', dial_in: '', source_label: 'Team Meet', provider: '' };
  state.applyVirtualRoomPayload(copy(room));
  state.showVirtualRoomModal = true;
  await tick(250);
  if (!dialog()) return check('Meet dialog opens', false, 'no [role=dialog]');

  // ---- tabs
  const tabs = () => [...dialog().querySelectorAll('[role="tab"]')];
  const current = () => tabs().filter((t) => t.getAttribute('aria-selected') === 'true').map((t) => t.id).join();
  check('Meet dialog has three tabs, one of them current', tabs().length === 3 && current().split(',').length === 1 && !!current(), current());
  check('only the current Meet tab is a tab stop', tabs().every((t) => (t.tabIndex === 0) === (t.id === current())));
  id('vr-tab-schedule').click();
  await tick();
  check('a click picks a Meet tab and names the panel by it', current() === 'vr-tab-schedule' && id('vr-panel').getAttribute('aria-labelledby') === 'vr-tab-schedule', current());
  const seen = new Set();
  for (let i = 0; i < 3; i++) { key(id(current()), 'ArrowRight'); await tick(); seen.add(current()); check('arrow keys move focus with the Meet tab', doc.activeElement === id(current())); }
  check('arrow keys go round all Meet tabs', seen.size === 3, [...seen].join());

  // ---- a new Meet
  id('vr-tab-schedule').click();
  await tick();
  const form = id('vr-meet-form');
  check('the new Meet form shows on its own tab', visible(form) && !id('vr-meet-edit-form'));
  id('meet-more').click();
  await tick();
  check('every field of the new Meet form has a name', unnamed(form).length === 0 && form.querySelectorAll('input, textarea').length > 6, unnamed(form).map((f) => f.id || f.outerHTML.slice(0, 80)).join('; '));
  check('More options says it is open', id('meet-more').getAttribute('aria-expanded') === 'true' && visible(id(id('meet-more').getAttribute('aria-controls'))));
  await audit('new Meet');

  // ---- upcoming: replies
  id('vr-tab-upcoming').click();
  await tick();
  check('upcoming and ended Meets are listed', /Sprint review/.test(text()) && /Client call/.test(text()) && /Retro/.test(text()));
  const groups = [...dialog().querySelectorAll('[role="group"]')].filter((g) => /^Your reply to/.test(g.getAttribute('aria-label') || ''));
  check('only the Meet I am invited to asks for a reply', groups.length === 1 && groups[0].getAttribute('aria-label') === 'Your reply to Client call', groups.map((g) => g.getAttribute('aria-label')).join());
  const pressed = () => [...dialog().querySelectorAll('[role="group"] [aria-pressed="true"]')].map((b) => b.textContent.trim()).join();
  check('three replies, the current one pressed', !!groups[0] && groups[0].querySelectorAll('button[aria-pressed]').length === 3 && pressed() === 'Maybe', pressed());
  await audit('upcoming');
  // What the server answers once the reply is in
  room.upcoming_meets[1].my_rsvp = 'Accepted';
  if (groups[0]) groups[0].querySelector('button').click();
  await tick(200);
  const [rsvp] = sent('meet.rsvp_meet');
  check('a reply is sent for its own Meet and shows as pressed', !!rsvp && rsvp.block_name === 'PWB-MEET-2' && rsvp.status === 'Accepted' && !!pressed() && pressed() !== 'Maybe', `${JSON.stringify(rsvp)} ${pressed()}`);

  // ---- changing one
  check('only its organiser can change a Meet', !!id('edit-open-PWB-MEET-1') && !id('edit-open-PWB-MEET-2') && !id('edit-open-PWB-MEET-3'));
  if (!id('edit-open-PWB-MEET-1')) return;
  id('edit-open-PWB-MEET-1').click();
  await tick(400);
  const edit = () => id('vr-meet-edit-form');
  check('Edit puts the form in place of the list, with focus on its title', visible(edit()) && !/Client call/.test(text()) && doc.activeElement === id('meet-edit-title'));
  const ids = [...dialog().querySelectorAll('[id]')].map((e) => e.id);
  const twice = [...new Set(ids.filter((x, i) => ids.indexOf(x) !== i))];
  check('the two Meet forms share no field id', twice.length === 0, twice.join());
  check('every field of the edit form has a name', unnamed(edit()).length === 0, unnamed(edit()).map((f) => f.id).join('; '));
  check('the edit form starts with the Meet as it is', id('meet-edit-title').value === 'Sprint review' && id('meet-edit-agenda').value === 'Demo first' && id('meet-edit-ext').value === 'Guest One' && /Other Person/.test(id('meet-edit-people').textContent));
  check('a repeating Meet asks how far the change goes', !!edit().querySelector('[role="radiogroup"][aria-label="Change"]') && !id('meet-edit-recur'));
  await audit('edit');

  type(id('meet-edit-title'), 'Sprint demo');
  await tick();
  // A poll in between must not undo what was typed
  state.applyVirtualRoomPayload(copy(room));
  await tick();
  check('a refresh keeps what was typed', id('meet-edit-title').value === 'Sprint demo');

  replies['meet.update_meet'] = { __refused: 'This Meet has already started.' };
  button('Save changes').click();
  await tick(200);
  check('a refused change stays on its form and says why there', visible(edit()) && id('meet-edit-title').value === 'Sprint demo' && [...dialog().querySelectorAll('[role="alert"]')].some((a) => /already started/.test(a.textContent)));

  button('This and later').click();
  await tick();
  replies['meet.update_meet'] = { ok: true, changed_dates: 2, notified: ['other@example.com'] };
  button('Save changes').click();
  await tick(250);
  const [first, second] = sent('meet.update_meet');
  const meet = room.upcoming_meets[0];
  const wanted = { block_name: meet.name, following: 0, title: 'Sprint demo', work_date: meet.own_date, start_time: '10:00', duration_mins: 45, timezone: 'Europe/London', agenda: 'Demo first' };
  const off = first ? Object.keys(wanted).filter((k) => first[k] !== wanted[k]) : ['nothing sent'];
  check('Save sends the Meet on its own clock', off.length === 0 && String(first.participants) === 'other@example.com' && String(first.external_contacts) === 'Guest One' && !('recurrence' in first), `${off.join()} ${JSON.stringify(first)}`);
  check('"This and later" is sent', !!second && second.following === 1);
  check('a saved change goes back to the list, focus on its Edit button', !edit() && /Client call/.test(text()) && doc.activeElement === id('edit-open-PWB-MEET-1'));

  // ---- Escape closes the form first, the dialog after
  id('edit-open-PWB-MEET-1').click();
  await tick(150);
  key(doc.activeElement, 'Escape');
  await tick(150);
  check('Escape leaves the edit form, not the dialog', !!dialog() && !edit() && doc.activeElement === id('edit-open-PWB-MEET-1'));
  id('edit-open-PWB-MEET-1').click();
  await tick(150);
  button('Cancel edit').click();
  await tick(150);
  check('Cancel edit sends nothing', !edit() && sent('meet.update_meet').length === 2);

  state.showVirtualRoomModal = false;
  await tick(150);
}
module.exports = { smokeMeetDialog };
