export interface CameraDevice {
  index: number;
  name: string;
  width: number;
  height: number;
  available: boolean;
}

export interface CameraStatus {
  status: "DISCONNECTED" | "CONNECTING" | "CONNECTED" | "RECOVERING" | "ERROR";
  camera_index: number;
  width: number;
  height: number;
  fps: number;
  error: string | null;
}

export interface VirtualCameraStatus {
  connected: boolean;
  backend_name: string;
  device_name: string;
  width: number;
  height: number;
  fps: number;
  is_real_device: boolean;
  frames_sent: number;
  error: string | null;
}

export interface ActiveReaction {
  meme_id: string;
  meme_name: string;
  file_path: string;
  source: "MANUAL" | "AUTOMATIC";
  expression_name: string | null;
  duration_ms: number;
  remaining_ms: number;
}

export interface ReactionSnapshot {
  state: "LIVE_CAMERA" | "REACTION_ACTIVE" | "PAUSED" | "RECOVERING" | "ERROR";
  auto_detection_enabled: boolean;
  active_reaction: ActiveReaction | null;
  cooldowns_ms: Record<string, number>;
  error: string | null;
}

export interface DetectionState {
  face_detected: boolean;
  model_ready: boolean;
  model_error: string | null;
  blendshapes: Record<string, number>;
  scores: Record<string, number>;
  top_expression: string | null;
  top_score: number;
  head_yaw_deg: number;
  inference_ms: number;
  persistence_progress: Record<string, number>;
  neutral_calibrated?: boolean;
}

export interface MemeTrigger {
  id: string;
  meme_id: string;
  expression_id: string;
  expression_name: string;
  duration_ms: number;
  cooldown_ms: number;
  priority: number;
}

export interface HotkeyBinding {
  id: string;
  key_combination: string;
  action: string;
  meme_id: string | null;
  meme_name?: string | null;
  enabled: boolean;
}

export interface MemeItem {
  id: string;
  name: string;
  file_path: string;
  mime_type: string;
  enabled: boolean;
  created_at: string;
  triggers: MemeTrigger[];
  hotkeys: HotkeyBinding[];
}

export interface ExpressionConfigItem {
  id: string;
  name: string;
  enabled: boolean;
  threshold: number;
  persistence_ms: number;
  release_threshold: number;
  triggers: Array<{
    id: string;
    meme_id: string;
    meme_name: string;
    file_path: string;
    meme_enabled: boolean;
    duration_ms: number;
    cooldown_ms: number;
    priority: number;
  }>;
}

export interface ReactionHistoryItem {
  id: string;
  meme_id: string | null;
  meme_name: string | null;
  trigger_source: string;
  expression_name: string | null;
  created_at: string;
}

export interface EngineFullState {
  engine_version: string;
  camera: CameraStatus;
  virtual_camera: VirtualCameraStatus;
  reaction: ReactionSnapshot;
  detection: DetectionState;
  output_fps: number;
  output_source: string;
  diagnostic_mode: boolean;
  memes: MemeItem[];
  expressions: ExpressionConfigItem[];
  hotkeys: HotkeyBinding[];
  settings: Record<string, string>;
  recent_reactions: ReactionHistoryItem[];
}

export interface EngineConnectionConfig {
  wsUrl: string;
  previewBaseUrl: string;
  token: string;
}
