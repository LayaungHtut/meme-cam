import React from "react";
import { Download, Info, ScanFace, Sliders } from "lucide-react";
import type { EngineFullState } from "../types/ipc";

interface ExpressionLabViewProps {
  connected: boolean;
  state: EngineFullState | null;
  previewStreamUrl: string | null;
  sendCommand: (type: string, payload?: Record<string, unknown>) => void;
}

const KEY_BLENDSHAPES = [
  "eyeWideLeft",
  "eyeWideRight",
  "jawOpen",
  "browInnerUp",
  "browOuterUpLeft",
  "browOuterUpRight",
  "mouthSmileLeft",
  "mouthSmileRight",
  "mouthFrownLeft",
  "mouthFrownRight",
  "browDownLeft",
  "browDownRight",
  "eyeSquintLeft",
  "eyeSquintRight",
];

export const ExpressionLabView: React.FC<ExpressionLabViewProps> = ({
  connected,
  state,
  previewStreamUrl,
  sendCommand,
}) => {
  const detection = state?.detection;
  const expressions = state?.expressions || [];
  const blendshapes = detection?.blendshapes || {};

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
      {/* Left: Calibration Controls */}
      <div className="xl:col-span-7 space-y-4">
        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-zinc-100 flex items-center gap-2">
              <Sliders className="w-5 h-5 text-violet-400" />
              Expression Lab & Calibration
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Tune activation thresholds, sustained hold times, and neutral-reset hysteresis.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {detection?.model_ready && (
              <>
                <button
                  onClick={() => sendCommand("CALIBRATE_NEUTRAL", { reset: false })}
                  disabled={!connected || !detection?.face_detected}
                  title="Look at the camera with a relaxed neutral face and click to zero out resting offsets"
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition disabled:opacity-45"
                >
                  <ScanFace className="w-4 h-4" />
                  {detection?.neutral_calibrated ? "Recalibrate Neutral" : "Calibrate Neutral Face"}
                </button>
                {detection?.neutral_calibrated && (
                  <button
                    onClick={() => sendCommand("CALIBRATE_NEUTRAL", { reset: true })}
                    disabled={!connected}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-medium bg-[#1a1a28] hover:bg-[#232336] text-zinc-300 border border-[#2c2c42] transition disabled:opacity-45"
                  >
                    Reset Baseline
                  </button>
                )}
              </>
            )}

            {!detection?.model_ready && (
              <button
                onClick={() => sendCommand("DOWNLOAD_MODEL")}
                disabled={!connected}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-violet-600 hover:bg-violet-500 text-white transition"
              >
                <Download className="w-4 h-4" />
                Download Face Landmarker Model
              </button>
            )}
          </div>
        </div>

        <div className="bg-[#13131f] border border-sky-500/25 rounded-xl px-4 py-3 text-xs text-sky-200/90 flex items-start gap-2.5">
          <Info className="w-4 h-4 shrink-0 mt-0.5 text-sky-400" />
          <span>
            Expression scores are local geometric facial-action heuristics computed from MediaPipe
            Face Landmarker blendshapes — not psychological emotion recognition. All processing runs
            100% locally in RAM.
          </span>
        </div>

        {/* Expression Threshold Cards */}
        <div className="space-y-3">
          {expressions.map((expr) => {
            const liveScore = detection?.scores?.[expr.name] ?? 0;
            const holdPct = (detection?.persistence_progress?.[expr.name] ?? 0) * 100;
            const cooldownMs = state?.reaction?.cooldowns_ms?.[expr.name] ?? 0;

            return (
              <div
                key={expr.id}
                className="bg-[#111118] border border-[#252536] rounded-2xl p-4 space-y-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-3">
                    <label className="inline-flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={expr.enabled}
                        onChange={(e) =>
                          sendCommand("UPDATE_EXPRESSION", {
                            expression_id: expr.id,
                            enabled: e.target.checked,
                          })
                        }
                        className="accent-violet-500"
                      />
                      <span className="text-sm font-semibold text-zinc-100">{expr.name}</span>
                    </label>
                    <span className="text-[11px] text-zinc-400">
                      {expr.triggers.length} mapped meme{expr.triggers.length === 1 ? "" : "s"}
                    </span>
                    {cooldownMs > 0 && (
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                        Cooldown {(cooldownMs / 1000).toFixed(1)}s
                      </span>
                    )}
                  </div>
                  <span className="font-mono text-xs text-violet-300">
                    Score: {Math.round(liveScore * 100)}%
                  </span>
                </div>

                {/* Live Score Bar with Threshold Marker */}
                <div className="relative h-3 bg-[#1b1b29] rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all duration-100 ${
                      liveScore >= expr.threshold
                        ? "bg-gradient-to-r from-violet-500 to-sky-400"
                        : "bg-violet-500/50"
                    }`}
                    style={{ width: `${Math.min(100, liveScore * 100)}%` }}
                  />
                  <div
                    className="absolute top-0 bottom-0 w-0.5 bg-white shadow"
                    style={{ left: `${expr.threshold * 100}%` }}
                    title={`Threshold: ${Math.round(expr.threshold * 100)}%`}
                  />
                </div>

                {holdPct > 0 && (
                  <div className="h-1 bg-zinc-800 rounded-full overflow-hidden">
                    <div className="h-full bg-emerald-400" style={{ width: `${holdPct}%` }} />
                  </div>
                )}

                {/* Sliders */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs pt-1">
                  <label className="space-y-1">
                    <div className="flex justify-between text-zinc-400">
                      <span>Threshold</span>
                      <span className="font-mono text-zinc-200">{Math.round(expr.threshold * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min={0.2}
                      max={0.9}
                      step={0.02}
                      value={expr.threshold}
                      onChange={(e) =>
                        sendCommand("UPDATE_EXPRESSION", {
                          expression_id: expr.id,
                          threshold: Number(e.target.value),
                        })
                      }
                      className="w-full accent-violet-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <div className="flex justify-between text-zinc-400">
                      <span>Hold Time</span>
                      <span className="font-mono text-zinc-200">{expr.persistence_ms} ms</span>
                    </div>
                    <input
                      type="range"
                      min={100}
                      max={1500}
                      step={50}
                      value={expr.persistence_ms}
                      onChange={(e) =>
                        sendCommand("UPDATE_EXPRESSION", {
                          expression_id: expr.id,
                          persistence_ms: Number(e.target.value),
                        })
                      }
                      className="w-full accent-violet-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <div className="flex justify-between text-zinc-400">
                      <span>Release Reset</span>
                      <span className="font-mono text-zinc-200">
                        {Math.round(expr.release_threshold * 100)}%
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0.1}
                      max={Math.max(0.15, expr.threshold - 0.05)}
                      step={0.02}
                      value={expr.release_threshold}
                      onChange={(e) =>
                        sendCommand("UPDATE_EXPRESSION", {
                          expression_id: expr.id,
                          release_threshold: Number(e.target.value),
                        })
                      }
                      className="w-full accent-sky-400"
                    />
                  </label>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Right: Live Mini-Preview + Blendshape Inspector */}
      <div className="xl:col-span-5 space-y-4">
        <div className="bg-[#111118] border border-[#252536] rounded-2xl overflow-hidden">
          <div className="px-4 py-3 border-b border-[#252536] flex items-center justify-between text-xs">
            <span className="font-semibold text-zinc-100 flex items-center gap-2">
              <ScanFace className="w-4 h-4 text-violet-400" />
              Live Calibration Preview
            </span>
            <span className="font-mono text-zinc-400">
              Yaw: {detection?.head_yaw_deg?.toFixed(1) ?? "0.0"}° · {detection?.inference_ms?.toFixed(1) ?? "0.0"} ms
            </span>
          </div>
          <div className="aspect-video bg-black">
            {connected && previewStreamUrl && (
              <img
                src={previewStreamUrl}
                alt="Calibration preview"
                className="w-full h-full object-contain"
              />
            )}
          </div>
        </div>

        <div className="bg-[#111118] border border-[#252536] rounded-2xl p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-100">Live Facial Blendshapes</h3>
            <span
              className={`text-[11px] font-mono ${
                detection?.face_detected ? "text-emerald-400" : "text-zinc-500"
              }`}
            >
              {detection?.face_detected ? "TRACKING" : "NO FACE"}
            </span>
          </div>

          <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
            {KEY_BLENDSHAPES.map((key) => {
              const val = blendshapes[key] ?? 0;
              return (
                <div key={key} className="space-y-1">
                  <div className="flex justify-between text-[11px] font-mono">
                    <span className="text-zinc-400">{key}</span>
                    <span className="text-zinc-200">{val.toFixed(2)}</span>
                  </div>
                  <div className="h-1.5 bg-[#1b1b29] rounded-full overflow-hidden">
                    <div
                      className="h-full bg-violet-500 transition-all duration-100"
                      style={{ width: `${Math.min(100, val * 100)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
