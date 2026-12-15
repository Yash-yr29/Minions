const YOUTUBE_ORIGIN = 'https://www.youtube.com';
const $ = (id) => document.getElementById(id);
const fmt = (s) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const ts = (s) => `<button class="ts" data-s="${s}">${fmt(s)}</button>`;

let now = 135;
let tt;
let currentVideoId = null;
let currentVideoUrl = null;
let reqSeq = 0;
const pendingRequests = new Map();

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

let busy = false;
function bubble(cls) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  $('chat').append(d);
  return d;
}

function createTimestampButton(seconds) {
  const btn = document.createElement('button');
  btn.className = 'ts';
  btn.dataset.s = String(Math.floor(seconds));
  btn.textContent = fmt(seconds);
  return btn;
}

function renderChatAnswer(targetEl, data) {
  targetEl.textContent = '';

  const pText = document.createElement('p');
  pText.textContent = (data && data.answer) || 'No answer returned.';
  targetEl.append(pText);
}

function renderSummary(targetEl, data) {
  targetEl.textContent = '';

  const heading = document.createElement('h2');
  heading.textContent = 'Video Summary';
  targetEl.append(heading);

  const pText = document.createElement('p');
  pText.textContent = (data && data.summary) || 'No summary returned.';
  targetEl.append(pText);
}

function renderError(targetEl, message) {
  targetEl.textContent = '';
  const h = document.createElement('h3');
  h.textContent = 'Could not complete request';
  const pErr = document.createElement('p');
  pErr.className = 'mu';
  pErr.textContent = message || 'Unexpected error.';
  targetEl.append(h, pErr);
}

function ask(q) {
  if (busy || !q.trim()) return;
  if (!currentVideoId) {
    toast('Open a YouTube video first');
    return;
  }

  busy = true;
  const hero = document.querySelector('.hero');
  if (hero) hero.hidden = true;

  bubble('u').textContent = q;
  const a = bubble('g');
  a.innerHTML = '<span class="dots" aria-label="Thinking"><i></i><i></i><i></i></span>';
  $('main').scrollTop = 1e6;

  const requestId = `req_${Date.now()}_${++reqSeq}`;
  const isSummary = /summar/i.test(q);
  const op = isSummary ? 'SUMMARY' : 'ASK_AI';

  const timeoutId = setTimeout(() => {
    const pending = pendingRequests.get(requestId);
    if (!pending) return;
    pendingRequests.delete(requestId);
    console.warn(`[Minions][${requestId}] panel.js timeout waiting for ${op}`);
    renderError(pending.el, 'Request timed out. Check that the backend is running and reload the extension.');
    busy = false;
  }, 95000);

  pendingRequests.set(requestId, { el: a, op, timeoutId });
  console.log(`[Minions][${requestId}] panel.js -> ${op}`, { videoId: currentVideoId });
  postToParent(op, {
    requestId,
    videoId: currentVideoId,
    videoUrl: currentVideoUrl,
    question: q.trim()
  });
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.s) {
    seek(+d.s);
    toast('Jumped to ' + fmt(+d.s));
  }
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
  currentVideoId = info.videoId || null;
  currentVideoUrl = info.url || null;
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
    case 'API_RESPONSE': {
      const payload = data.payload;
      if (!payload || typeof payload.requestId !== 'string') return;
      const pending = pendingRequests.get(payload.requestId);
      if (!pending) return;
      clearTimeout(pending.timeoutId);
      pendingRequests.delete(payload.requestId);
      console.log(`[Minions][${payload.requestId}] panel.js <- API_RESPONSE (${pending.op})`);
      if (pending.op === 'SUMMARY') {
        renderSummary(pending.el, payload.data);
      } else {
        renderChatAnswer(pending.el, payload.data);
      }
      busy = false;
      $('main').scrollTop = pending.el.offsetTop - $('main').offsetTop - 50;
      break;
    }
    case 'API_ERROR': {
      const payload = data.payload;
      if (!payload || typeof payload.requestId !== 'string') return;
      const pending = pendingRequests.get(payload.requestId);
      if (!pending) return;
      clearTimeout(pending.timeoutId);
      pendingRequests.delete(payload.requestId);
      console.warn(`[Minions][${payload.requestId}] panel.js <- API_ERROR:`, payload.error);
      renderError(pending.el, payload.error);
      busy = false;
      $('main').scrollTop = pending.el.offsetTop - $('main').offsetTop - 50;
      break;
    }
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
