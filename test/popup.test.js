/**
 * @jest-environment jsdom
 *
 * Tests for popup.js — the browser-action popup.
 *
 * popup.js runs at load: it grabs #status, calls
 * chrome.runtime.sendMessage({type:"getStatus"}, cb), and rewrites the
 * element's innerHTML based on the response. Each test sets up the DOM and a
 * chrome mock whose sendMessage invokes the callback with a chosen response,
 * then loads popup.js in an isolated module registry.
 */

function setupDom() {
  document.body.innerHTML = '<div class="status" id="status">Loading…</div>';
  return document.getElementById("status");
}

/**
 * @param {object} opts
 * @param {*}      opts.response  value passed to the sendMessage callback
 * @param {object} [opts.lastError]  value for chrome.runtime.lastError
 */
function installChrome({ response, lastError = null }) {
  global.chrome = {
    runtime: {
      lastError,
      sendMessage: jest.fn((_msg, cb) => cb(response)),
    },
  };
}

function loadPopup() {
  jest.isolateModules(() => {
    require("../popup.js");
  });
}

afterEach(() => {
  jest.restoreAllMocks();
  delete global.chrome;
  document.body.innerHTML = "";
});

test("requests status from the background worker on load", () => {
  const statusEl = setupDom();
  installChrome({ response: { hasToken: false, tokenPreview: null } });
  loadPopup();

  expect(chrome.runtime.sendMessage).toHaveBeenCalledTimes(1);
  expect(chrome.runtime.sendMessage.mock.calls[0][0]).toEqual({
    type: "getStatus",
  });
  expect(statusEl).toBeTruthy();
});

describe("unreachable background worker", () => {
  test("shows an error when chrome.runtime.lastError is set", () => {
    const statusEl = setupDom();
    installChrome({ response: undefined, lastError: { message: "no worker" } });
    loadPopup();

    expect(statusEl.innerHTML).toContain("Could not reach background worker.");
    expect(statusEl.innerHTML).toContain("dot none");
  });

  test("shows an error when the response is missing", () => {
    const statusEl = setupDom();
    installChrome({ response: null });
    loadPopup();

    expect(statusEl.innerHTML).toContain("Could not reach background worker.");
  });
});

describe("token status rendering", () => {
  test("renders the active state with the token preview", () => {
    const statusEl = setupDom();
    installChrome({
      response: { hasToken: true, tokenPreview: "abcdefgh…wxyz" },
    });
    loadPopup();

    expect(statusEl.innerHTML).toContain("Token stored and active.");
    expect(statusEl.innerHTML).toContain("dot ok");
    expect(statusEl.innerHTML).toContain("abcdefgh…wxyz");
    const tokenNode = statusEl.querySelector(".token");
    expect(tokenNode).not.toBeNull();
    expect(tokenNode.textContent).toBe("abcdefgh…wxyz");
  });

  test("renders the empty state with the capture hint", () => {
    const statusEl = setupDom();
    installChrome({ response: { hasToken: false, tokenPreview: null } });
    loadPopup();

    expect(statusEl.innerHTML).toContain("No token captured yet.");
    expect(statusEl.innerHTML).toContain("app.onepeloton.com");
    expect(statusEl.innerHTML).toContain("dot none");
    expect(statusEl.querySelector(".token")).toBeNull();
  });
});
