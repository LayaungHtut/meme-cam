import React, { useState } from "react";
import {
  AlertCircle,
  Clapperboard,
  Images,
  Settings,
  Sliders,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { useMemeCamEngine } from "./hooks/useMemeCamEngine";
import { StudioView } from "./components/StudioView";
import { MemeLibraryView } from "./components/MemeLibraryView";
import { ExpressionLabView } from "./components/ExpressionLabView";
import { SettingsView } from "./components/SettingsView";

type TabId = "studio" | "library" | "lab" | "settings";

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>("studio");
  const {
    connected,
    engineState,
    cameras,
    diagnostics,
    lastError,
    clearError,
    captureFps,
    previewStreamUrl,
    getMemeImageUrl,
    sendCommand,
  } = useMemeCamEngine();

  const navItems: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    { id: "studio", label: "Studio", icon: <Clapperboard className="w-4 h-4" /> },
    { id: "library", label: "Meme Library", icon: <Images className="w-4 h-4" /> },
    { id: "lab", label: "Expression Lab", icon: <Sliders className="w-4 h-4" /> },
    { id: "settings", label: "Settings", icon: <Settings className="w-4 h-4" /> },
  ];

  return (
    <div className="min-h-screen bg-[#09090d] text-zinc-100 flex flex-col">
      {/* Top Studio Header */}
      <header className="h-14 border-b border-[#1f1f2f] bg-[#0d0d14]/95 backdrop-blur px-5 flex items-center justify-between sticky top-0 z-20">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-violet-600 to-sky-500 flex items-center justify-center font-black text-sm text-white shadow-lg shadow-violet-900/40">
            M
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white leading-none">MemeCam</div>
            <div className="text-[11px] text-zinc-400">Your face. Your memes. Your meetings.</div>
          </div>
        </div>

        {/* Primary Navigation */}
        <nav className="flex items-center gap-1 bg-[#14141f] p-1 rounded-xl border border-[#242436]">
          {navItems.map((item) => (
            <button
              key={item.id}
              onClick={() => setActiveTab(item.id)}
              className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition ${
                activeTab === item.id
                  ? "bg-violet-600 text-white shadow-sm"
                  : "text-zinc-400 hover:text-zinc-100 hover:bg-white/5"
              }`}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </nav>

        {/* Engine Connection Indicator */}
        <div
          className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-mono border ${
            connected
              ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
              : "bg-red-500/10 text-red-300 border-red-500/30"
          }`}
        >
          {connected ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
          {connected ? "ENGINE READY" : "ENGINE OFFLINE"}
        </div>
      </header>

      {/* Global Error Toast Banner */}
      {lastError && (
        <div className="mx-5 mt-4 px-4 py-2.5 rounded-xl bg-red-950/60 border border-red-500/40 text-red-200 text-xs flex items-center justify-between gap-3">
          <span className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-red-400" />
            {lastError}
          </span>
          <button onClick={clearError} className="text-red-300 hover:text-white">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Main Content */}
      <main className="flex-1 p-5 max-w-[1600px] w-full mx-auto">
        {activeTab === "studio" && (
          <StudioView
            connected={connected}
            state={engineState}
            cameras={cameras}
            captureFps={captureFps}
            previewStreamUrl={previewStreamUrl}
            getMemeImageUrl={getMemeImageUrl}
            sendCommand={sendCommand}
          />
        )}
        {activeTab === "library" && (
          <MemeLibraryView
            connected={connected}
            state={engineState}
            getMemeImageUrl={getMemeImageUrl}
            sendCommand={sendCommand}
          />
        )}
        {activeTab === "lab" && (
          <ExpressionLabView
            connected={connected}
            state={engineState}
            previewStreamUrl={previewStreamUrl}
            sendCommand={sendCommand}
          />
        )}
        {activeTab === "settings" && (
          <SettingsView
            connected={connected}
            state={engineState}
            diagnostics={diagnostics}
            sendCommand={sendCommand}
          />
        )}
      </main>
    </div>
  );
}
