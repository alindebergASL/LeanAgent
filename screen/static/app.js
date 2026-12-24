// The whole page. It draws what the server says and decides nothing about approvals.
// Everything a person or a model wrote goes in as text, never as markup.
{
  const $ = id => document.getElementById(id);
  const ABOUT = 'These are the facts your drafts use. Search to see any others.';
  let now = null, tab = '', order = [], timer, toasting;

  const h = (tag, props, ...children) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...children.flat(3).filter(c => c != null && c !== false));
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

  // When anything moves, a second tap can land on a button that was not there for the first one. So
  // for a second after a change every button waits, and looks it, apart from the tabs and Send.
  let settling;
  function moved() {
    clearTimeout(settling);
    document.body.classList.add('settling');
    settling = setTimeout(() => document.body.classList.remove('settling'), 1000);
  }
  document.addEventListener('click', e => {
    if (!document.body.classList.contains('settling') || !e.target.closest('button, summary') || e.target.closest('nav, #say')) return;
    e.preventDefault();
    e.stopPropagation();
  }, true);
  $('sheet').addEventListener('close', moved);

  function toast(text) {
    clearTimeout(toasting);
    // A dialog covers everything outside it, so the words have to be in there with it.
    ($('sheet').open ? $('sheet') : document.body).append($('toast'));
    $('toast').textContent = text;
    toasting = setTimeout(() => $('toast').textContent = '', 5000);
  }

  function open(name, number) {
    moved();
    tab = name;
    $('toast').textContent = '';
    if (name === 'yours' && now) { order = []; drawYours(); }
    for (const s of ['meeting', 'chat', 'yours', 'facts']) $(s).hidden = s !== name;
    for (const b of document.querySelectorAll('nav button'))
      b.dataset.tab === name ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
    $('say').hidden = name !== 'chat';
    const main = document.querySelector('main');
    main.scrollTop = name === 'chat' ? main.scrollHeight : 0;
    if (number) $('draft-' + number)?.scrollIntoView({block: 'start'});
  }

  function show(state) {
    clearTimeout(timer);
    // Also while nothing is going on, since a check may bring news. The demo has nobody else in it.
    if (state.busy || !state.demo) timer = setTimeout(refresh, state.busy ? 1500 : 30000);
    if (JSON.stringify(state) === JSON.stringify(now)) return;
    const before = document.querySelector('main').innerHTML;
    const news = !now || state.chat.length !== now.chat.length || state.busy !== now.busy;
    now = state;
    $('trouble').hidden = !state.trouble;
    $('trouble').textContent = state.trouble;
    document.querySelector('[data-tab=meeting]').hidden = !state.meeting;
    drawTop();
    if (state.meeting) drawMeeting();
    if (news) drawChat();
    drawYours();
    if (!$('words').value) drawFacts(state.facts, ABOUT);
    if (document.querySelector('main').innerHTML !== before) moved();
  }
  const refresh = async () => {
    if (!await act('state', {}, true)) { clearTimeout(timer); timer = setTimeout(refresh, 4000); }
  };

  function drawChat() {
    const last = now.chat.at(-1);
    $('talk').replaceChildren(...now.chat.map(m => h('div', {className: 'said ' + m.who + (m.ended ? ' bad' : '')},
      m.text, m.ended && `${m.text ? '\n' : ''}The job did not finish. It ${m.ended}.`,
      (m.drafts ?? []).map(n => button('Read the draft', () => open('yours', n))),
      m.asks && button('Answer the question', () => open('yours')))),
      now.busy ? h('p', {className: 'dim'}, 'Working on it. You can close this page.')
        : last?.who === 'owner' ? h('p', {className: 'dim'}, 'This was cut off before it finished. Send it again.') : '');
    if (tab === 'chat') document.querySelector('main').scrollTop = 1e9;
  }

  // Only the demo has this: a button for what happens next.
  function drawTop() {
    $('top').hidden = !now.demo;
    if (now.demo) $('top').replaceChildren(
      h('div', {}, `Demo with made-up data and a scripted assistant. You are Naomi. It is ${now.demo.now}.`),
      now.demo.next ? button(`Next: ${now.demo.next}`, async () => {
        const got = await act('next');
        if (got) open('chat');
      }) : h('div', {}, 'The week is over. Reload to start again.'));
  }

  function drawMeeting() {
    const m = now.meeting;
    const lines = m.text.split('\n').filter(l => l.trim());
    $('meeting').replaceChildren(h('h1', {}, m.what),
      h('p', {className: 'when'}, `${m.until}. ` + (m.checked ? `Files last checked ${m.checked}.` : 'Files not checked yet.')),
      m.wrong ? h('p', {className: 'wrong'}, m.wrong) : '',
      h('div', {className: 'agenda'}, lines.length ? lines.map(l => h('p', {}, l.replace(/^- /, ''),
        m.yours.includes(l.trim()) && h('small', {}, 'Your line'))) : h('p', {className: 'dim'}, 'No agenda yet.')),
      h('div', {className: 'row'}, button('Edit the agenda', edit),
        !m.over && button('Check the files now', async () => { if (await act('check')) open('chat'); })),
      h('h2', {}, 'Open items'),
      ...(m.items.length ? m.items.map(item) : [h('p', {className: 'dim'}, 'Nothing is open.')]));
  }

  const item = i => h('div', {className: 'fact'}, h('div', {}, i.text,
    h('small', {}, i.kind === 'to decide' ? 'For you to decide' : i.kind === 'preference' ? 'What you prefer' : i.who,
      i.due && h('span', {className: i.when}, `, ${i.when === 'late' ? 'was due' : 'due'} ${i.due}`),
      i.held && ' · something it rests on changed')),
    button(i.kind === 'to decide' ? 'Decide' : i.kind === 'preference' ? 'Remove' : 'Done', () => settle(i)));

  function settle(i) {
    write(i.kind === 'to decide' ? 'What do you decide?' : 'What became of it?', i.text, '',
      'This takes the item off the list. The assistant sees your words at the next check.', 'Save',
      what => act('settle', {number: i.number, what}));
  }

  function edit() {
    const was = now.meeting.text;
    write('Edit the agenda', 'One point a line. Your lines stay word for word, and lines you take out stay out.', was,
      'Your lines are private. The assistant is told to keep them out of anything for someone else, but it can slip, so read each draft.', 'Save the agenda',
      text => act('agenda', {was, text}), 12);
  }

  // A sheet with one box to write in.
  function write(name, about, value, small, save, send, rows = 4) {
    const box = h('textarea', {id: 'right', rows, value});
    sheet(name, h('label', {htmlFor: 'right'}, about), box, h('p', {className: 'dim'}, small),
      h('div', {className: 'row'}, button(save, async () => {
        const got = await send(box.value);
        if (got) { $('sheet').close(); after(got); }
      }, 'main'), button('Cancel', () => $('sheet').close())));
  }

  // After a change to a fact: say which drafts it put on hold, and go to them.
  function after(got) {
    const n = got.affected?.length;
    if (n) open('yours', got.affected[0]);
    toast(n ? `Saved. ${n === 1 ? 'One draft is' : n + ' drafts are'} on hold.` : 'Saved.');
  }

  const question = q => h('article', {className: 'draft ask'}, h('p', {}, 'Did this change?'), h('div', {className: 'in'},
    h('div', {className: 'change'}, h('b', {}, 'You had saved'), q.was.map(w => h('p', {}, w)),
      h('b', {}, 'It would now say'), h('p', {}, q.text),
      h('b', {}, q.told ? 'Because you told the assistant' : 'You did not say this'),
      h('p', {}, q.told || 'The assistant concluded it in a check of the meeting.')),
    q.strange.length ? h('p', {className: 'late'}, `Look closely: you did not write ${q.strange.join(', ')}.`) : null,
    h('div', {className: 'row'}, button('Yes, it changed', () => answer(q, true), 'main'), button('No', () => answer(q, false)),
      button('Yes, in my words', () => write('What is right?', 'Your own words', q.body, 'These take the place of what you had saved.',
        'Save', text => act('answer', {number: q.number, yes: true, text}))))));

  async function answer(q, yes) {
    const got = await act('answer', {number: q.number, yes});
    if (got) { $('sheet').close(); after(got); }
  }

  const titles = {hold: 'On hold: a fact it uses has changed', ask: 'Depends on your answer',
    ready: 'Ready for you', old: 'Replaced by a newer draft'};
  function title(d) {
    if (d.approved) return {hold: 'You approved this, but a fact has changed since',
      ask: 'You approved this, but it depends on your answer'}[d.kind] ?? 'Approved. Nothing was sent';
    return d.kind === 'old' && !d.state.startsWith('replaced') ? 'No longer in use: ' + d.state : titles[d.kind];
  }

  // The draft's own words, with the lines that repeat a figure from before a change marked.
  const words = d => h('div', {className: 'text'}, d.text.split('\n').flatMap((line, i) =>
    [i ? '\n' : '', d.still.includes(line) ? h('mark', {}, line) : line]));

  const changes = d => d.changes.map(c => h('div', {className: 'change'},
    c.file && h('b', {}, `In the file ${c.file}`),
    h('b', {}, 'Before'), h('p', {}, c.was),
    h('b', {}, c.taken_back ? 'Taken back. This stands again' : 'Now'),
    c.now.length ? c.now.map(n => [h('p', {}, n.text),
      !n.settled && h('p', {className: 'late'}, 'This rests on something that changed too, so it is not settled.')])
      : h('p', {}, c.file ? 'No longer in the file.' : 'Nothing stands in its place.'),
    c.reason && [h('b', {}, 'Reason'), h('p', {}, c.reason)]));

  // Which draft is meant goes in the message, and the rest is for the owner to type.
  const change = d => button('Ask for a change', () => {
    open('chat');
    $('message').value = `Draft #${d.number}: `;
    $('message').focus();
  });

  const redo = d => button('Have it done again', async () => {
    const sent = await act('say', {text: `Redo draft #${d.number}. Something it uses has changed.`});
    if (sent) { $('sheet').close(); open('chat'); }
  }, 'main');

  // Copying is the moment a draft leaves, so look again first. A page left open may not know of a change.
  // Safari only allows a copy that starts with the tap, so the text goes along as a promise.
  const copy = d => button('Copy the text', async () => {
    let why = 'This browser did not allow the copy.';
    const text = act('state').then(got => {
      const newest = got?.drafts.find(o => o.number === d.number);
      if (newest?.approved && newest.kind === 'ready') return new Blob([newest.text], {type: 'text/plain'});
      why = got ? 'Not copied. This draft no longer stands as you approved it.' : 'Not copied. LeanAgent could not check it.';
      throw new Error(why);
    });
    text.catch(() => {});
    try {
      await navigator.clipboard.write([new ClipboardItem({'text/plain': text})]);
      why = 'Copied.';
    } catch { await text.catch(() => {}); }
    toast(why);
  });

  const written = d => h('p', {className: 'dim written'}, `Written ${d.written}`);

  function drawDraft(d) {
    const past = d.kind === 'old', waiting = !past && !d.approved;
    return h('article', {id: 'draft-' + d.number, className: 'draft ' + (d.approved && d.kind === 'ready' ? 'done' : d.kind)},
      h('p', {}, title(d)),
      h('div', {className: 'in'}, written(d), words(d),
        d.labels.length ? h('p', {className: 'dim'}, 'Limited to: ' + d.labels.join(', ')) : null,
        !past && changes(d),
        !past && h('div', {className: 'row'},
          d.kind === 'hold' ? redo(d) : null,
          waiting && d.kind !== 'hold' && button('Approve', () => approve(d), d.kind === 'ready' ? 'main' : ''),
          waiting && d.kind === 'ready' && change(d),
          waiting && button('Not needed', async () => { if (await act('drop', {number: d.number})) toast('Thrown away.'); }),
          d.approved && d.kind === 'ready' && copy(d)),
        !past && d.rests_on.length ? h('details', {}, h('summary', {}, 'Facts it uses'), d.rests_on.map(fact))
          : !past && h('p', {className: 'dim none'}, 'The assistant listed no facts for this draft, so check its figures yourself.')));
  }

  function drawYours() {
    const opened = new Set([...document.querySelectorAll('.draft details[open]')].map(e => e.closest('.draft').id));
    const older = $('older')?.open;
    const live = now.drafts.filter(d => d.kind !== 'old'), past = now.drafts.filter(d => d.kind === 'old');
    const rank = d => d.kind === 'hold' ? 0 : d.kind === 'ask' ? 1 : d.approved ? 3 : 2;
    // Sorted when the list is opened, and then left in place: if the next draft moved up when one is
    // approved, a second tap would approve that one too.
    const place = d => order.includes(d.number) ? order.indexOf(d.number) : order.length;
    live.sort((a, b) => place(a) - place(b) || rank(a) - rank(b));
    order = live.map(d => d.number);
    $('yours').replaceChildren(h('h1', {}, 'For you'), ...now.questions.map(question), h('h2', {}, 'Drafts'),
      ...(live.length ? live.map(drawDraft) : [h('p', {className: 'dim'}, 'No drafts yet. Ask for one in the chat.')]),
      past.length ? h('details', {id: 'older', open: older}, h('summary', {}, `Older drafts (${past.length})`), past.map(drawDraft)) : '');
    for (const id of opened) { const e = $(id)?.querySelector('details'); if (e) e.open = true; }
    const waiting = live.filter(d => rank(d) < 3).length + now.questions.length;
    $('count').textContent = waiting;
    $('count').hidden = !waiting;
  }

  async function approve(d) {
    const got = await act('approve', {number: d.number});
    if (got?.review) return review(got.review);
    if (got) toast('Approved. Nothing was sent.');
    else refresh();
  }

  // The second step. The code stands for this draft with exactly the questions shown here.
  function review(d) {
    const anyway = button('Approve it as it is', async () => {
      const got = await act('approve', {number: d.number, code: d.code});
      if (!got) return;
      if (got.review) { toast('There is a new question. Look again.'); return review(got.review); }
      $('sheet').close(); toast('Approved as it is. Nothing was sent.');
    });
    sheet('Answer this first?', h('p', {}, 'Whether this draft is right depends on your answer.'), d.asked.map(question),
      h('h2', {}, 'The whole draft'), h('div', {className: 'sheet'}, written(d), words(d)),
      h('div', {className: 'row'}, anyway, button('Not now', () => $('sheet').close())));
  }

  function sheet(name, ...inside) {
    moved();
    $('sheet').replaceChildren(h('h1', {}, name), ...inside.flat());
    if (!$('sheet').open) $('sheet').showModal();
    $('sheet').scrollTop = 0;
  }

  const fact = f => h('div', {className: 'fact'},
    h('div', {}, f.text, h('small', {}, f.file ? `From the file ${f.file}` : f.from === 'owner' ? 'From you' : 'Noted by the assistant',
      {replaced: ' · replaced since', 'on hold': ' · based on something that changed', unconfirmed: ' · waits for your answer'}[f.state])),
    f.file || !['current', 'on hold'].includes(f.state) ? null : button('Correct', () => correct(f)));

  function drawFacts(facts, about) {
    $('known').replaceChildren(h('p', {className: 'dim'}, about), ...facts.map(fact));
  }

  function correct(f) {
    write('Correct this fact', 'What is right?', f.body,
      'The old words are kept in the record. Drafts that use this fact go on hold.', 'Save the correction', async text => {
        const got = await act('correct', {number: f.number, text});
        if (got) { $('words').value = ''; drawFacts(got.facts, ABOUT); }
        return got;
      });
  }

  $('find').onsubmit = async e => {
    e.preventDefault();
    const words = $('words').value.trim();
    if (!words) return drawFacts(now.facts, ABOUT);
    const got = await act('search', {words});
    if (got) drawFacts(got.found, got.found.length ? `Found for “${words}”.` : 'Nothing found. Try other words.');
  };
  $('words').oninput = () => $('words').value || $('find').requestSubmit();

  $('say').onsubmit = async e => {
    e.preventDefault();
    const text = $('message').value;
    if (text.trim() && await act('say', {text})) $('message').value = '';
  };
  for (const b of document.querySelectorAll('nav button')) b.onclick = () => {
    open(b.dataset.tab);
    document.body.classList.remove('settling');     // the finger is on the tabs, which stay where they are
  };
  // A phone puts the page to sleep, so look again when it comes back.
  document.addEventListener('visibilitychange', () => document.hidden || now && refresh());

  window.startScreen = async () => { open('chat'); if (await act('state')) open(now.meeting ? 'meeting' : 'chat'); else timer = setTimeout(refresh, 4000); };
  if (!document.querySelector('script[data-demo]')) startScreen();
}
