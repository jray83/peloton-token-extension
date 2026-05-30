const NATIVE_HOST = "com.peloton.tokenhost";
const STORAGE_KEY = "lastToken";

// Debounce: only forward token if it changed
let pendingToken = null;
let debounceTimer = null;

chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    const authHeader = details.requestHeaders?.find(
      (h) => h.name.toLowerCase() === "authorization"
    );
    if (!authHeader?.value?.startsWith("Bearer ")) return;

    const token = authHeader.value.slice("Bearer ".length).trim();
    if (!token) return;

    // Debounce: many requests fire in quick succession; only process after 500ms quiet
    if (debounceTimer) clearTimeout(debounceTimer);
    pendingToken = token;
    debounceTimer = setTimeout(() => processToken(pendingToken), 500);
  },
  { urls: ["*://api.onepeloton.com/*"] },
  ["requestHeaders", "extraHeaders"]
);

function processToken(token) {
  chrome.storage.local.get(STORAGE_KEY, (result) => {
    if (result[STORAGE_KEY] === token) {
      // Token unchanged — no action needed
      return;
    }

    console.log("[Peloton] New token detected, forwarding to native host…");

    chrome.runtime.sendNativeMessage(
      NATIVE_HOST,
      { token },
      (response) => {
        if (chrome.runtime.lastError) {
          console.error("[Peloton] Native host error:", chrome.runtime.lastError.message);
          showNotification("error", "Token update failed: " + chrome.runtime.lastError.message);
          return;
        }

        if (response?.success) {
          chrome.storage.local.set({ [STORAGE_KEY]: token });
          showNotification("success", response.message || "Token refreshed successfully.");
        } else {
          console.error("[Peloton] Native host returned failure:", response);
          showNotification("error", "Token write failed: " + (response?.error || "unknown error"));
        }
      }
    );
  });
}

function showNotification(type, message) {
  chrome.notifications.create({
    type: "basic",
    iconUrl: type === "success" ? "icons/icon48.png" : "icons/icon48.png",
    title: type === "success" ? "Peloton Token Refreshed" : "Peloton Token Error",
    message,
    priority: type === "error" ? 2 : 0,
  });
}

// Expose last-known token status to popup
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "getStatus") {
    chrome.storage.local.get(STORAGE_KEY, (result) => {
      const token = result[STORAGE_KEY];
      sendResponse({
        hasToken: !!token,
        tokenPreview: token ? token.slice(0, 8) + "…" + token.slice(-4) : null,
      });
    });
    return true; // keep channel open for async response
  }
});
