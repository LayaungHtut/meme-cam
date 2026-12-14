import React, { useState } from "react";
import { Keyboard, Lock, RefreshCw, Settings as SettingsIcon, Stethoscope } from "lucide-react";
import type { EngineFullState } from "../types/ipc";

interface SettingsViewProps {
  connected: boolean;
  state: EngineFullState | null;
  diagnostics: Record<string, unknown> | null;
  sendCommand: (type: string, payload?: Record<string, unknown>) => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({
  connected,
  state,
  diagnostics,
  sendCommand,
}) => {
  const settings = state?.settings || {};
  const hotkeys = state?.hotkeys || [];
  const [editingHotkeyId, setEditingHotkeyId] = useState<string | null>(null);
  const [hotkeyDraft, setHotkeyDraft] = useState<string>("");

  const resolution = `${settings.output_width || "1280"}x${settings.output_height || "720"}`;

  const handleResolutionChange = (val: string) => {
    const [w, h] = val.split("x").map(Number);
    if (w && h) {
      sendCommand("UPDATE_SETTINGS", { output_width: w, output_height: h });
    }
  };

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
      {/* Left: Video, Reaction & Detection Settings */}
      <div className="xl:col-span-7 space-y-5">
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-5 space-y-4">
          <h2 className="text-base font-semibold text-zinc-100 flex items-center gap-2">
            <SettingsIcon className="w-4 h-4 text-violet-400" />
            Video & Reaction Settings
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <label className="space-y-1.5">
              <span className="text-zinc-400">Output Resolution (16:9)</span>
              <select
                value={resolution}
                onChange={(e) => handleResolutionChange(e.target.value)}
                disabled={!connected}
                className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2.5 text-zinc-100"
              >
                <option value="1280x720">1280 × 720 (HD Recommended)</option>
                <option value="1920x1080">1920 × 1080 (Full HD)</option>
                <option value="960x540">960 × 540 (Low CPU)</option>
                <option value="640x360">640 × 360 (Ultra Low CPU)</option>
              </select>
            </label>

            <label className="space-y-1.5">
              <span className="text-zinc-400">Target Output FPS</span>
              <select
                value={settings.output_fps || "30"}
                onChange={(e) =>
                  sendCommand("UPDATE_SETTINGS", { output_fps: Number(e.target.value) })
                }
                disabled={!connected}
                className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2.5 text-zinc-100"
              >
                <option value="30">30 FPS (Recommended)</option>
                <option value="24">24 FPS</option>
                <option value="20">20 FPS</option>
                <option value="15">15 FPS (Low CPU)</option>
              </select>
            </label>

            <label className="space-y-1.5">
              <span className="text-zinc-400">Default Meme Duration (ms)</span>
              <input
                type="number"
                min={1000}
                max={10000}
                step={250}
                value={settings.default_duration_ms || "3000"}
                onChange={(e) =>
                  sendCommand("UPDATE_SETTINGS", {
                    default_duration_ms: Number(e.target.value),
                  })
                }
                disabled={!connected}
                className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2.5 text-zinc-100"
              />
            </label>

            <label className="space-y-1.5">
              <span className="text-zinc-400">Default Cooldown (ms)</span>
              <input
                type="number"
                min={0}
                max={30000}
                step={500}
                value={settings.default_cooldown_ms || "5000"}
                onChange={(e) =>
                  sendCommand("UPDATE_SETTINGS", {
                    default_cooldown_ms: Number(e.target.value),
                  })
                }
                disabled={!connected}
                className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2.5 text-zinc-100"
              />
            </label>

            <label className="space-y-1.5">
              <span className="text-zinc-400">Meme Display Mode</span>
              <select
                value={settings.meme_display_mode || "face"}
                onChange={(e) =>
                  sendCommand("UPDATE_SETTINGS", { meme_display_mode: e.target.value })
                }
                disabled={!connected}
                className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2.5 text-zinc-100"
              >
                <option value="face">In Front of Face (Tracked + Fade)</option>
                <option value="overlay">Corner Overlay (PiP Card)</option>
                <option value="fullscreen">Full Screen Replace</option>
              </select>
            </label>

            <label className="space-y-1.5">
              <span className="text-zinc-400">Overlay Corner</span>
              <select
                value={settings.overlay_position || "top-right"}
                onChange={(e) =>
                  sendCommand("UPDATE_SETTINGS", { overlay_position: e.target.value })
                }
                disabled={!connected || (settings.meme_display_mode || "face") !== "overlay"}
                className="w-full bg-[#171722] border border-[#2b2b3f] rounded-xl px-3 py-2.5 text-zinc-100 disabled:opacity-50"
              >
                <option value="top-right">Top Right</option>
                <option value="bottom-right">Bottom Right</option>
                <option value="top-left">Top Left</option>
                <option value="bottom-left">Bottom Left</option>
              </select>
            </label>
          </div>

          {(settings.meme_display_mode || "face") !== "fullscreen" && (
            <label className="block space-y-1.5 text-xs pt-2">
              <div className="flex justify-between text-zinc-400">
                <span>Overlay Card Size</span>
                <span className="font-mono text-violet-300">
                  {Math.round(Number(settings.overlay_size || 0.32) * 100)}%
                </span>
              </div>
              <input
                type="range"
                min={0.2}
                max={0.5}
                step={0.02}
                value={Number(settings.overlay_size || 0.32)}
                onChange={(e) =>
                  sendCommand("UPDATE_SETTINGS", {
                    overlay_size: Number(e.target.value),
                  })
                }
                disabled={!connected}
                className="w-full accent-violet-500"
              />
            </label>
          )}

          <label className="block space-y-1.5 text-xs pt-2">
            <div className="flex justify-between text-zinc-400">
              <span>Global Expression Sensitivity Multiplier</span>
              <span className="font-mono text-violet-300">
                {Number(settings.expression_sensitivity || 1.0).toFixed(2)}×
              </span>
            </div>
            <input
              type="range"
              min={0.6}
              max={1.4}
              step={0.05}
              value={Number(settings.expression_sensitivity || 1.0)}
              onChange={(e) =>
                sendCommand("UPDATE_SETTINGS", {
                  expression_sensitivity: Number(e.target.value),
                })
              }
              className="w-full accent-violet-500"
            />
          </label>
        </div>

        {/* Global Keyboard Shortcuts */}
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-5 space-y-3">
          <h2 className="text-base font-semibold text-zinc-100 flex items-center gap-2">
            <Keyboard className="w-4 h-4 text-sky-400" />
            Global Keyboard Shortcuts
          </h2>
          <p className="text-xs text-zinc-400">
            Shortcuts remain active while Google Meet, Zoom, or Discord is focused and unregister automatically when MemeCam exits.
          </p>

          <div className="divide-y divide-[#1f1f2f] border border-[#232334] rounded-xl overflow-hidden text-xs">
            {hotkeys.map((hk) => (
              <div
                key={hk.id}
                className="flex items-center justify-between gap-3 px-3.5 py-2.5 bg-[#14141e]"
              >
                <div>
                  <div className="font-medium text-zinc-200">{hk.action}</div>
                  {hk.meme_name && (
                    <div className="text-[11px] text-violet-300">Meme: {hk.meme_name}</div>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  {editingHotkeyId === hk.id ? (
                    <>
                      <input
                        value={hotkeyDraft}
                        onChange={(e) => setHotkeyDraft(e.target.value)}
                        placeholder="e.g. Alt+5"
                        className="w-28 bg-[#0c0c12] border border-violet-500 rounded-lg px-2 py-1 text-xs font-mono text-white"
                      />
                      <button
                        onClick={() => {
                          sendCommand("UPDATE_HOTKEY", {
                            hotkey_id: hk.id,
                            key_combination: hotkeyDraft,
                          });
                          setEditingHotkeyId(null);
                        }}
                        className="px-2.5 py-1 rounded-lg bg-violet-600 text-white text-[11px] font-semibold"
                      >
                        Save
                      </button>
                    </>
                  ) : (
                    <button
                      onClick={() => {
                        setEditingHotkeyId(hk.id);
                        setHotkeyDraft(hk.key_combination);
                      }}
                      className="px-2.5 py-1 rounded-lg bg-[#0d0d14] border border-[#2d2d44] font-mono text-violet-300 hover:border-violet-400"
                    >
                      {hk.key_combination}
                    </button>
                  )}

                  <input
                    type="checkbox"
                    checked={hk.enabled}
                    onChange={(e) =>
                      sendCommand("UPDATE_HOTKEY", {
                        hotkey_id: hk.id,
                        enabled: e.target.checked,
                      })
                    }
                    className="accent-violet-500"
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Right: Privacy Guarantee + Diagnostics */}
      <div className="xl:col-span-5 space-y-5">
        <div className="bg-[#111118] border border-emerald-500/25 rounded-2xl p-5 space-y-2.5">
          <h3 className="text-sm font-semibold text-emerald-300 flex items-center gap-2">
            <Lock className="w-4 h-4" />
            100% Local Privacy Architecture
          </h3>
          <ul className="text-xs text-zinc-300 space-y-1.5 list-disc list-inside">
            <li>Zero cloud AI APIs, accounts, or video uploads.</li>
            <li>Webcam footage and facial landmarks stay strictly in local RAM.</li>
            <li>Local IPC is bound to 127.0.0.1 with per-session bearer token authentication.</li>
            <li>No hidden recording; clear status badges show exact active output source.</li>
          </ul>
        </div>

        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Stethoscope className="w-4 h-4 text-sky-400" />
              System & Driver Diagnostics
            </h3>
            <div className="flex gap-2">
              <button
                onClick={() => {
                  sendCommand("GET_DIAGNOSTICS");
                  sendCommand("DISCOVER_VCAMS");
                }}
                disabled={!connected}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#1a1a28] border border-[#2d2d44] text-xs text-zinc-200 hover:border-violet-500"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Run Check
              </button>
            </div>
          </div>

          <pre className="text-[11px] font-mono text-zinc-300 bg-[#0b0b11] border border-[#222233] rounded-xl p-3.5 overflow-x-auto max-h-[380px]">
            {diagnostics
              ? JSON.stringify(diagnostics, null, 2)
              : 'Click "Run Check" to inspect virtual camera drivers (OBS / Unity Capture), MediaPipe model status, and SQLite paths.'}
          </pre>
        </div>
      </div>
    </div>
  );
};
