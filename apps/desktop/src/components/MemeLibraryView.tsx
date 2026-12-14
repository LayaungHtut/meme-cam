import React, { useRef, useState } from "react";
import { Check, ImagePlus, Play, Plus, Trash2, X } from "lucide-react";
import type { EngineFullState, MemeItem } from "../types/ipc";

interface MemeLibraryViewProps {
  connected: boolean;
  state: EngineFullState | null;
  getMemeImageUrl: (memeId: string) => string;
  sendCommand: (type: string, payload?: Record<string, unknown>) => void;
}

const ALLOWED_EXTS = [".png", ".jpg", ".jpeg", ".webp"];
const MAX_BYTES = 15 * 1024 * 1024;

export const MemeLibraryView: React.FC<MemeLibraryViewProps> = ({
  connected,
  state,
  getMemeImageUrl,
  sendCommand,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState<string>("");

  const [mappingMemeId, setMappingMemeId] = useState<string | null>(null);
  const [mapExpr, setMapExpr] = useState<string>("SURPRISE");
  const [mapDuration, setMapDuration] = useState<number>(3000);
  const [mapCooldown, setMapCooldown] = useState<number>(5000);

  const memes = state?.memes || [];
  const expressions = state?.expressions || [];
  const slotHotkeys = (state?.hotkeys || []).filter((h) => h.action.startsWith("MEME_SLOT_"));

  const handleFileChange = (files: FileList | null) => {
    setUploadError(null);
    if (!files || files.length === 0) return;
    const file = files[0];
    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!ALLOWED_EXTS.includes(ext)) {
      setUploadError(`Unsupported file type '${ext}'. Use PNG, JPG, JPEG, or WebP.`);
      return;
    }
    if (file.size > MAX_BYTES) {
      setUploadError("File exceeds maximum 15 MB limit.");
      return;
    }

    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = reader.result as string;
      const baseName = file.name.replace(/\.[^/.]+$/, "");
      sendCommand("IMPORT_MEME", {
        name: baseName,
        filename: file.name,
        data_base64: dataUrl,
      });
    };
    reader.readAsDataURL(file);
  };

  const startRename = (meme: MemeItem) => {
    setEditingId(meme.id);
    setEditingName(meme.name);
  };

  const commitRename = (memeId: string) => {
    if (editingName.trim()) {
      sendCommand("UPDATE_MEME", { meme_id: memeId, name: editingName.trim() });
    }
    setEditingId(null);
  };

  return (
    <div className="space-y-5">
      {/* Header + Import Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-[#111118] border border-[#252536] rounded-2xl p-5">
        <div>
          <h2 className="text-lg font-semibold text-zinc-100">Meme Library</h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Import local PNG, JPG, JPEG, or WebP images (max 15 MB). Stored 100% locally in your AppData folder.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <input
            ref={fileInputRef}
            type="file"
            accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
            className="hidden"
            onChange={(e) => {
              handleFileChange(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={!connected}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold bg-violet-600 hover:bg-violet-500 text-white transition disabled:opacity-50"
          >
            <ImagePlus className="w-4 h-4" />
            Import Meme Image
          </button>
        </div>
      </div>

      {uploadError && (
        <div className="text-xs text-red-300 bg-red-950/40 border border-red-500/30 rounded-xl px-4 py-3">
          {uploadError}
        </div>
      )}

      {/* Meme Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {memes.map((meme) => {
          const assignedSlot = slotHotkeys.find((h) => h.meme_id === meme.id);
          return (
            <div
              key={meme.id}
              className="bg-[#111118] border border-[#252536] rounded-2xl overflow-hidden flex flex-col"
            >
              <div className="relative aspect-video bg-black">
                <img
                  src={getMemeImageUrl(meme.id)}
                  alt={meme.name}
                  className={`w-full h-full object-contain transition ${
                    meme.enabled ? "opacity-100" : "opacity-40 grayscale"
                  }`}
                />
                <div className="absolute top-2.5 right-2.5 flex items-center gap-1.5">
                  <button
                    onClick={() => sendCommand("TRIGGER_MEME", { meme_id: meme.id })}
                    disabled={!connected}
                    title="Test trigger now"
                    className="p-1.5 rounded-lg bg-black/70 hover:bg-violet-600 text-white border border-white/10 transition"
                  >
                    <Play className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => sendCommand("DELETE_MEME", { meme_id: meme.id })}
                    disabled={!connected}
                    title="Delete meme"
                    className="p-1.5 rounded-lg bg-black/70 hover:bg-red-600 text-white border border-white/10 transition"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <div className="p-4 space-y-3 flex-1 flex flex-col justify-between">
                <div className="space-y-3">
                  {/* Title & Enable Switch */}
                  <div className="flex items-center justify-between gap-2">
                    {editingId === meme.id ? (
                      <div className="flex items-center gap-1.5 flex-1">
                        <input
                          value={editingName}
                          onChange={(e) => setEditingName(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && commitRename(meme.id)}
                          autoFocus
                          className="flex-1 bg-[#1a1a28] border border-violet-500 rounded-lg px-2 py-1 text-xs text-white focus:outline-none"
                        />
                        <button
                          onClick={() => commitRename(meme.id)}
                          className="p-1 text-emerald-400 hover:text-emerald-300"
                        >
                          <Check className="w-4 h-4" />
                        </button>
                        <button
                          onClick={() => setEditingId(null)}
                          className="p-1 text-zinc-400 hover:text-zinc-200"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                    ) : (
                      <button
                        onClick={() => startRename(meme)}
                        className="text-sm font-semibold text-zinc-100 hover:text-violet-300 truncate text-left"
                        title="Click to rename"
                      >
                        {meme.name}
                      </button>
                    )}

                    <label className="inline-flex items-center gap-1.5 text-xs text-zinc-400 cursor-pointer shrink-0">
                      <input
                        type="checkbox"
                        checked={meme.enabled}
                        onChange={(e) =>
                          sendCommand("UPDATE_MEME", {
                            meme_id: meme.id,
                            enabled: e.target.checked,
                          })
                        }
                        className="accent-violet-500"
                      />
                      Enabled
                    </label>
                  </div>

                  {/* Hotkey Slot Binding */}
                  <div className="flex items-center justify-between text-xs bg-[#171722] rounded-xl px-3 py-2 border border-[#242436]">
                    <span className="text-zinc-400">Manual Hotkey</span>
                    <select
                      value={assignedSlot?.id || ""}
                      onChange={(e) => {
                        const hkId = e.target.value;
                        if (assignedSlot && assignedSlot.id !== hkId) {
                          sendCommand("UPDATE_HOTKEY", {
                            hotkey_id: assignedSlot.id,
                            clear_meme: true,
                          });
                        }
                        if (hkId) {
                          sendCommand("UPDATE_HOTKEY", {
                            hotkey_id: hkId,
                            meme_id: meme.id,
                          });
                        }
                      }}
                      className="bg-[#0e0e16] border border-[#2c2c42] rounded-lg px-2 py-1 text-xs text-violet-300 focus:outline-none"
                    >
                      <option value="">None</option>
                      {slotHotkeys.map((hk) => (
                        <option key={hk.id} value={hk.id}>
                          {hk.key_combination} ({hk.action.replace("MEME_", "")})
                        </option>
                      ))}
                    </select>
                  </div>

                  {/* Mapped Expressions */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-zinc-400">Expression Triggers</span>
                      <button
                        onClick={() =>
                          setMappingMemeId(mappingMemeId === meme.id ? null : meme.id)
                        }
                        className="inline-flex items-center gap-1 text-violet-400 hover:text-violet-300"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        Assign
                      </button>
                    </div>

                    {meme.triggers.length === 0 ? (
                      <p className="text-[11px] text-zinc-500 italic">Manual-only (no auto expression)</p>
                    ) : (
                      <div className="space-y-1.5">
                        {meme.triggers.map((t) => (
                          <div
                            key={t.id}
                            className="flex items-center justify-between text-[11px] bg-[#181825] border border-[#2a2a3f] rounded-lg px-2.5 py-1.5"
                          >
                            <span className="font-semibold text-sky-300">{t.expression_name}</span>
                            <span className="text-zinc-400 font-mono">
                              {(t.duration_ms / 1000).toFixed(1)}s · CD {(t.cooldown_ms / 1000).toFixed(0)}s
                            </span>
                            <button
                              onClick={() =>
                                sendCommand("DELETE_TRIGGER", { trigger_id: t.id })
                              }
                              className="text-zinc-500 hover:text-red-400"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Inline Expression Assignment Form */}
                    {mappingMemeId === meme.id && (
                      <div className="p-2.5 rounded-xl bg-[#0e0e16] border border-violet-500/40 space-y-2 mt-2">
                        <select
                          value={mapExpr}
                          onChange={(e) => setMapExpr(e.target.value)}
                          className="w-full bg-[#171722] border border-[#2b2b3f] rounded-lg px-2 py-1.5 text-xs text-zinc-100"
                        >
                          {expressions.map((ex) => (
                            <option key={ex.id} value={ex.name}>
                              {ex.name}
                            </option>
                          ))}
                        </select>
                        <div className="grid grid-cols-2 gap-2 text-[11px]">
                          <label className="space-y-1 text-zinc-400">
                            <span>Duration (ms)</span>
                            <input
                              type="number"
                              min={1000}
                              max={10000}
                              step={250}
                              value={mapDuration}
                              onChange={(e) => setMapDuration(Number(e.target.value))}
                              className="w-full bg-[#171722] border border-[#2b2b3f] rounded-lg px-2 py-1 text-zinc-100"
                            />
                          </label>
                          <label className="space-y-1 text-zinc-400">
                            <span>Cooldown (ms)</span>
                            <input
                              type="number"
                              min={0}
                              max={30000}
                              step={500}
                              value={mapCooldown}
                              onChange={(e) => setMapCooldown(Number(e.target.value))}
                              className="w-full bg-[#171722] border border-[#2b2b3f] rounded-lg px-2 py-1 text-zinc-100"
                            />
                          </label>
                        </div>
                        <button
                          onClick={() => {
                            sendCommand("UPSERT_TRIGGER", {
                              meme_id: meme.id,
                              expression_id: mapExpr,
                              duration_ms: mapDuration,
                              cooldown_ms: mapCooldown,
                              priority: 1,
                            });
                            setMappingMemeId(null);
                          }}
                          className="w-full py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-xs font-semibold text-white"
                        >
                          Save Expression Trigger
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
