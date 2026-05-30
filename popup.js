const statusEl = document.getElementById("status");

chrome.runtime.sendMessage({ type: "getStatus" }, (response) => {
  if (chrome.runtime.lastError || !response) {
    statusEl.innerHTML = '<span class="dot none"></span>Could not reach background worker.';
    return;
  }

  if (response.hasToken) {
    statusEl.innerHTML =
      `<span class="dot ok"></span>Token stored and active.` +
      `<div class="token">${response.tokenPreview}</div>`;
  } else {
    statusEl.innerHTML =
      '<span class="dot none"></span>No token captured yet.<br>' +
      '<small>Browse to app.onepeloton.com and log in to trigger capture.</small>';
  }
});
