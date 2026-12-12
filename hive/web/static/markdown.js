// A note's text as Markdown, built element by element from markdown-it's tokens, never as HTML: whatever anyone
// wrote (an agent, another person) can only be text, a few kinds of block, and links of three sorts: a web page,
// a note of this hive (as Hive reads it: textlinks.to_address), or none.
(() => {
  const parser = window.markdownit({html: false, linkify: true});
  const BLOCKS = {paragraph: 'p', bullet_list: 'ul', ordered_list: 'ol', list_item: 'li', blockquote: 'blockquote', table: 'table',
    thead: 'thead', tbody: 'tbody', tr: 'tr', th: 'th', td: 'td', strong: 'strong', em: 'em', s: 's'};
  const OFF = 'This link was turned off: it could run code';

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === 'text') e.textContent = v; else if (k === 'click') e.addEventListener('click', v); else e.setAttribute(k, v);
    }
    for (const kid of kids) e.append(kid);
    return e;
  }

  function target(href, here) {
    if (/^(https?:|mailto:)/i.test(href)) return {url: href};
    if (/^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith('/')) return {off: true};
    let path;
    try { path = decodeURIComponent(href.split('#')[0].split('?')[0]); } catch (e) { return {off: true}; }
    if (!path.endsWith('.md')) return {};
    const parts = here.split('/').slice(0, -1);
    for (const part of path.split('/')) {
      if (part === '..') { if (!parts.length) return {}; parts.pop(); } else if (part && part !== '.') parts.push(part);
    }
    return {note: parts.join('/').slice(0, -3)};
  }

  function noteText(text, here, {find, open, handle}) {
    const noteLink = (note, kids) => note
      ? el('a', {href: '#node=' + encodeURIComponent(note.id), class: 'mdnote', title: note.title,
        click: ev => { ev.preventDefault(); open(note.id, ev); }}, ...kids)
      : el('span', {class: 'mdgone', title: 'Not in this hive'}, ...kids);
    const handled = words => {  // [2293] in the text: a note's handle; [[2293|label|type]], not saved yet, a link
      const out = [];
      let at = 0;
      for (const m of words.matchAll(/\[\[([^\]|\n]+)(?:\|([^\]|\n]*))?(?:\|[^\]\n]*)?\]\]|\[[0-9a-z]{4,}\]/g)) {
        const ref = m[1] && m[1].trim(), note = ref ? handle('[' + ref + ']') || find(ref) : handle(m[0]);
        if (!note && !ref) continue;
        out.push(words.slice(at, m.index), noteLink(note, [ref ? (m[2] || '').trim() || (note ? note.title : ref) : m[0]]));
        at = m.index + m[0].length;
      }
      return [...out, words.slice(at)].filter(x => x !== '');
    };
    const inline = tokens => {
      const stack = [{kids: []}];
      const put = (...nodes) => stack[stack.length - 1].kids.push(...nodes);
      for (const t of tokens) {
        if (t.type === 'text') put(...(stack.some(level => level.t && level.t.type === 'link_open') ? [t.content] : handled(t.content)));
        else if (t.type === 'softbreak') put(' ');
        else if (t.type === 'hardbreak') put(el('br'));
        else if (t.type === 'code_inline') put(el('code', {text: t.content}));
        else if (t.type === 'image') put(el('span', {class: 'mdimage', text: t.content || 'an image'}));
        else if (t.nesting === 1) stack.push({t, kids: []});
        else if (t.nesting === -1 && stack.length > 1) {
          const {t: opened, kids} = stack.pop();
          if (opened.type === 'link_open') {
            const to = target(opened.attrGet('href') || '', here);
            put(to.url ? el('a', {href: to.url, target: '_blank', rel: 'noopener noreferrer', title: to.url}, ...kids)
              : to.note ? noteLink(find(to.note), kids) : el('span', to.off ? {class: 'mdoff', title: OFF} : {}, ...kids));
          } else put(el(BLOCKS[opened.type.replace(/_open$/, '')] || 'span', {}, ...kids));
        } else put(t.content || '');
      }
      return stack.flatMap(level => level.kids);
    };
    const box = el('div', {class: 'prose md'}), stack = [box];
    const put = (...nodes) => stack[stack.length - 1].append(...nodes);
    for (const t of parser.parse(text, {})) {
      if (t.hidden) continue;  // a tight list's paragraphs
      if (t.type === 'inline') {
        const kids = inline(t.children || []), first = kids[0];
        if (typeof first === 'string' && /^\[[ xX]\] /.test(first) && stack[stack.length - 1].tagName === 'LI') {
          kids[0] = first.slice(4);
          put(el('span', {class: 'mdtask', 'aria-hidden': 'true', text: first[1] === ' ' ? '☐ ' : '☑ '}));
        }
        put(...kids);
      } else if (t.type === 'fence' || t.type === 'code_block') put(el('pre', {}, el('code', {text: t.content})));
      else if (t.type === 'hr') put(el('hr'));
      else if (t.nesting === 1) {
        const tag = t.type === 'heading_open' ? 'h' + Math.min(6, Number(t.tag.slice(1)) + 2) : BLOCKS[t.type.replace(/_open$/, '')] || 'div';
        const node = el(tag, {});
        const align = (t.attrGet('style') || '').match(/text-align:(left|right|center)/);
        if (align) node.setAttribute('class', 'al-' + align[1]);
        if (t.type === 'ordered_list_open' && Number(t.attrGet('start')) > 1) node.setAttribute('start', String(Number(t.attrGet('start'))));
        put(node);
        stack.push(node);
      } else if (t.nesting === -1 && stack.length > 1) stack.pop();
    }
    return box;
  }

  window.noteText = noteText;
})();
