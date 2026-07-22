/**
 * Tests for background.js — the extension service worker.
 *
 * background.js registers its listeners at module-load time, so each test
 * installs a fresh chrome mock on `global.chrome`, then loads the module in an
 * isolated registry (jest.isolateModules) to reset its module-level debounce
 * state. The captured listeners are driven directly.
 */
const { makeChromeMock, requestWithHeaders } = require("./helpers/chromeMock");

const STORAGE_KEY = "lastToken";

function bearer(value) {
  return requestWithHeaders([{ name: "Authorization", value: `Bearer ${value}` }]);
}

let chrome, listeners, store;

function loadBackground() {
  jest.isolateModules(() => {
    require("../background.js");
  });
}

beforeEach(() => {
  jest.useFakeTimers();
  // background.js logs to the console on its error paths by design; keep the
  // test output clean while still allowing assertions on the calls if needed.
  jest.spyOn(console, "log").mockImplementation(() => {});
  jest.spyOn(console, "error").mockImplementation(() => {});
  ({ chrome, listeners, store } = makeChromeMock());
  global.chrome = chrome;
  loadBackground();
});

afterEach(() => {
  jest.clearAllTimers();
  jest.useRealTimers();
  jest.restoreAllMocks();
  delete global.chrome;
});

// ---------------------------------------------------------------------------
// Header parsing
// ---------------------------------------------------------------------------
describe("header parsing", () => {
  test("ignores requests without an Authorization header", () => {
    listeners.onBeforeSendHeaders(
      requestWithHeaders([{ name: "Content-Type", value: "application/json" }])
    );
    jest.advanceTimersByTime(500);
    expect(chrome.runtime.sendNativeMessage).not.toHaveBeenCalled();
  });

  test("ignores non-Bearer Authorization schemes", () => {
    listeners.onBeforeSendHeaders(
      requestWithHeaders([{ name: "Authorization", value: "Basic abc123" }])
    );
    jest.advanceTimersByTime(500);
    expect(chrome.runtime.sendNativeMessage).not.toHaveBeenCalled();
  });

  test("ignores an empty Bearer token", () => {
    listeners.onBeforeSendHeaders(bearer("   "));
    jest.advanceTimersByTime(500);
    expect(chrome.runtime.sendNativeMessage).not.toHaveBeenCalled();
  });

  test("does not crash when requestHeaders is absent", () => {
    expect(() => {
      listeners.onBeforeSendHeaders({});
      jest.advanceTimersByTime(500);
    }).not.toThrow();
    expect(chrome.runtime.sendNativeMessage).not.toHaveBeenCalled();
  });

  test("matches the Authorization header case-insensitively", () => {
    listeners.onBeforeSendHeaders(
      requestWithHeaders([{ name: "AUTHORIZATION", value: "Bearer TOKEN1" }])
    );
    jest.advanceTimersByTime(500);
    expect(chrome.runtime.sendNativeMessage).toHaveBeenCalledTimes(1);
    expect(chrome.runtime.sendNativeMessage.mock.calls[0][1]).toEqual({
      token: "TOKEN1",
    });
  });
});

// ---------------------------------------------------------------------------
// Debounce
// ---------------------------------------------------------------------------
describe("debounce", () => {
  test("does not fire before the 500ms quiet period", () => {
    listeners.onBeforeSendHeaders(bearer("TOKEN1"));
    jest.advanceTimersByTime(499);
    expect(chrome.runtime.sendNativeMessage).not.toHaveBeenCalled();
    jest.advanceTimersByTime(1);
    expect(chrome.runtime.sendNativeMessage).toHaveBeenCalledTimes(1);
  });

  test("collapses rapid requests into a single call with the latest token", () => {
    listeners.onBeforeSendHeaders(bearer("TOKEN1"));
    jest.advanceTimersByTime(200);
    listeners.onBeforeSendHeaders(bearer("TOKEN2"));
    jest.advanceTimersByTime(200);
    listeners.onBeforeSendHeaders(bearer("TOKEN3"));
    jest.advanceTimersByTime(500);

    expect(chrome.runtime.sendNativeMessage).toHaveBeenCalledTimes(1);
    expect(chrome.runtime.sendNativeMessage.mock.calls[0][1]).toEqual({
      token: "TOKEN3",
    });
  });
});

