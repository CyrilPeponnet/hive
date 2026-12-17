// The guides: copy a command, open a picture large, follow where you are on the page, play the tour.
{
const all = (q, from = document) => [...from.querySelectorAll(q)];
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
document.documentElement.classList.add('js');

for (const button of all('.copy')) button.onclick = async () => {
  const code = button.parentElement.querySelector('code');
  try { await navigator.clipboard.writeText(code.textContent); button.textContent = 'Copied'; }
  catch { getSelection().selectAllChildren(code); button.textContent = 'Selected'; }
  setTimeout(() => { button.textContent = 'Copy'; }, 1800);
};

// a link on each heading, to send someone to that place
for (const head of all('.guide h2[id], .guide h3[id]')) {
  const pin = document.createElement('a');
  pin.className = 'pin'; pin.href = '#' + head.id; pin.textContent = '#'; pin.setAttribute('aria-label', 'Link to this section');
  head.append(pin);
}

// pictures open large
const zoom = document.querySelector('.zoom');
const close = () => { zoom.hidden = true; };
for (const img of all('.shot img, .frames img')) img.onclick = () => { zoom.firstElementChild.src = img.currentSrc || img.src; zoom.firstElementChild.alt = img.alt; zoom.hidden = false; };
zoom.onclick = close;
addEventListener('keydown', e => { if (e.key === 'Escape') close(); });

// pictures and groups arrive as they come into view
const arrive = new IntersectionObserver(seen => { for (const one of seen) if (one.isIntersecting) { one.target.classList.add('seen'); arrive.unobserve(one.target); } }, {rootMargin: '0px 0px -8% 0px'});
for (const el of all('.shot, .tour, .group')) arrive.observe(el);

// how far down the page, and which section
const bar = document.querySelector('.progress'), links = all('aside a');
const heads = links.map(a => document.getElementById(decodeURIComponent(a.hash.slice(1))));
const follow = () => {
  const room = document.documentElement.scrollHeight - innerHeight;
  bar.style.transform = `scaleX(${room > 0 ? Math.min(1, scrollY / room) : 0})`;
  let here = 0;
  heads.forEach((head, i) => { if (head && head.getBoundingClientRect().top < 140) here = i; });
  links.forEach((a, i) => a.classList.toggle('here', i === here));
};
addEventListener('scroll', follow, {passive: true});
follow();

// the menu, on a phone
const menu = document.querySelector('.menu'), nav = document.getElementById('menu');
menu.onclick = () => { menu.setAttribute('aria-expanded', nav.classList.toggle('open')); };

// the tour: six pictures, one after the other, until someone picks one
const tour = document.querySelector('.tour');
if (tour) {
  const frames = all('figure', tour), steps = all('.steps button', tour);
  let at = 0, timer;
  const show = i => {
    at = (i + frames.length) % frames.length;
    frames.forEach((f, n) => f.classList.toggle('on', n === at));
    steps.forEach((s, n) => s.setAttribute('aria-pressed', n === at));
  };
  const play = () => { clearInterval(timer); if (calm) return; tour.classList.add('playing'); timer = setInterval(() => show(at + 1), 5000); };
  const stop = () => { clearInterval(timer); tour.classList.remove('playing'); };
  steps.forEach((s, n) => { s.onclick = () => { stop(); show(n); }; });
  tour.onmouseenter = stop; tour.onmouseleave = play;
  play();
}
}
