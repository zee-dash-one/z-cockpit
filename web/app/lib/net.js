// Lets the scheduler cancel reads. cockpit-api.js has no `signal` option, so while a screen load is in flight
// GET requests (and only GET: never a write) get that load's AbortSignal through a thin fetch wrapper.
let readSignal = null;

export function setReadSignal(signal) { readSignal = signal; }
export function clearReadSignal(signal) { if (readSignal === signal) readSignal = null; }

export function installFetchSignal(target = window) {
  const original = target.fetch.bind(target);
  target.fetch = (input, init = {}) => {
    const method = String((init && init.method) || (input && input.method) || "GET").toUpperCase();
    if (method === "GET" && readSignal && !(init && init.signal)) init = { ...init, signal: readSignal };
    return original(input, init);
  };
}
