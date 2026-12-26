import { useEffect, useRef, useState, useCallback } from 'react';
import { getWsUrl, deviceApi } from '../deviceApi';

/**
 * Hook that connects to the device WebSocket for real-time updates.
 * Falls back to polling /current every 5 seconds if WebSocket fails.
 *
 * @param {string|null} deviceId - The device to connect to
 * @returns {{ data: object|null, connected: boolean }}
 */
export default function useDeviceWebSocket(deviceId) {
  const [data, setData] = useState(null);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef(null);
  const pollRef = useRef(null);
  const retryRef = useRef(0);

  const startPolling = useCallback(() => {
    if (!deviceId || pollRef.current) return;
    pollRef.current = setInterval(async () => {
      try {
        const d = await deviceApi.current(deviceId);
        setData(d);
      } catch (_) {}
    }, 5000);
  }, [deviceId]);

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!deviceId) {
      setData(null);
      setConnected(false);
      return;
    }

    let cancelled = false;

    function connect() {
      if (cancelled) return;
      const url = getWsUrl(deviceId);
      if (!url) {
        startPolling();
        return;
      }
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        setConnected(true);
        retryRef.current = 0;
        stopPolling();
        // Send a keepalive ping every 20 seconds
        ws._pingInterval = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send('ping');
          }
        }, 20000);
      };

      ws.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data);
          setData(parsed);
        } catch (_) {}
      };

      ws.onclose = () => {
        setConnected(false);
        clearInterval(ws._pingInterval);
        if (!cancelled) {
          // Auto-reconnect with exponential backoff (max 30s)
          const delay = Math.min(30000, 1000 * Math.pow(2, retryRef.current));
          retryRef.current += 1;
          startPolling(); // Poll while reconnecting
          setTimeout(connect, delay);
        }
      };

      ws.onerror = () => {
        ws.close();
      };
    }

    // Fetch initial data immediately
    deviceApi.current(deviceId).then(setData).catch(() => {});
    connect();

    return () => {
      cancelled = true;
      stopPolling();
      if (wsRef.current) {
        clearInterval(wsRef.current._pingInterval);
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [deviceId, startPolling, stopPolling]);

  return { data, connected };
}
