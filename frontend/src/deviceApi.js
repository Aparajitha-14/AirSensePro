/**
 * API wrapper for the Live Device endpoints.
 * Mirrors the structure of api.js for the existing dashboard.
 */
const BASE_URL = import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.DEV ? 'http://localhost:8000' : '');

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch (_) {}
    throw Object.assign(new Error(detail), { status: res.status });
  }
  return res.json();
}

export const deviceApi = {
  /** List all registered devices */
  listDevices: () => request('/api/devices'),

  /** Register a device. The answer holds its key, which is shown only this once. */
  register: (device) => request('/api/devices/register', { method: 'POST', body: JSON.stringify(device) }),

  /** Send readings as the device itself. Returns the server's time, where the browser may see it. */
  async sendReadings(deviceId, key, readings) {
    const res = await fetch(`${BASE_URL}/api/devices/${deviceId}/readings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Device-Key': key },
      body: JSON.stringify({ readings }),
    });
    if (!res.ok) throw Object.assign(new Error(res.statusText), { status: res.status });
    return res.headers.get('date');
  },

  /** Get current reading + indoor AQI + health score for a device */
  current: (deviceId) => request(`/api/devices/${deviceId}/current`),

  /** Get historical readings */
  history: (deviceId, range = '24h') => request(`/api/devices/${deviceId}/history?range=${range}`),

  /** Get 24h prediction */
  predict: (deviceId) => request(`/api/devices/${deviceId}/predict`),

  /** Generate a report for the device */
  requestReport: (deviceId, { email, format }) =>
    request(`/api/devices/${deviceId}/report`, {
      method: 'POST',
      body: JSON.stringify({ email, format }),
    }),

  /** Get download URL for a device report */
  downloadReportUrl: (deviceId, reportId) =>
    `${BASE_URL}/api/devices/${deviceId}/report/${reportId}/download`,
};

/**
 * Build WebSocket URL for a device.
 * Uses VITE_WS_BASE_URL if set, otherwise derives from VITE_API_BASE_URL.
 * Null when the app is served next to its API (Vercel). There a reading and the
 * open page can land on different copies of the backend, so a socket would stay
 * silent, and the page asks for new readings instead.
 */
export function getWsUrl(deviceId) {
  const wsBase = import.meta.env.VITE_WS_BASE_URL
    || BASE_URL.replace(/^http/, 'ws');
  return wsBase ? `${wsBase}/ws/devices/${deviceId}` : null;
}
