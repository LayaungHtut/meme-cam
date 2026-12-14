import { useCallback, useEffect, useRef, useState } from "react";
import type {
  CameraDevice,
  EngineConnectionConfig,
  EngineFullState,
} from "../types/ipc";

declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

async function resolveConnectionConfig(): Promise<EngineConnectionConfig> {
  // 1. Inside Tauri 2 desktop shell, ask Rust sidecar manager for connection + token
  if (typeof window !== "undefined" && window.__TAURI_INTERNALS__) {
    try {
      const { invoke } = await import("@tauri-apps/api/core");
      const info = await invoke<{
        ws_url: string;
        preview_base_url: string;
        token: string;
      }>("get_engine_connection");
      return {
        wsUrl: info.ws_url,
        previewBaseUrl: info.preview_base_url,
        token: info.token,
      };
    } catch {
      // Fall through to URL/default config
    }
  }

  // 2. Query string (?ws=...&preview=...&token=...) used by scripts/run_dev.ps1
  const params = new URLSearchParams(window.location.search);
  const wsUrl = params.get("ws") || localStorage.getItem("memecam_ws_url") || "ws://127.0.0.1:8765";
  const previewBaseUrl =
    params.get("preview") || localStorage.getItem("memecam_preview_url") || "http://127.0.0.1:8766";
  const token =
    params.get("token") || localStorage.getItem("memecam_ipc_token") || "memecam-dev-token";

  if (params.get("token")) {
    localStorage.setItem("memecam_ipc_token", token);
  }
  return { wsUrl, previewBaseUrl, token };
}

export function useMemeCamEngine() {
  const [connection, setConnection] = useState<EngineConnectionConfig | null>(null);
  const [connected, setConnected] = useState(false);
  const [engineState, setEngineState] = useState<EngineFullState | null>(null);
  const [cameras, setCameras] = useState<CameraDevice[]>([]);
  const [diagnostics, setDiagnostics] = useState<Record<string, unknown> | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [captureFps, setCaptureFps] = useState<number>(0);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const reqCounterRef = useRef(0);

  const sendCommand = useCallback((type: string, payload: Record<string, unknown> = {}) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setLastError("Engine is not connected. Start the local MemeCam engine first.");
      return;
    }
    reqCounterRef.current += 1;
    ws.send(
      JSON.stringify({
        type,
        payload,
        request_id: `ui-${reqCounterRef.current}`,
      })
    );
  }, []);

  useEffect(() => {
    let active = true;
    resolveConnectionConfig().then((cfg) => {
      if (active) setConnection(cfg);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!connection) return;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      const url = `${connection.wsUrl}/?token=${encodeURIComponent(connection.token)}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (disposed) return;
        setConnected(true);
        setLastError(null);
      };

      ws.onmessage = (evt) => {
        if (disposed) return;
        try {
          const msg = JSON.parse(evt.data as string);
          const { type, payload } = msg;
          if (type === "ENGINE_READY") {
            if (payload?.state) setEngineState(payload.state);
            ws.send(JSON.stringify({ type: "LIST_CAMERAS", payload: {}, request_id: "init-cams" }));
          } else if (type === "STATE_SNAPSHOT") {
            setEngineState(payload);
          } else if (type === "CAMERA_LIST") {
            setCameras(payload?.cameras || []);
          } else if (type === "CAMERA_CONNECTED" || type === "CAMERA_DISCONNECTED") {
            setEngineState((prev) => (prev ? { ...prev, camera: payload } : prev));
          } else if (type === "VIRTUAL_CAMERA_READY" || type === "VIRTUAL_CAMERA_ERROR") {
            setEngineState((prev) => (prev ? { ...prev, virtual_camera: payload } : prev));
            if (type === "VIRTUAL_CAMERA_ERROR" && payload?.error) {
              setLastError(payload.error);
            }
          } else if (type === "DETECTION_UPDATE") {
            setEngineState((prev) => (prev ? { ...prev, detection: payload } : prev));
          } else if (type === "FPS_UPDATE") {
            setCaptureFps(payload?.capture_fps ?? 0);
            setEngineState((prev) =>
              prev
                ? {
                    ...prev,
                    output_fps: payload?.output_fps ?? prev.output_fps,
                    output_source: payload?.output_source ?? prev.output_source,
                    reaction: payload?.reaction_snapshot ?? prev.reaction,
                  }
                : prev
            );
          } else if (type === "REACTION_STARTED" || type === "REACTION_FINISHED") {
            ws.send(JSON.stringify({ type: "GET_STATE", payload: {}, request_id: "sync-react" }));
          } else if (type === "SETTINGS_UPDATED") {
            setEngineState((prev) => (prev ? { ...prev, settings: payload } : prev));
          } else if (type === "DIAGNOSTICS") {
            setDiagnostics((prev) => ({ ...(prev || {}), ...payload }));
          } else if (type === "ENGINE_ERROR") {
            setLastError(payload?.message || "Unknown engine error");
          }
        } catch {
          // Ignore malformed event
        }
      };

      ws.onclose = () => {
        if (disposed) return;
        setConnected(false);
        wsRef.current = null;
        reconnectTimerRef.current = window.setTimeout(connect, 1800);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimerRef.current !== null) {
        clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [connection]);

  const previewStreamUrl = connection
    ? `${connection.previewBaseUrl}/preview.mjpeg?token=${encodeURIComponent(connection.token)}`
    : null;

  const getMemeImageUrl = useCallback(
    (memeId: string) => {
      if (!connection) return "";
      return `${connection.previewBaseUrl}/meme/${encodeURIComponent(memeId)}?token=${encodeURIComponent(
        connection.token
      )}`;
    },
    [connection]
  );

  return {
    connected,
    engineState,
    cameras,
    diagnostics,
    lastError,
    clearError: () => setLastError(null),
    captureFps,
    previewStreamUrl,
    getMemeImageUrl,
    sendCommand,
  };
}
