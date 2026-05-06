const DAEMON_URL = "http://127.0.0.1:8765/ingest";

function isWikiArticle(url) {
  try {
    const parsed = new URL(url);
    if (!parsed.hostname.endsWith(".wikipedia.org")) return false;
    const parts = parsed.pathname.split("/");
    if (parts[1] !== "wiki" || !parts[2]) return false;
    const excluded = ["Special:", "Talk:", "Help:", "Wikipedia:", "File:",  
  "Portal:", "Template:", "Category:", "User:", "Draft:"];   
  return !excluded.some(prefix => parts[2].startsWith(prefix));
  } catch (_) {
    return false; //invalid URL
  }
}

async function notifyDaemon(url) {
  try {
    await fetch(DAEMON_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },

      body: JSON.stringify({ url, browser: "Firefox" }),
    });
  } catch (_) {
    // Daemon not running — fail silently
  }
}

// Fires when a tab finishes loading a new URL
browser.tabs.onUpdated.addListener((_, changeInfo, tab) => {
   if( changeInfo.status === "complete" && isWikiArticle(tab.url)) {
    notifyDaemon(tab.url);
   }
});

// Fires when the user switches to a different tab
browser.tabs.onActivated.addListener(async (activeInfo) => {

  const tab = await browser.tabs.get(activeInfo.tabId);
  if (isWikiArticle(tab.url)) {
    notifyDaemon(tab.url);
  }
});
