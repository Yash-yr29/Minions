// Runs on YouTube, detects video details, injects the panel, handles timestamps, and communicates with the UI.
(() => {
  const FRAME_ID = 'minions-extension-frame';
  const EXTENSION_ORIGIN = new URL(chrome.runtime.getURL('')).origin;
  const PANEL_URL = chrome.runtime.getURL('panel.html');

  let iframe = null;
  let iframeLoaded = false;
  let isOpen = false;
  let lastVideoId = null;
  const pendingPanelMessages = [];
  const activePorts = new Set();

  function abortActiveRequests() {
    for (const entry of activePorts) {
      entry.canceled = true;
      try {
        entry.port.disconnect();
      } catch (_) {}
    }
    activePorts.clear();
  }

  function getVideoId(urlStr) {
    try {
      const url = new URL(urlStr || window.location.href);
      if (url.pathname === '/watch') {
        return url.searchParams.get('v');
      }
      const shortsMatch = url.pathname.match(/^\/shorts\/([a-zA-Z0-9_-]{11})/);
      if (shortsMatch) return shortsMatch[1];
    } catch (_) {
      return null;
    }
    return null;
  }

  function getVideoElement() {
    return document.querySelector('video.html5-main-video') || document.querySelector('video');
  }

  function getVideoTitle() {
    const selectors = [
      'h1.ytd-watch-metadata yt-formatted-string',
      'h1.ytd-video-primary-info-renderer yt-formatted-string',
      '#title h1 yt-formatted-string'
    ];
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.textContent && el.textContent.trim()) {
        return el.textContent.trim();
      }
    }
    return document.title.replace(/\s*-\s*YouTube\s*$/, '').trim() || 'YouTube Video';
  }

  function getChannelName() {
    const el =
      document.querySelector('#owner #channel-name a') ||
      document.querySelector('ytd-channel-name a');
    return el && el.textContent ? el.textContent.trim() : 'YouTube';
  }

  function collectVideoInfo() {
    const videoId = getVideoId(window.location.href);
    const video = getVideoElement();
    const currentTime = video && Number.isFinite(video.currentTime) ? video.currentTime : 0;
    const duration = video && Number.isFinite(video.duration) ? video.duration : null;

    return {
      videoId: videoId || null,
      url: window.location.href,
      title: videoId ? getVideoTitle() : 'No active video',
      channel: videoId ? getChannelName() : 'Browse to a YouTube video',
      thumbnail: videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : null,
      currentTime,
      duration
    };
  }

  function postToPanel(message) {
    if (!iframe || !iframe.contentWindow) return;
    if (!iframeLoaded) {
      pendingPanelMessages.push(message);
      return;
    }
    try {
      iframe.contentWindow.postMessage(message, EXTENSION_ORIGIN);
    } catch (err) {
      console.warn('[Minions] postToPanel failed:', err);
    }
  }

  function flushPendingPanelMessages() {
    while (pendingPanelMessages.length && iframe && iframe.contentWindow && iframeLoaded) {
      const msg = pendingPanelMessages.shift();
      try {
        iframe.contentWindow.postMessage(msg, EXTENSION_ORIGIN);
      } catch (err) {
        console.warn('[Minions] flush postToPanel failed:', err);
      }
    }
  }

  function ensureIframe() {
    const existing = document.getElementById(FRAME_ID);
    if (existing) {
      iframe = existing;
      return existing;
    }

    const frame = document.createElement('iframe');
    frame.id = FRAME_ID;
    frame.src = PANEL_URL;
    frame.title = 'Minions Assistant';
    frame.setAttribute('allow', 'clipboard-write');
    Object.assign(frame.style, {
      position: 'fixed',
      right: '16px',
      top: '72px',
      width: '420px',
      height: 'calc(100vh - 88px)',
      maxHeight: '760px',
      border: 'none',
      borderRadius: '26px',
      background: 'transparent',
      zIndex: '2147483647',
      boxShadow: 'none',
      display: 'none',
      colorScheme: 'light'
    });

    frame.addEventListener('load', () => {
      iframeLoaded = true;
      flushPendingPanelMessages();
      postToPanel({ type: 'VIDEO_INFO', payload: collectVideoInfo() });
      postToPanel({ type: 'PANEL_STATE', payload: { open: isOpen } });
    });

    document.documentElement.appendChild(frame);
    iframe = frame;
    return frame;
  }

  function openPanel() {
    const frame = ensureIframe();
    isOpen = true;
    frame.style.display = 'block';
    postToPanel({ type: 'PANEL_STATE', payload: { open: true } });
    postToPanel({ type: 'VIDEO_INFO', payload: collectVideoInfo() });
  }

  function closePanel() {
    isOpen = false;
    if (iframe) {
      iframe.style.display = 'none';
      postToPanel({ type: 'PANEL_STATE', payload: { open: false } });
    }
  }

  function togglePanel() {
    if (isOpen) {
      closePanel();
    } else {
      openPanel();
    }
  }

  function handleSeek(seconds) {
    const video = getVideoElement();
    if (!video) return;
    if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return;
    if (Number.isFinite(video.duration) && seconds > video.duration) return;
    video.currentTime = seconds;
  }

  function handlePanelResize(payload) {
    if (!iframe || !payload || typeof payload !== 'object') return;
    if (payload.minimized) {
      iframe.style.height = '64px';
    } else {
      iframe.style.height = 'calc(100vh - 88px)';
    }
    iframe.style.width = payload.big ? 'min(700px, calc(100vw - 32px))' : 'min(420px, calc(100vw - 32px))';
  }

  window.addEventListener('message', (event) => {
    if (!iframe || event.source !== iframe.contentWindow) return;
    if (event.origin !== EXTENSION_ORIGIN) return;
    if (!iframeLoaded) {
      iframeLoaded = true;
      flushPendingPanelMessages();
    }

    const data = event.data;
    if (!data || typeof data !== 'object' || typeof data.type !== 'string') return;

    switch (data.type) {
      case 'SEEK':
        if (data.payload && typeof data.payload.seconds === 'number') {
          handleSeek(data.payload.seconds);
        }
        break;
      case 'CLOSE_PANEL':
        closePanel();
        break;
      case 'PANEL_RESIZE':
        handlePanelResize(data.payload);
        break;
      case 'REQUEST_VIDEO_INFO':
        postToPanel({ type: 'VIDEO_INFO', payload: collectVideoInfo() });
        break;
      case 'ASK_AI':
      case 'SUMMARY':
      case 'LOAD_HISTORY':
      case 'INGEST_VIDEO': {
        const reqPayload = data.payload;
        if (!reqPayload || typeof reqPayload !== 'object' || typeof reqPayload.requestId !== 'string') {
          return;
        }
        const requestId = reqPayload.requestId;
        const op = data.type;
        console.log(`[Minions][${requestId}] content.js <- ${op}, opening port to background`);

        let settled = false;
        const port = chrome.runtime.connect({ name: 'minions-api' });
        const portEntry = { port, canceled: false };
        activePorts.add(portEntry);

        port.onMessage.addListener((msg) => {
          if (!msg || msg.requestId !== requestId) return;
          if (msg.type === 'PING') return;
          if (msg.type === 'STREAM_CHUNK') {
            postToPanel({
              type: 'API_STREAM',
              payload: { requestId, op, text: msg.text || '' }
            });
            return;
          }
          if (msg.type !== 'RESULT') return;

          settled = true;
          activePorts.delete(portEntry);
          try {
            port.disconnect();
          } catch (_) {}

          if (!msg.ok) {
            console.warn(`[Minions][${requestId}] content.js <- API_ERROR:`, msg.error);
            postToPanel({
              type: 'API_ERROR',
              payload: {
                requestId,
                op,
                error: msg.error || 'Backend request failed.'
              }
            });
            return;
          }

          console.log(`[Minions][${requestId}] content.js -> API_RESPONSE to panel`);
          postToPanel({
            type: 'API_RESPONSE',
            payload: {
              requestId,
              op,
              data: msg.data
            }
          });
        });

        port.onDisconnect.addListener(() => {
          activePorts.delete(portEntry);
          if (settled || portEntry.canceled) return;
          settled = true;
          const errMsg =
            (chrome.runtime.lastError && chrome.runtime.lastError.message) ||
            'Connection to background worker closed.';
          console.warn(`[Minions][${requestId}] content.js port disconnected:`, errMsg);
          postToPanel({
            type: 'API_ERROR',
            payload: {
              requestId,
              op,
              error: errMsg
            }
          });
        });

        port.postMessage({ type: op, payload: reqPayload });
        break;
      }
      default:
        break;
    }
  });

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (!message || typeof message.type !== 'string') return;
    if (message.type === 'TOGGLE_PANEL') {
      togglePanel();
      sendResponse({ ok: true, open: isOpen });
    }
  });

  function pushVideoInfo() {
    postToPanel({ type: 'VIDEO_INFO', payload: collectVideoInfo() });
  }

  function notifyIfVideoChanged() {
    const currentId = getVideoId(window.location.href);
    if (currentId !== lastVideoId) {
      lastVideoId = currentId;
      // Abort any in-flight LLM/summary requests for the previous video
      abortActiveRequests();
      setTimeout(pushVideoInfo, 450);
    }
  }

  window.addEventListener('yt-navigate-finish', notifyIfVideoChanged);
  window.addEventListener('yt-page-data-updated', () => setTimeout(pushVideoInfo, 250));
  window.addEventListener('popstate', notifyIfVideoChanged);
  lastVideoId = getVideoId(window.location.href);
})();
