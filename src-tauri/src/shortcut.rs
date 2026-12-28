use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;

const STATE_FILE: &str = ".desktop_shortcut_state.json";
pub const DEFAULT_SHORTCUT_NAME: &str = "办公助手";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ShortcutStatus {
    pub exists: bool,
    pub name: String,
    pub path: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct ShortcutState {
    shortcut_name: String,
}

pub fn sanitize_shortcut_name(raw: &str) -> String {
    let filtered: String = raw
        .chars()
        .filter(|c| !matches!(c, '\\' | '/' | ':' | '*' | '?' | '"' | '<' | '>' | '|'))
        .collect();
    let trimmed = filtered
        .trim()
        .trim_end_matches('.')
        .chars()
        .take(64)
        .collect::<String>();
    let final_name = trimmed.trim().trim_end_matches('.');
    if final_name.is_empty() {
        DEFAULT_SHORTCUT_NAME.to_string()
    } else {
        final_name.to_string()
    }
}

fn load_saved_name(data_dir: &Path) -> Option<String> {
    let raw = fs::read_to_string(data_dir.join(STATE_FILE)).ok()?;
    let st: ShortcutState = serde_json::from_str(&raw).ok()?;
    let name = st.shortcut_name.trim();
    if name.is_empty() {
        None
    } else {
        Some(sanitize_shortcut_name(name))
    }
}

fn save_name(data_dir: &Path, name: &str) {
    let _ = fs::create_dir_all(data_dir);
    let st = ShortcutState {
        shortcut_name: name.to_string(),
    };
    if let Ok(json) = serde_json::to_string_pretty(&st) {
        let _ = fs::write(data_dir.join(STATE_FILE), json);
    }
}

#[cfg(windows)]
mod win_impl {
    use super::*;
    use crate::appearance::ensure_ico_for_shortcut;
    use std::ffi::c_void;
    use std::path::PathBuf;
    use windows::core::{GUID, HSTRING, Interface, PCWSTR};
    use windows::Win32::Foundation::RPC_E_CHANGED_MODE;
    use windows::Win32::System::Com::{
        CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED, CoCreateInstance, CoInitializeEx,
        CoTaskMemFree, CoUninitialize, IPersistFile,
    };
    use windows::Win32::UI::Shell::{
        FOLDERID_Desktop, IShellLinkW, KF_FLAG_DEFAULT, SHCNE_ASSOCCHANGED, SHCNE_UPDATEITEM,
        SHCNF_IDLIST, SHCNF_PATHW, SHChangeNotify, SHGetKnownFolderPath,
    };

    const CLSID_SHELL_LINK: GUID = GUID::from_u128(0x0002_1401_0000_0000_c000_0000_0000_0046);

    struct ComGuard {
        should_uninit: bool,
    }

    impl ComGuard {
        fn init() -> Result<Self, String> {
            let hr = unsafe { CoInitializeEx(None, COINIT_APARTMENTTHREADED) };
            if hr.is_ok() {
                Ok(Self {
                    should_uninit: true,
                })
            } else if hr == RPC_E_CHANGED_MODE {
                Ok(Self {
                    should_uninit: false,
                })
            } else {
                Err(format!("COM 初始化失败: {hr:?}"))
            }
        }
    }

    impl Drop for ComGuard {
        fn drop(&mut self) {
            if self.should_uninit {
                unsafe { CoUninitialize() };
            }
        }
    }

    fn get_desktop_dir() -> Result<PathBuf, String> {
        unsafe {
            let raw_ptr = SHGetKnownFolderPath(&FOLDERID_Desktop, KF_FLAG_DEFAULT, None)
                .map_err(|e| format!("无法获取桌面路径: {e}"))?;
            let path_str = raw_ptr
                .to_string()
                .map_err(|e| format!("桌面路径解码失败: {e}"))?;
            CoTaskMemFree(Some(raw_ptr.0 as *const c_void));
            Ok(PathBuf::from(path_str))
        }
    }

    pub fn get_shortcut_status(data_dir: &Path, requested_name: &str) -> ShortcutStatus {
        let name = sanitize_shortcut_name(requested_name);
        let Ok(desktop) = get_desktop_dir() else {
            return ShortcutStatus {
                exists: false,
                name,
                path: String::new(),
            };
        };

        let target_path = desktop.join(format!("{name}.lnk"));
        if target_path.is_file() {
            return ShortcutStatus {
                exists: true,
                name,
                path: target_path.to_string_lossy().to_string(),
            };
        }

        if let Some(prev_name) = load_saved_name(data_dir) {
            let prev_path = desktop.join(format!("{prev_name}.lnk"));
            if prev_path.is_file() {
                return ShortcutStatus {
                    exists: true,
                    name: prev_name,
                    path: prev_path.to_string_lossy().to_string(),
                };
            }
        }

        ShortcutStatus {
            exists: false,
            name,
            path: target_path.to_string_lossy().to_string(),
        }
    }

    pub fn sync_desktop_shortcut(
        data_dir: &Path,
        icons_dir: &Path,
        skin_id: &str,
        custom_icon_path: Option<&str>,
        requested_name: &str,
        create_if_missing: bool,
    ) -> Result<ShortcutStatus, String> {
        let name = sanitize_shortcut_name(requested_name);
        let desktop = get_desktop_dir()?;
        let target_path = desktop.join(format!("{name}.lnk"));

        let prev_path = load_saved_name(data_dir)
            .map(|prev| desktop.join(format!("{prev}.lnk")))
            .filter(|p| p.is_file());

        let has_existing = target_path.is_file() || prev_path.is_some();
        if !has_existing && !create_if_missing {
            return Ok(ShortcutStatus {
                exists: false,
                name,
                path: target_path.to_string_lossy().to_string(),
            });
        }

        // Rename existing managed shortcut in-place if the user changed the label.
        if let Some(old_path) = prev_path {
            if old_path != target_path && !target_path.exists() {
                let _ = fs::rename(&old_path, &target_path);
            }
        }

        let ico_path = ensure_ico_for_shortcut(data_dir, icons_dir, skin_id, custom_icon_path);
        let exe_path =
            std::env::current_exe().map_err(|e| format!("无法获取当前程序路径: {e}"))?;
        let work_dir = exe_path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_else(|| desktop.clone());

        let _com = ComGuard::init()?;
        unsafe {
            let link: IShellLinkW = CoCreateInstance(&CLSID_SHELL_LINK, None, CLSCTX_INPROC_SERVER)
                .map_err(|e| format!("创建 ShellLink 对象失败: {e}"))?;

            let exe_w = HSTRING::from(exe_path.as_os_str());
            let dir_w = HSTRING::from(work_dir.as_os_str());
            let desc_w = HSTRING::from("LookBusy Reader");
            let ico_w = HSTRING::from(ico_path.as_os_str());

            link.SetPath(&exe_w)
                .map_err(|e| format!("设置快捷方式目标路径失败: {e}"))?;
            link.SetWorkingDirectory(&dir_w)
                .map_err(|e| format!("设置快捷方式工作目录失败: {e}"))?;
            link.SetDescription(&desc_w)
                .map_err(|e| format!("设置快捷方式描述失败: {e}"))?;
            link.SetIconLocation(&ico_w, 0)
                .map_err(|e| format!("设置快捷方式图标失败: {e}"))?;

            let persist: IPersistFile = link
                .cast()
                .map_err(|e| format!("获取 IPersistFile 接口失败: {e}"))?;
            let target_w = HSTRING::from(target_path.as_os_str());
            persist
                .Save(PCWSTR(target_w.as_ptr()), true)
                .map_err(|e| format!("保存桌面快捷方式失败: {e}"))?;

            SHChangeNotify(
                SHCNE_UPDATEITEM,
                SHCNF_PATHW,
                Some(target_w.as_ptr() as *const c_void),
                None,
            );
            SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None);
        }

        save_name(data_dir, &name);
        Ok(ShortcutStatus {
            exists: true,
            name,
            path: target_path.to_string_lossy().to_string(),
        })
    }
}

