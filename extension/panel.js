const YOUTUBE_ORIGIN = 'https://www.youtube.com';
const $ = (id) => document.getElementById(id);
const fmt = (s) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const ts = (s) => `<button class="ts" data-s="${s}">${fmt(s)}</button>`;

let now = 135;
let tt;
let marks = [
  { s: 252, d: 'Loss explained with the hill analogy' },
  { s: 671, d: 'Backpropagation, step by step' }
];

function postToParent(type, payload) {
  if (window.parent && window.parent !== window) {
    window.parent.postMessage({ type, payload }, YOUTUBE_ORIGIN);
  }
}

function toast(text, undo) {
  const t = $('toast');
  t.textContent = text;
  if (undo) {
    const b = document.createElement('button');
    b.textContent = 'Undo';
    b.onclick = () => {
      undo();
      t.className = '';
    };
    t.append(b);
  }
  t.className = 'show';
  clearTimeout(tt);
  tt = setTimeout(() => {
    t.className = '';
    t.textContent = '';
  }, undo ? 4000 : 1800);
}

function seek(s) {
  if (typeof s !== 'number' || !Number.isFinite(s) || s < 0) return;
  now = s;
  postToParent('SEEK', { seconds: s });
}

function add(s, d) {
  if (marks.some((m) => m.s === s)) return toast('Already bookmarked');
  marks.push({ s, d });
  marks.sort((a, b) => a.s - b.s);
  draw();
  toast('Saved ' + fmt(s));
}

function draw() {
  $('marks').innerHTML =
    '<h2>Your saved moments</h2>' +
    (marks.length
      ? marks
          .map(
            (m, i) =>
              `<div class="row g">${ts(m.s)}<span>${m.d}</span><button class="ic" data-del="${i}" aria-label="Remove bookmark">×</button></div>`
          )
          .join('')
      : '<p class="mu">No moments yet. Use “Save this moment” while you watch.</p>');
}

const points = [
  [0, 'What “learning” means'],
  [252, 'Measuring mistakes with a loss'],
  [488, 'Gradient descent'],
  [671, 'Backpropagation'],
  [945, 'Why learning rate matters']
];

$('sum').innerHTML =
  '<h2>Learning is repeated, small corrections</h2><p>The video shows how a network guesses, measures how wrong it was, and nudges its weights to do better.</p><h3>Key takeaways</h3><ul><li>The loss turns “wrong” into a number.</li><li>The gradient points towards the steepest increase, so we step the other way.</li><li>Backpropagation shares the blame across weights.</li></ul><h3>Important moments</h3>' +
  points.map(([s, d]) => `<div class="row g">${ts(s)}<span>${d}</span></div>`).join('');

const answers = {
  'Explain it simply': `<h3>Think of walking downhill in fog</h3><p>The network can’t see the best answer, only the slope under its feet.</p><ul><li>Height is how wrong it is ${ts(252)}</li><li>Each step lowers that a little ${ts(488)}</li></ul>`,
  'What is backpropagation?': `<h3>Tracing the blame backwards</h3><p>It works out how much each weight contributed to the error.</p><ul><li>Starts at the output ${ts(671)}</li><li>Applies the chain rule layer by layer ${ts(760)}</li></ul>`,
  'Why does learning rate matter?': `<h3>It sets the step size</h3><ul><li>Too large and you overshoot the valley.</li><li>Too small and training crawls.</li></ul><p>The comparison starts at ${ts(945)}.</p>`
};

let busy = false;
function bubble(cls) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  $('chat').append(d);
  return d;
}

function ask(q) {
  if (busy || !q.trim()) return;
  busy = true;
  const hero = document.querySelector('.hero');
  if (hero) hero.hidden = true;
  bubble('u').textContent = q;
  const a = bubble('g');
  a.innerHTML = '<span class="dots" aria-label="Thinking"><i></i><i></i><i></i></span>';
  $('main').scrollTop = 1e6;
  setTimeout(() => {
    a.innerHTML = /summar/i.test(q)
      ? $('sum').innerHTML
      : answers[q] ||
        `<h3>A sample answer</h3><p>This prototype isn’t connected to AI yet. A real reply would cite moments like ${ts(488)}.</p>`;
    busy = false;
    $('main').scrollTop = a.offsetTop - $('main').offsetTop - 50;
  }, 1300);
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.s) {
    seek(+d.s);
    toast('Jumped to ' + fmt(+d.s));
  }
  if (d.add) add(+d.add, points.find((p) => p[0] === +d.add)[1]);
  if (d.del) {
    const [m] = marks.splice(+d.del, 1);
    draw();
    toast('Bookmark removed', () => add(m.s, m.d));
  }
});

$('form').onsubmit = (e) => {
  e.preventDefault();
  ask($('q').value);
  if (busy) $('q').value = '';
};

const p = $('panel');

function updateVideoInfo(info) {
  if (!info || typeof info !== 'object') return;
  $('video-title').textContent = info.title || 'YouTube Video';
  $('video-channel').textContent = info.channel || 'YouTube';
  const thumb = $('video-thumb');
  if (info.thumbnail) {
    thumb.style.backgroundImage = `url("${info.thumbnail}")`;
    thumb.textContent = info.duration ? fmt(info.duration) : '';
  } else {
    thumb.style.backgroundImage = '';
    thumb.textContent = '';
  }
  $('status').textContent = info.videoId ? 'Video detected' : 'Looking for a video…';
  if (typeof info.currentTime === 'number' && Number.isFinite(info.currentTime)) {
    now = info.currentTime;
  }
}

window.addEventListener('message', (event) => {
  if (event.source !== window.parent) return;
  if (event.origin !== YOUTUBE_ORIGIN) return;

  const data = event.data;
  if (!data || typeof data !== 'object' || typeof data.type !== 'string') return;

  switch (data.type) {
    case 'VIDEO_INFO':
      updateVideoInfo(data.payload);
      break;
    case 'PANEL_STATE':
      if (data.payload && data.payload.open) {
        p.classList.remove('off', 'min');
        $('min').textContent = '−';
      }
      break;
    default:
      break;
  }
});

$('close').onclick = () => {
  p.classList.add('off');
  postToParent('CLOSE_PANEL', {});
};

$('min').onclick = () => {
  const m = p.classList.toggle('min');
  $('min').textContent = m ? '＋' : '−';
  $('min').ariaLabel = m ? 'Restore' : 'Minimize';
  postToParent('PANEL_RESIZE', { minimized: m, big: p.classList.contains('big') });
};

$('size').onclick = () => {
  p.classList.remove('min');
  $('min').textContent = '−';
  const big = p.classList.toggle('big');
  $('size').ariaLabel = big ? 'Shrink panel' : 'Expand panel';
  postToParent('PANEL_RESIZE', { minimized: false, big });
};

draw();
postToParent('REQUEST_VIDEO_INFO', {});
