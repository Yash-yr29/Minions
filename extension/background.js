const YOUTUBE_ORIGIN = 'https://www.youtube.com';
const API_BASE = 'http://127.0.0.1:8000';

chrome.action.onClicked.addListener(async (tab) => {
  if (!tab || typeof tab.id !== 'number') return;

  const url = tab.url || '';
  if (!url.startsWith(YOUTUBE_ORIGIN)) {
    chrome.action.setTitle({
      tabId: tab.id,
      title: 'Minions works on YouTube pages (youtube.com)'
    });
    return;
  }

  try {
    await chrome.tabs.sendMessage(tab.id, { type: 'TOGGLE_PANEL' });
    chrome.action.setBadgeText({ tabId: tab.id, text: '' });
    chrome.action.setTitle({
      tabId: tab.id,
      title: 'Toggle Minions Assistant'
    });
  } catch (err) {
    console.warn('[Minions] Content script unavailable. Please refresh the YouTube tab.', err);
    chrome.action.setBadgeText({ tabId: tab.id, text: '!' });
    chrome.action.setBadgeBackgroundColor({ tabId: tab.id, color: '#7b5cf0' });
    chrome.action.setTitle({
      tabId: tab.id,
      title: 'Minions: Please refresh this YouTube tab to activate'
    });
  }
});

async function callBackend(path, body, requestId, method = 'POST') {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 300000);
  console.log(`[Minions][${requestId}] background -> ${method} ${API_BASE}${path}`);

  try {
    const options = {
      method,
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal
    };
    if (method !== 'GET' && body !== null && body !== undefined) {
      options.body = JSON.stringify(body);
    }

    const res = await fetch(`${API_BASE}${path}`, options);
    console.log(`[Minions][${requestId}] background <- HTTP ${res.status} ${path}`);

    let data = null;
    try {
      data = await res.json();
    } catch (_) {
      data = null;
    }

    if (!res.ok) {
      const detail = (data && data.detail) || `Backend error (${res.status})`;
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }

    return data;
  } catch (err) {
    if (err.name === 'AbortError') {
      throw new Error('Request timed out after 300s (5 min) waiting for backend.');
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }
}