#[cfg(windows)]
pub use win_impl::{get_shortcut_status, sync_desktop_shortcut};

#[cfg(not(windows))]
pub fn get_shortcut_status(_data_dir: &Path, requested_name: &str) -> ShortcutStatus {
    ShortcutStatus {
        exists: false,
        name: sanitize_shortcut_name(requested_name),
        path: String::new(),
    }
}

#[cfg(not(windows))]
pub fn sync_desktop_shortcut(
    _data_dir: &Path,
    _icons_dir: &Path,
    _skin_id: &str,
    _custom_icon_path: Option<&str>,
    requested_name: &str,
    _create_if_missing: bool,
) -> Result<ShortcutStatus, String> {
    Ok(ShortcutStatus {
        exists: false,
        name: sanitize_shortcut_name(requested_name),
        path: String::new(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_sanitize_shortcut_name() {
        assert_eq!(sanitize_shortcut_name("  我的:邮件*工作台?. "), "我的邮件工作台");
        assert_eq!(sanitize_shortcut_name(r#"\/:*?"<>|..."#), DEFAULT_SHORTCUT_NAME);
        assert_eq!(sanitize_shortcut_name("   "), DEFAULT_SHORTCUT_NAME);
        assert_eq!(sanitize_shortcut_name("办公助手"), "办公助手");
    }
}
