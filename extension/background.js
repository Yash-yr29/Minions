// Handles the extension toolbar click and tells the content script to open or close the panel.
const YOUTUBE_ORIGIN = 'https://www.youtube.com';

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
    chrome.action.setTitle({
      tabId: tab.id,
      title: 'Toggle Minions Assistant'
    });
  } catch (err) {
    // Content script is unavailable (e.g., tab was open before extension was loaded)
    console.warn('[Minions] Content script unavailable. Please refresh the YouTube tab.', err);
    chrome.action.setBadgeText({ tabId: tab.id, text: '!' });
    chrome.action.setBadgeBackgroundColor({ tabId: tab.id, color: '#7b5cf0' });
    chrome.action.setTitle({
      tabId: tab.id,
      title: 'Minions: Please refresh this YouTube tab to activate'
    });
  }
});
