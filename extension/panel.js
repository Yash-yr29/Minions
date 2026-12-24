const YOUTUBE_ORIGIN = 'https://www.youtube.com';
const $ = (id) => document.getElementById(id);
const fmt = (s) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');

let now = 0;
let tt;
let currentVideoId = null;
let currentVideoUrl = null;
let currentVideoTitle = null;
let currentSessionId = null;
let loadedHistoryKey = null;
let preIngestedVideoId = null;
let reqSeq = 0;
const pendingRequests = new Map();

function getOrCreateSessionId(videoId) {
  if (!videoId) return null;
  const key = `minions_session_${videoId}`;
  try {
    let sid = localStorage.getItem(key);
    if (!sid) {
      sid =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `sess_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
      localStorage.setItem(key, sid);
    }
    return sid;
  } catch (_) {
    return `sess_${videoId}`;
  }
}

function saveSessionId(videoId, sessionId) {
  if (!videoId || !sessionId) return;
  try {
    localStorage.setItem(`minions_session_${videoId}`, sessionId);
  } catch (_) {}
}

function postToParent(type, payload) {
  if (window.parent && window.parent !== window) {
    window.parent.postMessage({ type, payload }, YOUTUBE_ORIGIN);
  }
}

function clearPendingRequests() {
  for (const [, pending] of pendingRequests) {
    if (pending.timeoutId) clearTimeout(pending.timeoutId);
  }
  pendingRequests.clear();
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

let busy = false;
function bubble(cls) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  $('chat').append(d);
  return d;
}

function appendInlineFormatted(parent, text) {
  // Safely parse **bold** and `inline code` without innerHTML
  const tokenRe = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let lastIndex = 0;
  let match;

  while ((match = tokenRe.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parent.append(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    const token = match[0];
    if (token.startsWith('**') && token.endsWith('**')) {
      const strong = document.createElement('strong');
      strong.textContent = token.slice(2, -2);
      parent.append(strong);
    } else if (token.startsWith('`') && token.endsWith('`')) {
      const code = document.createElement('code');
      code.textContent = token.slice(1, -1);
      code.style.padding = '1px 5px';
      code.style.borderRadius = '5px';
      code.style.background = 'rgba(123,92,240,.12)';
      code.style.fontFamily = 'ui-monospace, SFMono-Regular, Menlo, monospace';
      code.style.fontSize = '12px';
      parent.append(code);
    }
    lastIndex = tokenRe.lastIndex;
  }

  if (lastIndex < text.length) {
    parent.append(document.createTextNode(text.slice(lastIndex)));
  }
}

function renderFormattedText(targetEl, text) {
  const lines = String(text || '').split(/\r?\n/);
  let currentList = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      currentList = null;
      continue;
    }

    const bulletMatch = line.match(/^[-*•]\s+(.*)$/);
    if (bulletMatch) {
      if (!currentList) {
        currentList = document.createElement('ul');
        targetEl.append(currentList);
      }
      const li = document.createElement('li');
      appendInlineFormatted(li, bulletMatch[1]);
      currentList.append(li);
    } else {
      currentList = null;
      const p = document.createElement('p');
      appendInlineFormatted(p, line);
      targetEl.append(p);
    }
  }
}

function renderChatAnswer(targetEl, data) {
  targetEl.textContent = '';
  renderFormattedText(targetEl, (data && data.answer) || 'No answer returned.');
}

function renderSummary(targetEl, data) {
  targetEl.textContent = '';

  const heading = document.createElement('h2');
  heading.textContent = 'Video Summary';
  targetEl.append(heading);

  renderFormattedText(targetEl, (data && data.summary) || 'No summary returned.');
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
  if (!currentSessionId) {
    currentSessionId = getOrCreateSessionId(currentVideoId);
  }

  const timeoutId = setTimeout(() => {
    const pending = pendingRequests.get(requestId);
    if (!pending) return;
    pendingRequests.delete(requestId);
    console.warn(`[Minions][${requestId}] panel.js timeout waiting for ${op}`);
    renderError(pending.el, 'Request timed out. Check that the backend is running and reload the extension.');
    busy = false;
  }, 310000);

  pendingRequests.set(requestId, { el: a, op, timeoutId, streamText: '' });
  console.log(`[Minions][${requestId}] panel.js -> ${op}`, {
    videoId: currentVideoId,
    sessionId: currentSessionId
  });
  postToParent(op, {
    requestId,
    sessionId: currentSessionId,
    videoId: currentVideoId,
    videoUrl: currentVideoUrl,
    videoTitle: currentVideoTitle,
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
});

$('form').onsubmit = (e) => {
  e.preventDefault();
  ask($('q').value);
  if (busy) $('q').value = '';
};

const p = $('panel');

function clearChatMessages() {
  const chat = $('chat');
  const hero = chat.querySelector('.hero');
  chat.textContent = '';
  if (hero) {
    hero.hidden = false;
    chat.append(hero);
  }
}

function restoreConversationMessages(messages) {
  if (!Array.isArray(messages) || !messages.length) return;
  clearChatMessages();
  const hero = document.querySelector('.hero');
  if (hero) hero.hidden = true;

  for (const m of messages) {
    if (!m || typeof m.content !== 'string') continue;
    if (m.role === 'user') {
      bubble('u').textContent = m.content;
    } else if (m.role === 'assistant') {
      const a = bubble('g');
      renderChatAnswer(a, { answer: m.content });
    }
  }
  $('main').scrollTop = 1e6;
}

function requestHistoryForVideo(videoId, sessionId) {
  if (!videoId || !sessionId) return;
  const key = `${videoId}:${sessionId}`;
  if (loadedHistoryKey === key) return;
  loadedHistoryKey = key;

  const requestId = `req_${Date.now()}_${++reqSeq}`;
  pendingRequests.set(requestId, { op: 'LOAD_HISTORY', videoId, sessionId });
  postToParent('LOAD_HISTORY', { requestId, videoId, sessionId });
}

function preIngestVideo(videoId, videoUrl) {
  if (!videoId || !videoUrl || preIngestedVideoId === videoId) return;
  preIngestedVideoId = videoId;
  $('status').textContent = 'Indexing video…';

  const requestId = `req_${Date.now()}_${++reqSeq}`;
  pendingRequests.set(requestId, { op: 'INGEST_VIDEO', videoId });
  console.log(`[Minions][${requestId}] panel.js -> INGEST_VIDEO`, { videoId });
  postToParent('INGEST_VIDEO', { requestId, videoId, videoUrl });
}

function updateVideoInfo(info) {
  if (!info || typeof info !== 'object') return;
  const nextVideoId = info.videoId || null;
  const videoChanged = nextVideoId !== currentVideoId;

  currentVideoId = nextVideoId;
  currentVideoUrl = info.url || null;
  currentVideoTitle = typeof info.title === 'string' && info.title.trim() ? info.title.trim() : null;

  if (videoChanged) {
    busy = false;
    clearPendingRequests();
    clearChatMessages();
    currentSessionId = currentVideoId ? getOrCreateSessionId(currentVideoId) : null;
    if (currentVideoId && currentSessionId) {
      requestHistoryForVideo(currentVideoId, currentSessionId);
    }
  }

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
  if (currentVideoId && currentVideoUrl && !p.classList.contains('off')) {
    preIngestVideo(currentVideoId, currentVideoUrl);
  }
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
        if (currentVideoId && currentVideoUrl) {
          preIngestVideo(currentVideoId, currentVideoUrl);
        }
      }
      break;
    case 'API_STREAM': {
      const payload = data.payload;
      if (!payload || typeof payload.requestId !== 'string') return;
      const pending = pendingRequests.get(payload.requestId);
      if (!pending) return;
      pending.streamText = (pending.streamText || '') + (payload.text || '');
      pending.el.textContent = '';
      renderFormattedText(pending.el, pending.streamText);
      $('main').scrollTop = 1e6;
      break;
    }
    case 'API_RESPONSE': {
      const payload = data.payload;
      if (!payload || typeof payload.requestId !== 'string') return;
      const pending = pendingRequests.get(payload.requestId);
      if (!pending) return;
      if (pending.timeoutId) clearTimeout(pending.timeoutId);
      pendingRequests.delete(payload.requestId);
      console.log(`[Minions][${payload.requestId}] panel.js <- API_RESPONSE (${pending.op})`);

      if (pending.op === 'LOAD_HISTORY') {
        if (payload.data && payload.data.video_id === currentVideoId) {
          restoreConversationMessages(payload.data.messages);
        }
        break;
      }

      if (pending.op === 'INGEST_VIDEO') {
        if (pending.videoId === currentVideoId) {
          $('status').textContent = 'Video ready';
        }
        break;
      }

      if (payload.data && payload.data.session_id && currentVideoId) {
        currentSessionId = payload.data.session_id;
        saveSessionId(currentVideoId, currentSessionId);
      }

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
      if (pending.timeoutId) clearTimeout(pending.timeoutId);
      pendingRequests.delete(payload.requestId);
      console.warn(`[Minions][${payload.requestId}] panel.js <- API_ERROR:`, payload.error);
      if (pending.op === 'LOAD_HISTORY' || pending.op === 'INGEST_VIDEO') {
        if (pending.op === 'INGEST_VIDEO' && pending.videoId === currentVideoId) {
          preIngestedVideoId = null;
          $('status').textContent = 'Video detected';
        }
        // Gracefully ignore background pre-ingest/history errors so user can still chat
        break;
      }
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

postToParent('REQUEST_VIDEO_INFO', {});
