import React, { useState } from "react";
import {
  Activity,
  AlertTriangle,
  Camera,
  CameraOff,
  Pause,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Tv,
  Zap,
} from "lucide-react";
import type { CameraDevice, EngineFullState } from "../types/ipc";

interface StudioViewProps {
  connected: boolean;
  state: EngineFullState | null;
  cameras: CameraDevice[];
  captureFps: number;
  previewStreamUrl: string | null;
  getMemeImageUrl: (memeId: string) => string;
  sendCommand: (type: string, payload?: Record<string, unknown>) => void;
}

export const StudioView: React.FC<StudioViewProps> = ({
  connected,
  state,
  cameras,
  captureFps,
  previewStreamUrl,
  getMemeImageUrl,
  sendCommand,
}) => {
  const [selectedCam, setSelectedCam] = useState<number>(
    Number(state?.settings?.camera_index ?? 0)
  );
  const [selectedVcamBackend, setSelectedVcamBackend] = useState<string>(
    state?.settings?.virtual_camera_backend || "auto"
  );

  const camStatus = state?.camera?.status ?? "DISCONNECTED";
  const vcam = state?.virtual_camera;
  const reaction = state?.reaction;
  const detection = state?.detection;
  const activeReaction = reaction?.active_reaction ?? null;

  const isCameraRunning = camStatus === "CONNECTED" || camStatus === "CONNECTING" || camStatus === "RECOVERING";
  const isPaused = reaction?.state === "PAUSED";
  const isReactionActive = reaction?.state === "REACTION_ACTIVE" && activeReaction !== null;

  const remainingPct =
    activeReaction && activeReaction.duration_ms > 0
      ? Math.max(0, Math.min(100, (activeReaction.remaining_ms / activeReaction.duration_ms) * 100))
      : 0;

  const outputBadge = (() => {
    const src = state?.output_source || "STATUS_CARD";
    if (src === "MEME") {
      return {
        label: `TRANSMITTING MEME: ${activeReaction?.meme_name || "ACTIVE"}`,
        cls: "bg-violet-600/90 text-white border-violet-400/50",
      };
    }
    if (src === "LIVE_CAMERA") {
      return {
        label: "LIVE WEBCAM FEED",
        cls: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
      };
    }
    if (src === "DIAGNOSTIC_BARS") {
      return {
        label: "DIAGNOSTIC TEST SIGNAL",
        cls: "bg-sky-500/20 text-sky-300 border-sky-500/40",
      };
    }
    return {
      label: "STANDBY / NO CAMERA",
      cls: "bg-zinc-800/90 text-zinc-300 border-zinc-700",
    };
  })();

  const enabledMemes = (state?.memes || []).filter((m) => m.enabled);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 h-full">
      {/* Left: Live Monitor + Emergency Restore + Manual Reaction Deck */}
      <div className="xl:col-span-8 flex flex-col gap-5">
        {/* Live Video Monitor */}
        <div className="bg-[#111118] border border-[#252536] rounded-2xl overflow-hidden shadow-2xl">
          <div className="flex items-center justify-between px-4 py-3 border-b border-[#252536] bg-[#14141e]">
            <div className="flex items-center gap-3">
              <span
                className={`inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold tracking-wide border ${outputBadge.cls}`}
              >
                <span className="w-2 h-2 rounded-full bg-current animate-pulse" />
                {outputBadge.label}
              </span>
              {vcam?.connected && (
                <span
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
                    vcam.is_real_device
                      ? "bg-violet-500/15 text-violet-300 border-violet-500/35"
                      : "bg-amber-500/15 text-amber-300 border-amber-500/35"
                  }`}
                >
                  <Radio className="w-3.5 h-3.5" />
                  {vcam.is_real_device ? vcam.device_name : "Diagnostic Sink (Not a Real VCam)"}
                </span>
              )}
            </div>

            <div className="flex items-center gap-4 text-xs font-mono text-zinc-400">
              <span>
                OUT <strong className="text-zinc-100">{state?.output_fps?.toFixed(1) ?? "0.0"}</strong> FPS
              </span>
              <span>
                CAM <strong className="text-zinc-100">{captureFps.toFixed(1)}</strong> FPS
              </span>
              <span>
                {state?.settings?.output_width || 1280}×{state?.settings?.output_height || 720}
              </span>
            </div>
          </div>

          {/* 16:9 Preview Canvas */}
          <div className="relative aspect-video bg-black flex items-center justify-center overflow-hidden">
            {connected && previewStreamUrl ? (
              <img
                src={previewStreamUrl}
                alt="MemeCam live composed output preview"
                className="w-full h-full object-contain select-none"
              />
            ) : (
              <div className="text-center space-y-2 p-6">
                <CameraOff className="w-10 h-10 text-zinc-600 mx-auto" />
                <p className="text-sm text-zinc-400">Waiting for local MemeCam engine connection...</p>
                <p className="text-xs text-zinc-500 font-mono">127.0.0.1 loopback IPC</p>
              </div>
            )}

            {/* Active Reaction Countdown Bar */}
            {isReactionActive && activeReaction && (
              <div className="absolute bottom-0 inset-x-0 bg-gradient-to-t from-black/90 via-black/60 to-transparent p-4">
                <div className="flex items-center justify-between text-xs mb-1.5">
                  <span className="font-semibold text-violet-200 flex items-center gap-2">
                    <Zap className="w-3.5 h-3.5 text-violet-400" />
                    {activeReaction.meme_name} ({activeReaction.source}
                    {activeReaction.expression_name ? ` · ${activeReaction.expression_name}` : ""})
                  </span>
                  <span className="font-mono text-zinc-200">
                    {(activeReaction.remaining_ms / 1000).toFixed(1)}s left
                  </span>
                </div>
                <div className="h-2 bg-zinc-800 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-violet-500 to-sky-400 transition-all duration-150"
                    style={{ width: `${remainingPct}%` }}
                  />
                </div>
              </div>
            )}
          </div>

          {/* Bottom Monitor Action Strip */}
          <div className="p-4 bg-[#12121b] border-t border-[#252536] flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                onClick={() =>
                  sendCommand("SET_AUTO_DETECTION", {
                    enabled: !(reaction?.auto_detection_enabled ?? true),
                  })
                }
                disabled={!connected}
                className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                  reaction?.auto_detection_enabled
                    ? "bg-violet-600/20 text-violet-200 border-violet-500/50 hover:bg-violet-600/30"
                    : "bg-zinc-900 text-zinc-400 border-zinc-700 hover:text-zinc-200"
                }`}
              >
                <Sparkles className="w-4 h-4" />
                Auto Detection: {reaction?.auto_detection_enabled ? "ON" : "OFF"}
                <kbd className="ml-1 px-1.5 py-0.5 text-[10px] rounded bg-black/40 text-zinc-400">Alt+M</kbd>
              </button>

              <button
                onClick={() => sendCommand("TOGGLE_PAUSE")}
                disabled={!connected}
                className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                  isPaused
                    ? "bg-amber-500/20 text-amber-200 border-amber-500/50"
                    : "bg-zinc-900 text-zinc-300 border-zinc-700 hover:bg-zinc-800"
                }`}
              >
                {isPaused ? <Play className="w-4 h-4" /> : <Pause className="w-4 h-4" />}
                {isPaused ? "Resume" : "Pause"}
                <kbd className="ml-1 px-1.5 py-0.5 text-[10px] rounded bg-black/40 text-zinc-400">Alt+P</kbd>
              </button>

              <button
                onClick={() =>
                  sendCommand("SET_DIAGNOSTIC_MODE", { enabled: !state?.diagnostic_mode })
                }
                disabled={!connected}
                className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                  state?.diagnostic_mode
                    ? "bg-sky-500/20 text-sky-200 border-sky-400/50"
                    : "bg-zinc-900 text-zinc-300 border-zinc-700 hover:bg-zinc-800"
                }`}
              >
                <Tv className="w-4 h-4" />
                Test Bars: {state?.diagnostic_mode ? "ON" : "OFF"}
              </button>
            </div>

            {/* Highly Visible Emergency Return to Camera Button */}
            <button
              onClick={() => sendCommand("EMERGENCY_RESTORE")}
              disabled={!connected}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-bold tracking-wide bg-red-600 hover:bg-red-500 text-white shadow-lg shadow-red-950/50 transition active:scale-[0.98] disabled:opacity-50"
            >
              <RotateCcw className="w-4 h-4" />
              EMERGENCY RETURN TO CAMERA
              <kbd className="ml-1 px-1.5 py-0.5 text-[10px] rounded bg-black/30">Alt+0</kbd>
            </button>
          </div>
        </div>

        {/* Manual Reaction Pad */}
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h2 className="text-sm font-semibold text-zinc-100">Manual Reaction Deck</h2>
              <p className="text-xs text-zinc-400">
                Click any meme to trigger immediately (overrides automatic reactions).
              </p>
            </div>
            <span className="text-xs text-zinc-500 font-mono">
              {enabledMemes.length} active meme{enabledMemes.length === 1 ? "" : "s"}
            </span>
          </div>

          {enabledMemes.length === 0 ? (
            <div className="text-xs text-zinc-500 py-6 text-center border border-dashed border-[#252536] rounded-xl">
              No enabled memes found. Import images in the Meme Library tab.
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {enabledMemes.map((meme) => {
                const isActive = activeReaction?.meme_id === meme.id;
                const hotkeyLabel = meme.hotkeys[0]?.key_combination;
                return (
                  <button
                    key={meme.id}
                    onClick={() => sendCommand("TRIGGER_MEME", { meme_id: meme.id })}
                    disabled={!connected}
                    className={`group relative rounded-xl overflow-hidden border text-left transition active:scale-[0.98] ${
                      isActive
                        ? "border-violet-400 ring-2 ring-violet-500/40 bg-violet-950/40"
                        : "border-[#252536] hover:border-violet-500/60 bg-[#171722]"
                    }`}
                  >
                    <div className="aspect-video bg-black overflow-hidden">
                      <img
                        src={getMemeImageUrl(meme.id)}
                        alt={meme.name}
                        className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                      />
                    </div>
                    <div className="p-2.5 flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-zinc-100 truncate">
                        {meme.name}
                      </span>
                      {hotkeyLabel && (
                        <kbd className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-black/60 text-violet-300 border border-violet-500/30 shrink-0">
                          {hotkeyLabel}
                        </kbd>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Right Sidebar: Hardware Controls + Live Telemetry */}
      <div className="xl:col-span-4 flex flex-col gap-5">
        {/* Physical Webcam Control */}
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-4 space-y-3.5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Camera className="w-4 h-4 text-violet-400" />
              Physical Webcam
            </h3>
            <span
              className={`text-[11px] font-mono px-2 py-0.5 rounded-full border ${
                camStatus === "CONNECTED"
                  ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/40"
                  : camStatus === "RECOVERING"
                  ? "bg-amber-500/15 text-amber-300 border-amber-500/40"
                  : camStatus === "ERROR"
                  ? "bg-red-500/15 text-red-300 border-red-500/40"
                  : "bg-zinc-800 text-zinc-400 border-zinc-700"
              }`}
            >
              {camStatus}
            </span>
          </div>

          <div className="flex gap-2">
            <select
              value={selectedCam}
              onChange={(e) => setSelectedCam(Number(e.target.value))}
              className="flex-1 bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-violet-500"
            >
              {cameras.length === 0 ? (
                <option value={0}>Camera 0 (Default / Probe)</option>
              ) : (
                cameras.map((cam) => (
                  <option key={cam.index} value={cam.index}>
                    {cam.name} ({cam.width}×{cam.height})
                  </option>
                ))
              )}
            </select>
            <button
              onClick={() => sendCommand("LIST_CAMERAS")}
              disabled={!connected}
              title="Refresh webcam list"
              className="p-2 rounded-xl bg-[#171722] border border-[#2b2b3f] text-zinc-300 hover:text-white hover:border-violet-500/50 transition"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <button
              onClick={() => sendCommand("START_CAMERA", { camera_index: selectedCam })}
              disabled={!connected}
              className="inline-flex items-center justify-center gap-2 py-2.5 rounded-xl text-xs font-semibold bg-violet-600 hover:bg-violet-500 text-white transition disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              {isCameraRunning ? "Restart Camera" : "Start Camera"}
            </button>
            <button
              onClick={() => sendCommand("STOP_CAMERA")}
              disabled={!connected || !isCameraRunning}
              className="inline-flex items-center justify-center gap-2 py-2.5 rounded-xl text-xs font-semibold bg-[#1a1a27] hover:bg-[#232336] text-zinc-200 border border-[#2c2c42] transition disabled:opacity-40"
            >
              <CameraOff className="w-3.5 h-3.5" />
              Stop Camera
            </button>
          </div>

          {state?.camera?.error && (
            <div className="text-xs text-red-300 bg-red-950/40 border border-red-500/30 rounded-xl p-2.5 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{state.camera.error}</span>
            </div>
          )}
        </div>

        {/* Virtual Camera Output Control */}
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-4 space-y-3.5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Radio className="w-4 h-4 text-sky-400" />
              Virtual Camera Output
            </h3>
            <span
              className={`text-[11px] font-mono px-2 py-0.5 rounded-full border ${
                vcam?.connected
                  ? vcam.is_real_device
                    ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/40"
                    : "bg-amber-500/15 text-amber-300 border-amber-500/40"
                  : "bg-zinc-800 text-zinc-400 border-zinc-700"
              }`}
            >
              {vcam?.connected ? (vcam.is_real_device ? "CONNECTED" : "DIAGNOSTIC") : "OFFLINE"}
            </span>
          </div>

          <select
            value={selectedVcamBackend}
            onChange={(e) => setSelectedVcamBackend(e.target.value)}
            className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-violet-500"
          >
            <option value="auto">Auto (Unity Capture Native / OBS Virtual Camera)</option>
            <option value="unitycapture_native">Unity Capture (Pure-Python ctypes — Smart App Control Safe)</option>
            <option value="obs">OBS Virtual Camera (pyvirtualcam)</option>
            <option value="unitycapture">Unity Capture (pyvirtualcam)</option>
            <option value="diagnostic">Diagnostic Sink (Internal Pipeline Test)</option>
          </select>

          <div className="grid grid-cols-2 gap-2.5">
            <button
              onClick={() => sendCommand("CONNECT_VCAM", { backend: selectedVcamBackend })}
              disabled={!connected}
              className="py-2.5 rounded-xl text-xs font-semibold bg-sky-600 hover:bg-sky-500 text-white transition disabled:opacity-50"
            >
              Connect Output
            </button>
            <button
              onClick={() => sendCommand("DISCONNECT_VCAM")}
              disabled={!connected || !vcam?.connected}
              className="py-2.5 rounded-xl text-xs font-semibold bg-[#1a1a27] hover:bg-[#232336] text-zinc-200 border border-[#2c2c42] transition disabled:opacity-40"
            >
              Disconnect
            </button>
          </div>

          {vcam?.connected && (
            <div className="text-xs text-zinc-400 flex items-center justify-between font-mono bg-[#0c0c12] px-3 py-2 rounded-xl border border-[#1f1f2e]">
              <span>{vcam.device_name}</span>
              <span>{vcam.frames_sent} frames</span>
            </div>
          )}

          {vcam?.error && (
            <div className="text-xs text-amber-200 bg-amber-950/30 border border-amber-500/30 rounded-xl p-2.5 flex items-start gap-2">
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
              <span>{vcam.error}</span>
            </div>
          )}
        </div>

        {/* Live Detection & Reaction Status */}
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-4 space-y-3">
          <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
            <Activity className="w-4 h-4 text-violet-400" />
            Live Detection Telemetry
          </h3>

          <div className="grid grid-cols-2 gap-2.5 text-xs">
            <div className="bg-[#171722] rounded-xl p-2.5 border border-[#232334]">
              <div className="text-zinc-500 mb-0.5">Face Detected</div>
              <div className={`font-semibold ${detection?.face_detected ? "text-emerald-400" : "text-zinc-400"}`}>
                {detection?.face_detected ? "YES (Tracked)" : "NO FACE"}
              </div>
            </div>
            <div className="bg-[#171722] rounded-xl p-2.5 border border-[#232334]">
              <div className="text-zinc-500 mb-0.5">Top Expression</div>
              <div className="font-semibold text-violet-300">
                {detection?.top_expression
                  ? `${detection.top_expression} (${Math.round((detection.top_score || 0) * 100)}%)`
                  : "Neutral"}
              </div>
            </div>
            <div className="bg-[#171722] rounded-xl p-2.5 border border-[#232334]">
              <div className="text-zinc-500 mb-0.5">Engine State</div>
              <div className="font-mono text-zinc-200">{reaction?.state || "OFFLINE"}</div>
            </div>
            <div className="bg-[#171722] rounded-xl p-2.5 border border-[#232334]">
              <div className="text-zinc-500 mb-0.5">Inference Time</div>
              <div className="font-mono text-sky-300">
                {detection?.inference_ms ? `${detection.inference_ms.toFixed(1)} ms` : "—"}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
