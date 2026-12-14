use serde::Serialize;
use std::sync::Mutex;
use tauri::{Manager, State};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;
use uuid::Uuid;

#[derive(Clone, Serialize)]
pub struct EngineConnectionInfo {
    pub ws_url: String,
    pub preview_base_url: String,
    pub token: String,
}

struct EngineState {
    connection: EngineConnectionInfo,
    child: Mutex<Option<CommandChild>>,
}

#[tauri::command]
fn get_engine_connection(state: State<'_, EngineState>) -> EngineConnectionInfo {
    state.connection.clone()
}

pub fn run() {
    let token = Uuid::new_v4().to_string();
    let ipc_port = 8765u16;
    let preview_port = 8766u16;

    let connection = EngineConnectionInfo {
        ws_url: format!("ws://127.0.0.1:{}", ipc_port),
        preview_base_url: format!("http://127.0.0.1:{}", preview_port),
        token: token.clone(),
    };

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(EngineState {
            connection,
            child: Mutex::new(None),
        })
        .setup(move |app| {
            let sidecar = app.shell().sidecar("memecam-engine");
            if let Ok(cmd) = sidecar {
                let spawn_res = cmd
                    .args([
                        "--host",
                        "127.0.0.1",
                        "--ipc-port",
                        &ipc_port.to_string(),
                        "--preview-port",
                        &preview_port.to_string(),
                        "--token",
                        &token,
                    ])
                    .spawn();
                if let Ok((_rx, child)) = spawn_res {
                    let state = app.state::<EngineState>();
                    if let Ok(mut guard) = state.child.lock() {
                        *guard = Some(child);
                    }
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                let state = window.state::<EngineState>();
                if let Ok(mut guard) = state.child.lock() {
                    if let Some(child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![get_engine_connection])
        .run(tauri::generate_context!())
        .expect("error while running MemeCam desktop application");
}
