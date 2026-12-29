mod appearance;
mod shortcut;
mod sidecar;

use appearance::{load_tauri_icon, load_window_state, normalize_skin_id, save_window_state, WindowState};
use serde::Deserialize;
use shortcut::{get_shortcut_status, sync_desktop_shortcut, ShortcutStatus};
use sidecar::{resolve_runtime_paths, SidecarGuard};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, LogicalSize, Manager, PhysicalPosition, State, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};
use tauri_plugin_opener::OpenerExt;

const TRAY_ID: &str = "main-tray";

struct DesktopState {
    sidecar: Mutex<Option<SidecarGuard>>,
    api_base: String,
    data_dir: PathBuf,
    icons_dir: PathBuf,
    close_behavior: Mutex<String>,
    allow_exit: AtomicBool,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct AppearanceSyncPayload {
    skin_id: String,
    title: String,
    tooltip: Option<String>,
    custom_icon_path: Option<String>,
    sync_desktop_shortcut: Option<bool>,
    desktop_shortcut_name: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct ShortcutSyncPayload {
    skin_id: String,
    custom_icon_path: Option<String>,
    shortcut_name: String,
}

fn show_and_focus_main(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_focus();
    }
}

fn toggle_main_visibility(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let visible = win.is_visible().unwrap_or(false);
        let minimized = win.is_minimized().unwrap_or(false);
        if visible && !minimized {
            persist_window_geometry(app, &win);
            let _ = win.hide();
        } else {
            let _ = win.unminimize();
            let _ = win.show();
            let _ = win.set_focus();
        }
    }
}

fn persist_window_geometry(app: &AppHandle, win: &WebviewWindow) {
    if win.is_fullscreen().unwrap_or(false) {
        return;
    }
    let Some(state) = app.try_state::<DesktopState>() else {
        return;
    };
    let maximized = win.is_maximized().unwrap_or(false);
    let mut next = load_window_state(&state.data_dir);
    next.maximized = maximized;
    if !maximized {
        if let (Ok(size), Ok(scale)) = (win.inner_size(), win.scale_factor()) {
            let logical = size.to_logical::<f64>(scale);
            if logical.width >= 820.0 && logical.height >= 560.0 {
                next.width = logical.width;
                next.height = logical.height;
            }
        }
        if let Ok(pos) = win.outer_position() {
            next.x = Some(pos.x);
            next.y = Some(pos.y);
        }
    }
    save_window_state(&state.data_dir, &next);
}

fn graceful_exit(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        persist_window_geometry(app, &win);
    }
    if let Some(state) = app.try_state::<DesktopState>() {
        state.allow_exit.store(true, Ordering::SeqCst);
        if let Ok(mut guard) = state.sidecar.lock() {
            if let Some(mut s) = guard.take() {
                s.shutdown();
            }
        }
    }
    app.exit(0);
}

#[tauri::command]
fn get_api_base(state: State<'_, DesktopState>) -> String {
    state.api_base.clone()
}

#[tauri::command]
fn open_external_url(app: AppHandle, url: String) -> Result<(), String> {
    let trimmed = url.trim();
    if !trimmed.starts_with("http://") && !trimmed.starts_with("https://") {
        return Err("仅支持打开 http:// 或 https:// 链接".to_string());
    }
    app.opener()
        .open_url(trimmed, None::<&str>)
        .map_err(|e| format!("打开默认浏览器失败: {e}"))
}

#[tauri::command]
fn set_window_fullscreen(app: AppHandle, fullscreen: bool) -> Result<bool, String> {
    let Some(win) = app.get_webview_window("main") else {
        return Err("主窗口不存在".to_string());
    };
    win.set_fullscreen(fullscreen)
        .map_err(|e| format!("切换全屏失败: {e}"))?;
    Ok(win.is_fullscreen().unwrap_or(fullscreen))
}

#[tauri::command]
fn is_window_fullscreen(app: AppHandle) -> Result<bool, String> {
    let Some(win) = app.get_webview_window("main") else {
        return Ok(false);
    };
    Ok(win.is_fullscreen().unwrap_or(false))
}

