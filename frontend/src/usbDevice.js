/**
 * Reads the board that is plugged into this computer and sends its readings to
 * the backend, so nobody has to start serial_bridge.py. Uses the Web Serial API:
 * the browser asks which board to use once, and remembers the answer.
 *
 * It lives outside React, because it has to keep running while pages change.
 */
import { deviceApi, getWsUrl } from './deviceApi';
import { blockReader } from './serialText';

const BAUD_RATE = 115200;
const QUIET_AFTER = 15000;
const RETRY_AFTER = 5000;
// Without a live stream (Vercel) the page looks every 5 s, so sending more often only uses up quota
const SEND_EVERY = getWsUrl('any') ? 0 : 5000;
const MAX_WAITING = 600; // about 20 minutes of readings, kept while the backend is away
const STORE_KEY = 'AirSensePro.usb-devices';

export const DEFAULT_NAME = 'Live Hardware Sensor'; // the device serial_bridge.py uses
const DEFAULT_ID = 'live-sensor-01';

// USB chips found on Arduino, ESP32 and similar boards
const BOARDS = [0x10c4, 0x1a86, 0x0403, 0x2341, 0x2a03, 0x303a, 0x067b, 0x2e8a, 0x16c0]
  .map((usbVendorId) => ({ usbVendorId }));

export const usbSupported = typeof navigator !== 'undefined' && 'serial' in navigator;

/* ---------- state, read with useSyncExternalStore ---------- */

// status: idle, opening, waiting (for a first reading), quiet, live, lost, error
let state = { status: 'idle' };
const listeners = new Set();
const set = (next) => { state = next; listeners.forEach((fn) => fn()); };
export const getUsbState = () => state;
export const subscribeUsb = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

/* ---------- devices this browser has added, with their keys ---------- */

function load() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY)) || []; } catch { return []; }
}
function save(record) {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify([record, ...load().filter((r) => r.id !== record.id)]));
  } catch { /* works until the page is closed */ }
}
const boardOf = (port) => {
  const { usbVendorId, usbProductId } = port.getInfo();
  return `${usbVendorId}:${usbProductId}`;
};

export const lastName = () => load()[0]?.name || DEFAULT_NAME;

function newId(name) {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'device';
  return `${slug}-${crypto.randomUUID().slice(0, 6)}`;
}

async function register(name, board) {
  const id = name === DEFAULT_NAME ? DEFAULT_ID : newId(name);
  const { api_key: key } = await deviceApi.register({ device_id: id, name });
  const record = { id, name, key, board };
  save(record);
  return record;
}

/* ---------- the connection ---------- */

let current = null; // { port, reader, stopped, closed }

async function open(port) {
  await port.open({ baudRate: BAUD_RATE, bufferSize: 4096 });
  // Both lines on, as pyserial does. Other combinations hold some ESP32 boards in reset.
  await port.setSignals({ dataTerminalReady: true, requestToSend: true }).catch(() => {});
}

async function run(port, { name, record }) {
  let release;
  const session = { port, reader: null, stopped: false, closed: new Promise((resolve) => { release = resolve; }) };
  current = session;
  const isCurrent = () => current === session && !session.stopped;
  const board = boardOf(port);
  set({ status: 'opening', name });

  try {
    await open(port);
  } catch {
    release();
    if (isCurrent()) {
      current = null;
      set({ status: 'error', name, message: 'Another program or browser tab is using the board. Close the Arduino Serial Monitor, the serial bridge and other AirSensePro tabs, then try again.' });
    }
    return;
  }
  if (!isCurrent()) { await port.close().catch(() => {}); release(); return; }
  set({ status: 'waiting', name });

  const quiet = setTimeout(() => { if (isCurrent() && state.status === 'waiting') set({ status: 'quiet', name }); }, QUIET_AFTER);
  let queue = [];
  let sending = false;
  let nextSend = 0;
  let clockOffset = 0;

  // Runs when a reading arrives, not on a timer: browsers slow timers down in background tabs
  async function send() {
    if (sending || !queue.length || Date.now() < nextSend) return;
    sending = true;
    const batch = queue;
    queue = [];
    try {
      record ??= await register(name, board);
      const date = await deviceApi.sendReadings(record.id, record.key, batch);
      const offset = date ? Date.parse(date) - Date.now() : 0;
      clockOffset = Math.abs(offset) > 60000 ? offset : 0; // this computer's clock is wrong
      nextSend = Date.now() + SEND_EVERY;
      if (isCurrent() && state.status !== 'live') set({ status: 'live', name, id: record.id });
    } catch (err) {
      queue = [...batch, ...queue].slice(-MAX_WAITING);
      nextSend = Date.now() + RETRY_AFTER;
      if (err.status === 403 || err.status === 404) record = null; // the key was replaced or the database reset
      else if (err.status === 409) stop({ status: 'error', name, message: err.message });
      else if (isCurrent()) set({ status: 'error', name, id: record?.id, message: 'The board works, but the backend can’t be reached. Trying again.' });
    } finally {
      sending = false;
    }
  }

  const feed = blockReader((reading) => {
    queue.push({ ...reading, timestamp: new Date(Date.now() + clockOffset).toISOString() });
    send();
  });

  // A damaged byte ends the stream but not the connection, so keep asking for a new one
  while (port.readable && !session.stopped) {
    session.reader = port.readable.getReader();
    try {
      for (;;) {
        const { value, done } = await session.reader.read();
        if (done) break;
        feed(value);
      }
    } catch { /* port.readable is null when the board is gone */ } finally {
      session.reader.releaseLock();
    }
  }
  clearTimeout(quiet);
  await port.close().catch(() => {});
  release();
  if (current === session) current = null;
  if (!session.stopped) set({ status: 'lost', name, id: record?.id });
}

async function stop(next) {
  const session = current;
  if (!session) return;
  session.stopped = true;
  current = null;
  set(next);
  await session.reader?.cancel().catch(() => {});
  await session.closed;
}

/* ---------- what the page calls ---------- */

/** Opens the browser's list of boards. Has to be called from a click. */
export async function addUsbDevice(name, { showAll } = {}) {
  let port;
  try {
    port = await navigator.serial.requestPort(showAll ? {} : { filters: BOARDS });
  } catch (err) {
    if (err.name === 'NotFoundError') set({ status: 'idle', cancelled: true });
    else set({ status: 'error', message: 'The browser did not allow USB access. Check the site’s permissions and try again.' });
    return;
  }
  await stop({ status: 'opening', name }); // when another board was in use
  const board = boardOf(port);
  run(port, { name, record: load().find((r) => r.board === board && r.name === name) });
}

/** Stops sending and makes the browser forget the board, so it stays off after a reload. */
export async function removeUsbDevice() {
  const port = current?.port;
  await stop({ status: 'idle' });
  await port?.forget?.().catch(() => {});
}

/** Picks up a board that was added before: after a reload, or when it is plugged in again. */
export async function resumeUsbDevice() {
  if (!usbSupported || current) return;
  const known = load();
  for (const port of await navigator.serial.getPorts()) {
    const record = known.find((r) => r.board === boardOf(port));
    if (record && !current) { run(port, { name: record.name, record }); return; }
  }
}

if (usbSupported) {
  navigator.serial.addEventListener('connect', () => setTimeout(resumeUsbDevice, 1000)); // let the board start
  document.addEventListener('visibilitychange', () => { if (!document.hidden) resumeUsbDevice(); });
}