async function streamChatBackend(body, requestId, onToken) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 300000);
  console.log(`[Minions][${requestId}] background -> POST ${API_BASE}/api/v1/chat/stream`);

  try {
    const res = await fetch(`${API_BASE}/api/v1/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: controller.signal
    });

    if (!res.ok) {
      let data = null;
      try {
        data = await res.json();
      } catch (_) {}
      const detail = (data && data.detail) || `Backend error (${res.status})`;
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let finalData = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const parts = buffer.split('\n\n');
      buffer = parts.pop() || '';
      for (const part of parts) {
        const line = part
          .split('\n')
          .find((l) => l.startsWith('data: '));
        if (!line) continue;
        const evt = JSON.parse(line.slice(6));
        if (evt.type === 'token' && evt.text) {
          onToken(evt.text);
        } else if (evt.type === 'done') {
          finalData = evt;
        } else if (evt.type === 'error') {
          const err = new Error(evt.detail || 'Stream error');
          err.status = evt.status || 500;
          throw err;
        }
      }
    }

    if (!finalData) {
      throw new Error('Stream ended without final response.');
    }
    return finalData;
  } catch (err) {
    if (err.name === 'AbortError') {
      throw new Error('Request timed out after 300s (5 min) waiting for backend.');
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }
}

async function handleApiMessage(message, onToken) {
  const { type, payload } = message;
  if (!payload || typeof payload !== 'object') {
    throw new Error('Invalid request payload.');
  }

  const requestId = (payload && payload.requestId) || 'no-id';
  if (type === 'INGEST_VIDEO') {
    if (typeof payload.videoUrl !== 'string' || !payload.videoUrl.trim()) {
      throw new Error('videoUrl is required.');
    }
    return callBackend('/api/v1/videos/ingest', { video_url: payload.videoUrl.trim() }, requestId);
  }

  if (type === 'ASK_AI') {
    if (typeof payload.videoId !== 'string' || !payload.videoId.trim()) {
      throw new Error('No active YouTube video detected.');
    }
    if (typeof payload.question !== 'string' || !payload.question.trim()) {
      throw new Error('Question cannot be empty.');
    }
    const chatBody = {
      video_id: payload.videoId.trim(),
      question: payload.question.trim(),
      top_k: 4
    };
    if (typeof payload.sessionId === 'string' && payload.sessionId.trim()) {
      chatBody.session_id = payload.sessionId.trim();
    }
    try {
      return await streamChatBackend(chatBody, requestId, onToken || (() => {}));
    } catch (err) {
      if (err.status === 404 && typeof payload.videoUrl === 'string' && payload.videoUrl.trim()) {
        await callBackend('/api/v1/videos/ingest', { video_url: payload.videoUrl.trim() }, requestId);
        return streamChatBackend(chatBody, requestId, onToken || (() => {}));
      }
      throw err;
    }
  }

  if (type === 'SUMMARY') {
    if (typeof payload.videoId !== 'string' || !payload.videoId.trim()) {
      throw new Error('No active YouTube video detected.');
    }
    try {
      return await callBackend('/api/v1/summary', { video_id: payload.videoId.trim() }, requestId);
    } catch (err) {
      if (err.status === 404 && typeof payload.videoUrl === 'string' && payload.videoUrl.trim()) {
        await callBackend('/api/v1/videos/ingest', { video_url: payload.videoUrl.trim() }, requestId);
        return callBackend('/api/v1/summary', { video_id: payload.videoId.trim() }, requestId);
      }
      throw err;
    }
  }

  if (type === 'LOAD_HISTORY') {
    if (typeof payload.sessionId !== 'string' || !payload.sessionId.trim()) {
      throw new Error('sessionId is required.');
    }
    if (typeof payload.videoId !== 'string' || !payload.videoId.trim()) {
      throw new Error('videoId is required.');
    }
    const sid = encodeURIComponent(payload.sessionId.trim());
    const vid = encodeURIComponent(payload.videoId.trim());
    return callBackend(`/api/v1/conversations/${sid}?video_id=${vid}`, null, requestId, 'GET');
  }

  throw new Error(`Unsupported operation: ${type}`);
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== 'minions-api') return;

  port.onMessage.addListener((message) => {
    if (!message || typeof message.type !== 'string') return;
    if (!['INGEST_VIDEO', 'ASK_AI', 'SUMMARY', 'LOAD_HISTORY'].includes(message.type)) return;

    const requestId = (message.payload && message.payload.requestId) || 'no-id';
    let disconnected = false;
    const onDisconnect = () => {
      disconnected = true;
      clearInterval(keepAlive);
    };
    port.onDisconnect.addListener(onDisconnect);

    // Keep MV3 service worker & port alive during long RAG/LLM calls
    const keepAlive = setInterval(() => {
      if (disconnected) return;
      try {
        port.postMessage({ type: 'PING', requestId });
      } catch (_) {
        clearInterval(keepAlive);
      }
    }, 15000);

    handleApiMessage(message, (tokenText) => {
      if (disconnected) return;
      try {
        port.postMessage({ type: 'STREAM_CHUNK', requestId, text: tokenText });
      } catch (_) {}
    })
      .then((data) => {
        clearInterval(keepAlive);
        if (disconnected) return;
        try {
          port.postMessage({ type: 'RESULT', requestId, ok: true, data });
        } catch (err) {
          console.warn(`[Minions][${requestId}] port postMessage failed:`, err);
        }
      })
      .catch((err) => {
        clearInterval(keepAlive);
        if (disconnected) return;
        const msg =
          err instanceof TypeError
            ? 'Cannot reach local backend at http://127.0.0.1:8000. Is Uvicorn running?'
            : err.message || 'Request failed.';
        try {
          port.postMessage({
            type: 'RESULT',
            requestId,
            ok: false,
            error: msg,
            status: err.status || 500
          });
        } catch (postErr) {
          console.warn(`[Minions][${requestId}] port error postMessage failed:`, postErr);
        }
      });
  });
});
