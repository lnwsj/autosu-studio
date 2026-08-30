// ClipForge desktop shell (Tauri 2)
// - Spawns the FastAPI sidecar (clipforge-backend) bundled in resources
// - Discovers a free port starting at 55601
// - Opens a single WebView2 window pointing at the backend URL
// - Forwards IPC commands from JS (open-explorer, etc.)
// - Tears down backend child process on window close
//
// IMPORTANT: this binary does NOT import or touch any files from the parent
// autosu-studio project. Backend is fully self-contained in ../../backend/.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Manager, State};

mod port;

const DEFAULT_PORT: u16 = 55601;
const PORT_TRIES: u16 = 100;
const HEALTH_TIMEOUT_SECS: u64 = 15;

struct BackendProcess(Mutex<Option<Child>>);

#[derive(Serialize)]
struct BackendInfo {
    url: String,
    port: u16,
}

fn sidecar_exe_name() -> &'static str {
    if cfg!(target_os = "windows") {
        "clipforge-backend-x86_64-pc-windows-msvc.exe"
    } else if cfg!(target_os = "macos") {
        "clipforge-backend-x86_64-apple-darwin"
    } else {
        "clipforge-backend-x86_64-unknown-linux-gnu"
    }
}

fn resolve_sidecar_path(app: &AppHandle) -> Option<PathBuf> {
    // 1. Bundled externalBin (production)
    if let Ok(resource_dir) = app.path().resource_dir() {
        let candidates = [
            resource_dir.join(sidecar_exe_name()),
            resource_dir.join("binaries").join(sidecar_exe_name()),
            resource_dir.join(sidecar_exe_name().replace(".exe", "")),
        ];
        for c in candidates.iter() {
            if c.exists() {
                return Some(c.clone());
            }
        }
    }
    // 2. Local dev: src-tauri/binaries/
    if let Ok(cwd) = std::env::current_dir() {
        let local = cwd.join("binaries").join(sidecar_exe_name());
        if local.exists() {
            return Some(local);
        }
        // Walk up to find src-tauri/binaries
        for ancestor in cwd.ancestors().take(4) {
            let cand = ancestor.join("src-tauri").join("binaries").join(sidecar_exe_name());
            if cand.exists() {
                return Some(cand);
            }
        }
    }
    // 3. CLIPFORGE_BACKEND_BIN env override
    if let Ok(p) = std::env::var("CLIPFORGE_BACKEND_BIN") {
        let path = PathBuf::from(p);
        if path.exists() {
            return Some(path);
        }
    }
    None
}

fn spawn_sidecar(app: &AppHandle, port: u16) -> std::io::Result<Child> {
    let path = resolve_sidecar_path(app).ok_or_else(|| {
        std::io::Error::new(
            std::io::ErrorKind::NotFound,
            format!("sidecar binary not found: {}", sidecar_exe_name()),
        )
    })?;

    Command::new(path)
        .arg("--port")
        .arg(port.to_string())
        .arg("--host")
        .arg("127.0.0.1")
        .arg("--log-level")
        .arg("INFO")
        .env("CLIPFORGE_PORT", port.to_string())
        .env("CLIPFORGE_HOST", "127.0.0.1")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
}

#[tauri::command]
fn backend_info(state: State<'_, BackendProcess>, info: State<'_, BackendInfo>) -> BackendInfo {
    let _ = state.0.lock();
    BackendInfo {
        url: info.url.clone(),
        port: info.port,
    }
}

#[tauri::command]
fn open_in_explorer(path: String) -> Result<(), String> {
    let p = PathBuf::from(&path);
    if !p.exists() {
        return Err(format!("path does not exist: {}", path));
    }
    open_path_native(&p).map_err(|e| e.to_string())
}

#[cfg(target_os = "windows")]
fn open_path_native(p: &PathBuf) -> std::io::Result<()> {
    Command::new("explorer").arg(p).spawn().map(|_| ()).map_err(|e| e)
}

#[cfg(target_os = "macos")]
fn open_path_native(p: &PathBuf) -> std::io::Result<()> {
    Command::new("open").arg(p).spawn().map(|_| ()).map_err(|e| e)
}

#[cfg(target_os = "linux")]
fn open_path_native(p: &PathBuf) -> std::io::Result<()> {
    Command::new("xdg-open").arg(p).spawn().map(|_| ()).map_err(|e| e)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .manage(BackendProcess(Mutex::new(None)))
        .setup(|app| {
            let port = port::find_free_port(DEFAULT_PORT, PORT_TRIES).unwrap_or(DEFAULT_PORT);
            let url = format!("http://127.0.0.1:{}", port);

            match spawn_sidecar(app.handle(), port) {
                Ok(child) => {
                    let state: State<BackendProcess> = app.state();
                    if let Ok(mut guard) = state.0.lock() {
                        *guard = Some(child);
                    }
                    // Forward stderr to a log file for diagnostics
                    eprintln!("[clipforge] sidecar spawned on port {}", port);
                }
                Err(e) => {
                    eprintln!("[clipforge] failed to spawn sidecar: {}", e);
                }
            }

            // Wait for backend ready
            let health_url = format!("{}/healthz", url);
            let ready = port::wait_health(&health_url, HEALTH_TIMEOUT_SECS);
            if !ready {
                eprintln!("[clipforge] backend did not become ready in {}s", HEALTH_TIMEOUT_SECS);
            }

            app.manage(BackendInfo { url: url.clone(), port });

            // Show + load main window
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.eval(&format!("window.location.replace('{}')", url));
                let _ = window.show();
                let _ = window.set_focus();
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                let state: State<BackendProcess> = window.state();
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
                // Give the OS a tick to release the port, then exit.
                std::thread::sleep(Duration::from_millis(120));
            }
        })
        .invoke_handler(tauri::generate_handler![backend_info, open_in_explorer])
        .run(tauri::generate_context!())
        .expect("error while running clipforge desktop");
}