// ---------------------------------------------------------------------------
// processToken: dedup + native-host response handling
// ---------------------------------------------------------------------------
describe("processToken", () => {
  test("skips the native host when the token is unchanged", () => {
    store[STORAGE_KEY] = "SAME";
    listeners.onBeforeSendHeaders(bearer("SAME"));
    jest.advanceTimersByTime(500);
    expect(chrome.runtime.sendNativeMessage).not.toHaveBeenCalled();
  });

  test("on success: persists the token and shows a success notification", () => {
    chrome.runtime.sendNativeMessage.mockImplementation((_h, _m, cb) =>
      cb({ success: true, message: "Saved to Keychain" })
    );

    listeners.onBeforeSendHeaders(bearer("NEWTOKEN"));
    jest.advanceTimersByTime(500);

    expect(store[STORAGE_KEY]).toBe("NEWTOKEN");
    expect(chrome.notifications.create).toHaveBeenCalledTimes(1);
    const notif = chrome.notifications.create.mock.calls[0][0];
    expect(notif.title).toBe("Peloton Token Refreshed");
    expect(notif.message).toBe("Saved to Keychain");
  });

  test("on chrome.runtime.lastError: errors without persisting the token", () => {
    chrome.runtime.sendNativeMessage.mockImplementation((_h, _m, cb) => {
      chrome.runtime.lastError = { message: "host not found" };
      cb(undefined);
      chrome.runtime.lastError = null;
    });

    listeners.onBeforeSendHeaders(bearer("NEWTOKEN"));
    jest.advanceTimersByTime(500);

    expect(store[STORAGE_KEY]).toBeUndefined();
    expect(chrome.storage.local.set).not.toHaveBeenCalled();
    const notif = chrome.notifications.create.mock.calls[0][0];
    expect(notif.title).toBe("Peloton Token Error");
    expect(notif.message).toContain("host not found");
    expect(notif.priority).toBe(2);
  });

  test("on response.success=false: errors without persisting the token", () => {
    chrome.runtime.sendNativeMessage.mockImplementation((_h, _m, cb) =>
      cb({ success: false, error: "Keychain denied" })
    );

    listeners.onBeforeSendHeaders(bearer("NEWTOKEN"));
    jest.advanceTimersByTime(500);

    expect(store[STORAGE_KEY]).toBeUndefined();
    expect(chrome.storage.local.set).not.toHaveBeenCalled();
    const notif = chrome.notifications.create.mock.calls[0][0];
    expect(notif.title).toBe("Peloton Token Error");
    expect(notif.message).toContain("Keychain denied");
  });
});

// ---------------------------------------------------------------------------
// getStatus message handler
// ---------------------------------------------------------------------------
describe("getStatus handler", () => {
  test("reports hasToken=false when nothing is stored", () => {
    const sendResponse = jest.fn();
    const keepOpen = listeners.onMessage({ type: "getStatus" }, {}, sendResponse);

    expect(keepOpen).toBe(true);
    expect(sendResponse).toHaveBeenCalledWith({
      hasToken: false,
      tokenPreview: null,
    });
  });

  test("reports hasToken=true with a masked preview when stored", () => {
    store[STORAGE_KEY] = "abcdefgh0000wxyz";
    const sendResponse = jest.fn();
    listeners.onMessage({ type: "getStatus" }, {}, sendResponse);

    expect(sendResponse).toHaveBeenCalledWith({
      hasToken: true,
      tokenPreview: "abcdefgh…wxyz",
    });
  });

  test("ignores unrelated message types", () => {
    const sendResponse = jest.fn();
    const result = listeners.onMessage({ type: "somethingElse" }, {}, sendResponse);
    expect(result).toBeUndefined();
    expect(sendResponse).not.toHaveBeenCalled();
  });
});
