// The whole page. It draws what the server says and decides nothing about approvals.
// Everything a person or a model wrote goes in as text, never as markup.
{
  const $ = id => document.getElementById(id);
  let now = null, tab = 'chat', order = [], timer, toasting;

  const h = (tag, props, ...children) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...children.flat().filter(c => c != null && c !== false));
    return e;
  };
  const button = (text, onclick, className = '') => h('button', {type: 'button', onclick, className}, text);

  // window.leanagent is set by the demo, which runs the same Python inside the page.
  async function call(action, given = {}) {
    if (window.leanagent) return window.leanagent(action, given);
    const r = await fetch('api/' + action, {method: 'POST', body: JSON.stringify(given),
      headers: {'Content-Type': 'application/json', 'X-Key': location.hash.slice(1)}});
    return r.json();
  }

  // One action at a time, so that a second tap never lands on something that has changed.
  let going = false;
  async function act(action, given, quiet) {
    if (going) return null;
    going = true;
    try {
      const got = await call(action, given);
      if (got.error) { toast(got.error); return null; }
      if (got.chat) show(got);
      return got;
    } catch {
      if (!quiet) toast('No answer from LeanAgent. Nothing you see here is lost; try again.');
      return null;
    } finally { going = false; }
  }

  function toast(text) {
    clearTimeout(toasting);
    // A dialog covers everything outside it, so the words have to be in there with it.
    ($('sheet').open ? $('sheet') : document.body).append($('toast'));
    $('toast').textContent = text;
    toasting = setTimeout(() => $('toast').textContent = '', 5000);
  }

  function open(name, number) {
    tab = name;
    $('toast').textContent = '';
    if (name === 'drafts' && now) { order = []; drawDrafts(); }
    for (const s of ['chat', 'drafts', 'facts']) $(s).hidden = s !== name;
    for (const b of document.querySelectorAll('nav button'))
      b.dataset.tab === name ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
    $('say').hidden = name !== 'chat';
    const main = document.querySelector('main');
    main.scrollTop = name === 'chat' ? main.scrollHeight : 0;
    if (number) $('draft-' + number)?.scrollIntoView({block: 'start'});
  }

  function show(state) {
    const news = !now || state.chat.length !== now.chat.length || state.busy !== now.busy;
    now = state;
    if (news) drawChat();
    drawDrafts();
    if (!$('words').value) drawFacts(state.facts, 'These are the facts your drafts use. Search to see any others.');
    clearTimeout(timer);
    if (state.busy) timer = setTimeout(refresh, 1500);
  }
  const refresh = async () => {
    if (!await act('state', {}, true)) { clearTimeout(timer); timer = setTimeout(refresh, 4000); }
  };

  function drawChat() {
    const last = now.chat.at(-1);
    $('talk').replaceChildren(...now.chat.map(m => h('div', {className: 'said ' + m.who + (m.ended ? ' bad' : '')},
      m.text, m.ended && `${m.text ? '\n' : ''}The job did not finish. It ${m.ended}.`,
      (m.drafts ?? []).map(n => button('Read the draft', () => open('drafts', n))))),
      now.busy ? h('p', {className: 'dim'}, 'Working on it. You can close this page.')
        : last?.who === 'owner' ? h('p', {className: 'dim'}, 'This was cut off before it finished. Send it again.') : '');
    if (tab === 'chat') document.querySelector('main').scrollTop = 1e9;
  }

  const titles = {hold: 'On hold: a fact it uses has changed', check: 'Check this first: something changed',
    ready: 'Ready for you', old: 'Replaced by a newer draft'};
  function title(d) {
    if (d.approved) return {hold: 'You approved this, but a fact has changed since',
      check: 'You approved this, but something changed since'}[d.kind] ?? 'Approved. Nothing was sent';
    return d.kind === 'old' && !d.state.startsWith('replaced') ? 'No longer in use: ' + d.state : titles[d.kind];
  }

  // The draft's own words, with the lines that repeat a figure from before a change marked.
  const words = d => h('div', {className: 'text'}, d.text.split('\n').flatMap((line, i) =>
    [i ? '\n' : '', d.still.includes(line) ? h('mark', {}, line) : line]));

  const changes = d => d.changes.map(c => h('div', {className: 'change'},
    h('b', {}, 'Before'), h('p', {}, c.was),
    h('b', {}, c.taken_back ? 'Taken back. This stands again' : 'Now'),
    c.now.length ? c.now.map(n => h('p', {}, n)) : h('p', {}, 'Nothing stands in its place.'),
    c.reason && [h('b', {}, 'Reason'), h('p', {}, c.reason)]));

  // Which draft is meant goes in the message, and the rest is for the owner to type.
  const change = d => button('Ask for a change', () => {
    open('chat');
    $('message').value = `Draft #${d.number}: `;
    $('message').focus();
  });

  const redo = d => button('Have it done again', async () => {
    const sent = await act('say', {text: `Redo draft #${d.number}. Something it may rest on has changed.`});
    if (sent) { $('sheet').close(); open('chat'); }
  }, 'main');

  function drawDraft(d) {
    const past = d.kind === 'old', waiting = !past && !d.approved;
    return h('article', {id: 'draft-' + d.number, className: 'draft ' + (d.approved && d.kind === 'ready' ? 'done' : d.kind)},
      h('p', {}, title(d)),
      h('div', {className: 'in'}, words(d),
        d.labels.length ? h('p', {className: 'dim'}, 'Limited to: ' + d.labels.join(', ')) : null,
        !past && changes(d),
        !past && h('div', {className: 'row'},
          d.kind === 'hold' || d.approved && d.kind === 'check' ? redo(d) : null,
          waiting && d.kind === 'ready' && button('Approve', () => approve(d), 'main'),
          waiting && d.kind === 'ready' && change(d),
          waiting && d.kind === 'check' && button('Decide', () => approve(d), 'main'),
          d.approved && d.kind === 'ready' && button('Copy the text', () => navigator.clipboard.writeText(d.text)
            .then(() => toast('Copied.'), () => toast('This browser did not allow the copy.')))),
        !past && d.rests_on.length ? h('details', {}, h('summary', {}, 'Facts it uses'), d.rests_on.map(fact))
          : !past && h('p', {className: 'dim none'}, 'The assistant listed no facts for this draft, so check its figures yourself.')));
  }

  function drawDrafts() {
    const opened = new Set([...document.querySelectorAll('.draft details[open]')].map(e => e.closest('.draft').id));
    const older = $('older')?.open;
    const live = now.drafts.filter(d => d.kind !== 'old'), past = now.drafts.filter(d => d.kind === 'old');
    const rank = d => d.kind === 'hold' ? 0 : d.kind === 'check' ? 1 : d.approved ? 3 : 2;
    // Sorted when the list is opened, and then left in place: if the next draft moved up when one is
    // approved, a second tap would approve that one too.
    const place = d => order.includes(d.number) ? order.indexOf(d.number) : order.length;
    live.sort((a, b) => place(a) - place(b) || rank(a) - rank(b));
    order = live.map(d => d.number);
    $('drafts').replaceChildren(h('h1', {}, 'Drafts'),
      ...(live.length ? live.map(drawDraft) : [h('p', {className: 'dim'}, 'No drafts yet. Ask for one in the chat.')]),
      past.length ? h('details', {id: 'older', open: older}, h('summary', {}, `Older drafts (${past.length})`), past.map(drawDraft)) : '');
    for (const id of opened) { const e = $(id)?.querySelector('details'); if (e) e.open = true; }
    const waiting = live.filter(d => rank(d) < 3).length;
    $('count').textContent = waiting;
    $('count').hidden = !waiting;
  }

  async function approve(d) {
    const got = await act('approve', {number: d.number});
    if (got?.review) return review(got.review);
    if (got) toast('Approved. Nothing was sent.');
    else refresh();
  }

  // The second step. The code stands for this draft with exactly the changes shown here.
  // The button that approves wakes up late, so that a second tap on Decide cannot reach it.
  function review(d) {
    const anyway = button('Approve it as it is', async () => {
      const got = await act('approve', {number: d.number, code: d.code});
      if (!got) return;
      if (got.review) { toast('Something else changed just now. Look again.'); return review(got.review); }
      $('sheet').close(); toast('Approved as it is. Nothing was sent.');
    });
    anyway.disabled = true;
    setTimeout(() => anyway.disabled = false, 1000);
    sheet('Is this draft still right?',
      h('p', {}, 'The assistant read this before it wrote the draft, and it has changed since. '
        + 'The assistant did not say that the draft uses it.'), changes(d),
      h('h2', {}, d.still.length ? 'The draft still has a figure from before' : 'The whole draft'),
      h('div', {className: 'sheet'}, words(d)),
      h('div', {className: 'row'}, redo(d), anyway), h('div', {className: 'row'}, button('Not now', () => $('sheet').close())));
  }

  function sheet(name, ...inside) {
    $('sheet').replaceChildren(h('h1', {}, name), ...inside.flat());
    if (!$('sheet').open) $('sheet').showModal();
    $('sheet').scrollTop = 0;
  }

  const fact = f => h('div', {className: 'fact'},
    h('div', {}, f.text, h('small', {}, `${f.from === 'owner' ? 'From you' : 'Noted by the assistant'}, ${f.date}`,
      f.state === 'replaced' && ' · replaced since', f.state === 'on hold' && ' · based on something that changed')),
    f.state === 'replaced' ? null : button('Correct', () => correct(f)));

  function drawFacts(facts, about) {
    $('known').replaceChildren(h('p', {className: 'dim'}, about), ...facts.map(fact));
  }

  function correct(f) {
    const box = h('textarea', {id: 'right', rows: 4, value: f.text});
    sheet('Correct this fact', h('label', {htmlFor: 'right'}, 'What is right?'), box,
      h('p', {className: 'dim'}, 'The old words are kept in the record. Drafts that use this fact go on hold.'),
      h('div', {className: 'row'}, button('Save the correction', async () => {
        const got = await act('correct', {number: f.number, text: box.value});
        if (!got) return;
        $('sheet').close();
        $('words').value = '';
        drawFacts(got.facts, 'These are the facts your drafts use. Search to see any others.');
        const n = got.affected.length;
        if (n) open('drafts', got.affected[0]);
        toast(n ? `Saved. ${n === 1 ? 'One draft needs' : n + ' drafts need'} another look.` : 'Saved. No draft is affected.');
      }, 'main'), button('Cancel', () => $('sheet').close())));
  }

  $('find').onsubmit = async e => {
    e.preventDefault();
    const words = $('words').value.trim();
    if (!words) return drawFacts(now.facts, 'These are the facts your drafts use. Search to see any others.');
    const got = await act('search', {words});
    if (got) drawFacts(got.found, got.found.length ? `Found for “${words}”.` : 'Nothing found. Try other words.');
  };
  $('words').oninput = () => $('words').value || $('find').requestSubmit();

  $('say').onsubmit = async e => {
    e.preventDefault();
    const text = $('message').value;
    if (text.trim() && await act('say', {text})) $('message').value = '';
  };
  for (const b of document.querySelectorAll('nav button')) b.onclick = () => open(b.dataset.tab);
  // A phone puts the page to sleep, so look again when it comes back.
  document.addEventListener('visibilitychange', () => document.hidden || now && refresh());

  window.startScreen = async () => { open('chat'); if (!await act('state')) timer = setTimeout(refresh, 4000); };
  if (!document.querySelector('script[data-demo]')) startScreen();
}
