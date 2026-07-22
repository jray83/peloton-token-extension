/**
 * A minimal, controllable mock of the subset of the `chrome.*` extension API
 * that background.js touches. Installed as a global before the module under
 * test is loaded; the module registers its listeners through this mock and the
 * tests drive them via the returned `listeners` handle.
 */
function makeChromeMock() {
  const store = {};
  const listeners = {};

  const chrome = {
    runtime: {
      // Tests set this to a truthy { message } to simulate a native-host error.
      lastError: null,
      // Default: report success. Tests override with mockImplementation.
      sendNativeMessage: jest.fn((_host, _msg, cb) => {
        cb({ success: true, message: "ok" });
      }),
      onMessage: {
        addListener: (cb) => {
          listeners.onMessage = cb;
        },
      },
    },
    webRequest: {
      onBeforeSendHeaders: {
        addListener: (cb) => {
          listeners.onBeforeSendHeaders = cb;
        },
      },
    },
    storage: {
      local: {
        _store: store,
        get: jest.fn((key, cb) => cb({ [key]: store[key] })),
        set: jest.fn((obj, cb) => {
          Object.assign(store, obj);
          if (cb) cb();
        }),
      },
    },
    notifications: {
      create: jest.fn(),
    },
  };

  return { chrome, listeners, store };
}

/** Build a requestHeaders-style details object with the given headers. */
function requestWithHeaders(headers) {
  return { requestHeaders: headers };
}

module.exports = { makeChromeMock, requestWithHeaders };