#[tauri::command]
fn sync_desktop_appearance(
    app: AppHandle,
    state: State<'_, DesktopState>,
    payload: AppearanceSyncPayload,
) -> Result<(), String> {
    let skin_id = normalize_skin_id(&payload.skin_id);
    let custom_opt = payload.custom_icon_path.as_deref();
    let icon = load_tauri_icon(&state.icons_dir, &skin_id, custom_opt)?;

    if let Some(win) = app.get_webview_window("main") {
        let _ = win.set_title(&payload.title);
        let _ = win.set_icon(icon.clone());
    }

    if let Some(tray) = app.tray_by_id(TRAY_ID) {
        let _ = tray.set_icon(Some(icon));
        let tip = payload
            .tooltip
            .as_deref()
            .filter(|s| !s.trim().is_empty())
            .unwrap_or(&payload.title);
        let _ = tray.set_tooltip(Some(tip));
    }

    if payload.sync_desktop_shortcut.unwrap_or(true) {
        let shortcut_name = payload
            .desktop_shortcut_name
            .as_deref()
            .unwrap_or(shortcut::DEFAULT_SHORTCUT_NAME);
        let _ = sync_desktop_shortcut(
            &state.data_dir,
            &state.icons_dir,
            &skin_id,
            custom_opt,
            shortcut_name,
            false,
        );
    }

    Ok(())
}

#[tauri::command]
fn create_or_update_desktop_shortcut(
    state: State<'_, DesktopState>,
    payload: ShortcutSyncPayload,
) -> Result<ShortcutStatus, String> {
    let skin_id = normalize_skin_id(&payload.skin_id);
    sync_desktop_shortcut(
        &state.data_dir,
        &state.icons_dir,
        &skin_id,
        payload.custom_icon_path.as_deref(),
        &payload.shortcut_name,
        true,
    )
}

#[tauri::command]
fn get_desktop_shortcut_status(
    state: State<'_, DesktopState>,
    shortcut_name: String,
) -> ShortcutStatus {
    get_shortcut_status(&state.data_dir, &shortcut_name)
}

#[tauri::command]
fn set_close_behavior(state: State<'_, DesktopState>, behavior: String) -> Result<(), String> {
    let normalized = behavior.trim().to_ascii_lowercase();
    if !matches!(normalized.as_str(), "ask" | "tray" | "exit") {
        return Err("invalid close behavior".to_string());
    }
    if let Ok(mut guard) = state.close_behavior.lock() {
        *guard = normalized;
    }
    Ok(())
}

#[tauri::command]
fn execute_close_action(
    app: AppHandle,
    state: State<'_, DesktopState>,
    action: String,
) -> Result<(), String> {
    match action.trim().to_ascii_lowercase().as_str() {
        "tray" => {
            if let Some(win) = app.get_webview_window("main") {
                persist_window_geometry(&app, &win);
                let _ = win.hide();
            }
            Ok(())
        }
        "exit" => {
            state.allow_exit.store(true, Ordering::SeqCst);
            graceful_exit(&app);
            Ok(())
        }
        _ => Err("invalid close action".to_string()),
    }
}

