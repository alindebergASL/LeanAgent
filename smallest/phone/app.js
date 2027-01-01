// The page. It draws what `Desk.view` gives, and decides nothing.
{
  const $ = id => document.getElementById(id);
  const ask = (action, given = {}) => window.leanagent(action, given);
  const h = (tag, set = {}, ...inside) => {      // values are always text, never markup
    const e = Object.assign(document.createElement(tag), set);
    e.append(...inside.flat(9).filter(x => x != null && x !== false && x !== ''));
    return e;
  };
  const button = (text, does, main) => h('button', {type: 'button', textContent: text, className: main ? 'main' : '', onclick: does});
  let page, steps, editing = null, sure = '', trouble = {}, news = '', open = new Set(), still = 0;

  // Whatever has moved must not be tapped by a second tap that was meant for something else.
  const settle = () => {
    clearTimeout(still);
    const all = document.querySelectorAll('#screen button, #days button');
    all.forEach(b => b.disabled = true);
    still = setTimeout(() => all.forEach(b => b.disabled = false), 800);
  };

  async function act(action, given, where) {
    const got = await ask(action, given);
    trouble = got.error ? {[where]: got.error} : {};
    news = !got.error && action === 'yes' ? `Sent. ${got.ok ?? ''}` : '';
    sure = '';
    await draw();
    return !got.error;
  }

  async function draw(opening = false) {
    const got = await ask('view', {opening});
    if (got.error) return void $('screen').replaceChildren(h('p', {className: 'error', textContent: got.error}));
    page = got.ok;
    steps = (await ask('steps')).ok;
    render();
  }

  // Tapping a sentence opens the whole mail around it.
  async function read(file, words) {
    const got = await ask('file', {name: file}), text = got.ok?.text ?? got.error;
    const find = new RegExp(words.split(/\s+/).map(w => w.replace(/[^\p{L}\p{N}]/gu, '\\$&').replace(/\\["“”]/g, '["“”]').replace(/\\['’]/g, "['’]")).join('\\s+'), 'u').exec(text);
    const parts = find ? [text.slice(0, find.index), h('mark', {textContent: find[0]}), text.slice(find.index + find[0].length)] : [text];
    $('mail').replaceChildren(h('pre', {}, parts), button('Close', () => $('mail').close(), true));
    $('mail').showModal();
  }
  const quote = (words, who, file) => [h('blockquote', {textContent: words.replace(/^\|\s*|\s*\|$/g, '').replace(/\s*\|\s*/g, ' · ')}), h('button', {type: 'button', className: 'link small', textContent: `${who || file}. Read all of it`, onclick: () => read(file, words)})];

  function due(r) {
    const [day, ...more] = r.when.replace(/ (January|February|March|April|May|June|July|August|September|October|November|December)/, m => m.slice(0, 4)).split(/ (?=\d+ )|, /);
    const late = r.late && !r.closed && !r.answered;
    return h('details', {open: open.has(r.name), className: r.closed ? 'closed' : '', ontoggle: e => e.target.open ? open.add(r.name) : open.delete(r.name)},
      h('summary', {},
        h('div', {className: 'when' + (late ? ' late' : '')}, day, h('span', {textContent: more.join(', ')}), late && h('span', {textContent: 'Late'})),
        h('div', {className: 'what'}, h('b', {textContent: r.what}), h('span', {className: 'dim small', textContent: [r.who === 'me' ? 'You' : r.who, r.new && 'new', r.was && `was ${r.was}`, r.answered && !r.closed && 'you have answered'].filter(Boolean).join(' · ')}))),
      h('div', {className: 'inside'},
        r.words && quote(r.words, r.says, r.from),
        r.closed && r.why && [h('p', {className: 'small dim', textContent: 'Closed because:'}), quote(r.why, r.ended, r.closed)],
        r.closed && !r.why && h('p', {className: 'small dim', textContent: 'You closed this.'}),
        !r.closed && r.letter && h('p', {}, h('button', {type: 'button', className: 'link', textContent: 'A letter about this waits below', onclick: () => $(`letter-${r.letter}`).scrollIntoView({behavior: 'smooth'})})),
        trouble[r.name] && h('p', {className: 'error', textContent: trouble[r.name]}),
        h('div', {className: 'row'}, r.closed ? button('Open it again', () => act('reopen', {name: r.name}, r.name)) : button('Done', () => act('done', {name: r.name}, r.name)))));
  }

  function form(x) {
    const e = editing, moved = x && x.text !== e.old, gone = !x;
    const field = (id, label, kind) => h('label', {}, label, h(kind, {id, value: e[id], oninput: ev => e[id] = ev.target.value}));
    return h('article', {id: 'letter-edit'}, h('header', {}, h('b', {textContent: 'Your words'})),
      (moved || gone) && h('div', {}, h('p', {className: 'error', textContent: gone ? 'The assistant has taken this letter back meanwhile, or it is gone. Your words are still here, to copy.' : 'The assistant changed this letter while you were writing. Your words are still here. The new letter says:'}),
        moved && h('p', {className: 'body', textContent: x.body})),
      h('div', {}, field('to', 'To', 'input'), field('subject', 'Subject', 'input'), field('body', 'Letter', 'textarea'),
        trouble[e.name] && !moved && h('p', {className: 'error', textContent: trouble[e.name]})),
      h('div', {className: 'foot', style: 'margin-top:14px'}, h('div', {className: 'row'},
        !gone && button(moved ? 'Use mine instead' : 'Save', async () => {
          if (await act('edit', {name: e.name, old: moved ? x.text : e.old, to: e.to, subject: e.subject, body: e.body}, e.name)) { editing = null; render(); }
        }, true),
        button(gone ? 'Close' : 'Leave it as it was', () => { editing = null; trouble = {}; render(); }))));
  }

  function letter(x) {
    if (editing?.name === x.name) return form(x);
    const go = x.word === 'GO', reason = x.word.replace(/^WAIT\W*/, '');
    const facts = x.grounds.map(g => ({...g, for: g.for.filter(f => !f.includes('@'))})).filter(g => g.for.length);
    const address = x.missing.filter(f => f.includes('@')), without = x.missing.filter(f => !f.includes('@'));
    const strange = x.new.join(' and ');
    // Somebody the owner never wrote to gets a letter only after a tap that names the address.
    const yes = (text, seen) => button(text, () => strange && !seen ? (sure = `new ${x.name}`, render()) : act('yes', {name: x.name, text: x.text, word: x.word, new: x.new}, x.name), true);
    return h('article', {id: `letter-${x.name}`},
      h('header', {}, h('b', {textContent: x.subject}), h('span', {className: 'dim small', textContent: `To ${x.to}${x.cc ? `, ${x.cc}` : ''}`}),
        strange && h('p', {className: 'late small', textContent: `You have never written to ${strange}.`}),
        address.length > 0 && h('p', {className: 'late small', textContent: `No mail or file of yours has the address ${address.join(', ')}.`})),
      h('p', {className: 'verdict' + (go ? '' : ' wait'), textContent: go ? 'The assistant says it can go' : x.fresh ? `Wait: ${reason[0].toUpperCase()}${reason.slice(1)}` : 'The assistant hasn’t weighed this letter as it is now. It does so when you say yes.'}),
      x.yours && h('p', {className: 'small', style: 'margin-top:12px'}, 'You wrote in this one, so the assistant leaves it as it is. ', h('button', {type: 'button', className: 'link', textContent: 'Let it change this letter again', onclick: () => act('back', {name: x.name, text: x.text}, x.name)})),
      h('div', {className: 'body'}, x.body.split('\n').map((l, i) => [i ? '\n' : '', x.changed.includes(l) ? h('mark', {textContent: l}) : l])),
      x.changed.length > 0 && h('p', {className: 'small dim', textContent: 'Marked: changed since you last looked.'}),
      h('section', {className: 'rests'}, h('h3', {textContent: facts.length || without.length ? 'Where the dates and figures are from' : 'There are no dates or figures in this letter.'}),
        facts.map(g => h('div', {className: 'ground'}, h('b', {textContent: g.for.join(', ')}), quote(g.words, g.who, g.file))),
        without.length > 0 && h('p', {className: 'late', textContent: `Not found in your mails or files: ${without.join(', ')}`}),
        x.since.length > 0 && h('p', {className: 'small dim', textContent: `Came in since it was written: ${x.since.map(s => `“${s.subject}” from ${s.who}`).join('; ')}`})),
      h('div', {className: 'foot'}, trouble[x.name] && h('p', {className: 'error', style: 'margin:0 0 12px', textContent: trouble[x.name].includes(x.word) ? 'Not sent, because of what came in. See above.' : trouble[x.name]}),
        sure === `new ${x.name}` && h('p', {className: 'error', style: 'margin:0 0 12px', textContent: `You have never written to ${strange}. Look at the address. Is it right?`}),
        h('div', {className: 'row'}, sure === `new ${x.name}` ? [yes(`Yes, send it to ${strange}`, true), button('Not now', () => { sure = ''; render(); })] : sure === x.name ? [yes('Send it all the same'), button('Not now', () => { sure = ''; render(); })] : sure === `no ${x.name}` ? [button('Throw it away', () => act('no', {name: x.name}, x.name)), button('Keep it', () => { sure = ''; render(); })] : [
          go || !x.fresh ? yes('Yes, send it') : button('Send it anyway', () => { sure = x.name; render(); }),
          button('Edit', () => { editing = {name: x.name, old: x.text, to: x.to, subject: x.subject, body: x.body}; trouble = {}; render(); $('letter-edit').scrollIntoView(); }),
          button('No', () => { sure = `no ${x.name}`; render(); })])));
  }

  // A line of the assistant's notes: what is new in it, and the mails it names.
  const line = x => [x.line && h('b', {textContent: `${x.line.replace(/^(- |#+ )/, '')}: `}), x.words.join(' ').replace(/^(- |#+ )/, '')];
  function notes(p) {
    return h('article', {}, h('header', {}, h('b', {textContent: p.name}), !p.there && h('p', {className: 'late small', textContent: 'This page is gone.'})),
      p.new.map(x => h('div', {className: 'ground'}, h('p', {}, line(x)),
        x.mails.length ? x.mails.map(m => h('button', {type: 'button', className: 'link small', textContent: `Names a mail: ${m.who || m.file}. Read it`, onclick: () => read(m.file, m.file)})) : h('p', {className: 'small dim', textContent: 'Names no mail.'}))),
      p.gone.length > 0 && h('details', {className: 'gone', open: open.has(p.name), ontoggle: e => e.target.open ? open.add(p.name) : open.delete(p.name)},
        h('summary', {textContent: `Taken out or replaced: ${p.gone.length === 1 ? '1 line' : `${p.gone.length} lines`}`}), p.gone.map(x => h('p', {className: 'small'}, h('s', {}, line(x))))),
      p.there && h('div', {className: 'foot'}, h('button', {type: 'button', className: 'link', textContent: 'Read the whole page', onclick: () => read(p.name, p.name)})));
  }

  function render() {
    const late = page.due.filter(r => r.late && !r.answered).length, top = scrollY;
    const told = (steps?.notice ?? '').split('\n').filter(l => !l.startsWith('A letter ')).join('\n');       // the letters themselves are below
    const gone = editing && !page.letters.some(x => x.name === editing.name);
    $('screen').replaceChildren(...[
      h('p', {className: 'dim', textContent: page.now}), h('h1', {textContent: 'What is due'}),
      h('p', {className: late ? 'late' : 'dim', textContent: late ? `${late} late, ${page.due.length - late} more` : page.due.length ? 'Nothing is late.' : 'Nothing is due.'}),
      h('div', {style: 'margin-top:14px'}, page.due.map(due)),
      page.closed.length > 0 && [h('p', {className: 'dim', style: 'margin-top:20px', textContent: 'Closed in the last week'}), h('div', {}, page.closed.map(due))],
      told && h('div', {className: 'notice', style: 'margin-top:28px', textContent: told}),
      h('h2', {textContent: 'Letters'}),
      h('p', {className: 'dim', textContent: page.letters.length ? 'Your yes sends exactly the words you see.' : 'No letter waits.'}),
      news && h('div', {className: 'notice', role: 'status'}, news, page.due.filter(r => r.answered && r.who === 'me').map(r => h('div', {className: 'row'}, h('span', {textContent: `Is this done now? ${r.what}`}), button('Yes, done', async () => { const said = news; await act('done', {name: r.name}, r.name); news = said; render(); })))),
      gone && form(null), page.letters.map(letter),
      page.notes.length > 0 && [h('h2', {textContent: 'New in the assistant’s notes'}),
        h('p', {className: 'dim', textContent: 'It relies on these later. Look for anything you didn’t say, or that a mail shouldn’t decide.'}), page.notes.map(notes),
        trouble.notes && h('p', {className: 'error', textContent: trouble.notes}),
        h('div', {className: 'row'}, button('I have read these', () => act('noted', {version: page.version}, 'notes')))],
      page.sent.length > 0 && [h('h2', {textContent: 'Sent'}), page.sent.map(s => h('p', {textContent: `${s.subject}, to ${s.to}`}))],
    ].flat(9).filter(Boolean));
    $('days').hidden = false;
    $('days').replaceChildren(h('div', {}, h('span', {className: 'small', textContent: 'Made-up mail. The assistant is a script.'}),
      steps?.next ? button(`Next: ${steps.next}`, async () => { await ask('next'); await begin(); if (!editing) scrollTo(0, 0); }) : button('Start over', () => location.reload())));
    scrollTo(0, top);
    settle();
  }

  // What is due needs no model and is there at once. Then the assistant weighs the letters again.
  async function begin() {
    trouble = {}; news = ''; sure = '';
    await draw(true);
    await ask('start');
    await draw();
  }
  window.startScreen = begin;
}