fn build_tray(app: &AppHandle, icons_dir: &std::path::Path) -> Result<(), String> {
    let show_hide = MenuItem::with_id(app, "show_hide", "显示 / 隐藏主窗口", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let toggle_boss =
        MenuItem::with_id(app, "toggle_boss", "切换老板键伪装 (Esc)", true, None::<&str>)
            .map_err(|e| e.to_string())?;
    let sep1 = PredefinedMenuItem::separator(app).map_err(|e| e.to_string())?;
    let skin_mail = MenuItem::with_id(app, "skin_mail", "切换皮肤：经典蓝邮件", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let skin_docs = MenuItem::with_id(app, "skin_docs", "切换皮肤：云端文档", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let skin_writer =
        MenuItem::with_id(app, "skin_writer", "切换皮肤：文字工作台", true, None::<&str>)
            .map_err(|e| e.to_string())?;
    let skin_mono_dark = MenuItem::with_id(
        app,
        "skin_mono_dark",
        "切换皮肤：极简黑白风 · 黑底",
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let skin_mono_light = MenuItem::with_id(
        app,
        "skin_mono_light",
        "切换皮肤：极简黑白风 · 白底",
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let sep2 = PredefinedMenuItem::separator(app).map_err(|e| e.to_string())?;
    let quit = MenuItem::with_id(app, "quit", "退出程序", true, None::<&str>)
        .map_err(|e| e.to_string())?;

    let menu = Menu::with_items(
        app,
        &[
            &show_hide,
            &toggle_boss,
            &sep1,
            &skin_mail,
            &skin_docs,
            &skin_writer,
            &skin_mono_dark,
            &skin_mono_light,
            &sep2,
            &quit,
        ],
    )
    .map_err(|e| e.to_string())?;

    let icon = load_tauri_icon(icons_dir, "mail", None)?;

    TrayIconBuilder::with_id(TRAY_ID)
        .icon(icon)
        .tooltip("办公助手")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "show_hide" => toggle_main_visibility(app),
            "toggle_boss" => {
                show_and_focus_main(app);
                let _ = app.emit("lookbusy://toggle-boss-key", ());
            }
            "skin_mail" => {
                let _ = app.emit("lookbusy://switch-skin", "mail");
            }
            "skin_docs" => {
                let _ = app.emit("lookbusy://switch-skin", "docs");
            }
            "skin_writer" => {
                let _ = app.emit("lookbusy://switch-skin", "writer");
            }
            "skin_mono_dark" => {
                let _ = app.emit("lookbusy://switch-skin", "mono-dark");
            }
            "skin_mono_light" => {
                let _ = app.emit("lookbusy://switch-skin", "mono-light");
            }
            "quit" => graceful_exit(app),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_and_focus_main(tray.app_handle());
            }
        })
        .build(app)
        .map_err(|e| e.to_string())?;

    Ok(())
}

fn create_main_window(
    app: &AppHandle,
    api_base: &str,
    data_dir: &std::path::Path,
    icons_dir: &std::path::Path,
) -> Result<(), String> {
    let win_state: WindowState = load_window_state(data_dir);
    let init_script = format!(
        "window.__LOOKBUSY_API_BASE__ = {};",
        serde_json::to_string(api_base).map_err(|e| e.to_string())?
    );
    let icon = load_tauri_icon(icons_dir, "mail", None)?;

    let mut builder = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("收件箱 - 邮件工作台")
        .inner_size(win_state.width, win_state.height)
        .min_inner_size(820.0, 560.0)
        .initialization_script(&init_script)
        .icon(icon)
        .map_err(|e| e.to_string())?;

    if let (Some(x), Some(y)) = (win_state.x, win_state.y) {
        builder = builder.position(x as f64, y as f64);
    } else {
        builder = builder.center();
    }

    let window = builder.build().map_err(|e| e.to_string())?;
    if let (Some(x), Some(y)) = (win_state.x, win_state.y) {
        // Keep physical coordinates accurate across mixed-DPI monitors.
        let _ = window.set_position(PhysicalPosition::new(x, y));
    }
    let _ = window.set_size(LogicalSize::new(win_state.width, win_state.height));
    if win_state.maximized {
        let _ = window.maximize();
    }

    let app_handle = app.clone();
    let win_handle = window.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            let Some(state) = app_handle.try_state::<DesktopState>() else {
                return;
            };
            if state.allow_exit.load(Ordering::SeqCst) {
                persist_window_geometry(&app_handle, &win_handle);
                return;
            }
            api.prevent_close();
            persist_window_geometry(&app_handle, &win_handle);
            let behavior = state
                .close_behavior
                .lock()
                .map(|g| g.clone())
                .unwrap_or_else(|_| "ask".to_string());
            match behavior.as_str() {
                "tray" => {
                    let _ = win_handle.hide();
                }
                "exit" => {
                    graceful_exit(&app_handle);
                }
                _ => {
                    let _ = win_handle.unminimize();
                    let _ = win_handle.show();
                    let _ = win_handle.set_focus();
                    let _ = app_handle.emit("lookbusy://close-requested", ());
                }
            }
        }
    });

    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let builder = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_and_focus_main(app);
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed
                        && shortcut.matches(Modifiers::ALT, Code::KeyQ)
                    {
                        toggle_main_visibility(app);
                    }
                })
                .build(),
        )
        .setup(|app| {
            let resource_dir = app.path().resource_dir().ok();
            let paths = resolve_runtime_paths(resource_dir.as_deref());
            let sidecar = SidecarGuard::start(&paths)?;
            let api_base = sidecar.api_base.clone();

            app.manage(DesktopState {
                sidecar: Mutex::new(Some(sidecar)),
                api_base: api_base.clone(),
                data_dir: paths.data_dir.clone(),
                icons_dir: paths.icons_dir.clone(),
                close_behavior: Mutex::new("ask".to_string()),
                allow_exit: AtomicBool::new(false),
            });

            build_tray(app.handle(), &paths.icons_dir)?;
            create_main_window(app.handle(), &api_base, &paths.data_dir, &paths.icons_dir)?;

            let boss_shortcut = Shortcut::new(Some(Modifiers::ALT), Code::KeyQ);
            if let Err(err) = app.global_shortcut().register(boss_shortcut) {
                eprintln!("[global-shortcut] Alt+Q registration warning: {err}");
            }

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_api_base,
            open_external_url,
            sync_desktop_appearance,
            create_or_update_desktop_shortcut,
            get_desktop_shortcut_status,
            set_close_behavior,
            execute_close_action,
            set_window_fullscreen,
            is_window_fullscreen,
        ]);

    let app = builder
        .build(tauri::generate_context!())
        .expect("error while building Tauri application");

    app.run(|app_handle, event| {
        if let tauri::RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<DesktopState>() {
                if let Ok(mut guard) = state.sidecar.lock() {
                    if let Some(mut s) = guard.take() {
                        s.shutdown();
                    }
                }
            }
        }
    });
}
