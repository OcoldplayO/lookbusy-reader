use serde::Deserialize;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

#[cfg(windows)]
use std::os::windows::io::AsRawHandle;
#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug, Deserialize)]
struct ReadyPayload {
    url: String,
}

#[derive(Debug, Clone)]
pub struct RuntimePaths {
    pub repo_root: Option<PathBuf>,
    pub resource_dir: Option<PathBuf>,
    pub data_dir: PathBuf,
    pub icons_dir: PathBuf,
}

pub fn resolve_release_data_dir(
    exe_dir: &Path,
    env_data_dir: Option<&str>,
    local_app_data: Option<&str>,
) -> PathBuf {
    if let Some(trimmed) = env_data_dir.map(str::trim).filter(|s| !s.is_empty()) {
        return PathBuf::from(trimmed);
    }
    if exe_dir.join("portable.flag").is_file() {
        return exe_dir.join("data");
    }
    if let Some(trimmed) = local_app_data.map(str::trim).filter(|s| !s.is_empty()) {
        return PathBuf::from(trimmed).join("LookBusyReader").join("data");
    }
    exe_dir.join("data")
}

pub fn find_packaged_sidecar_exe(
    exe_dir: &Path,
    resource_dir: Option<&Path>,
) -> Option<PathBuf> {
    let mut candidates = vec![exe_dir.join("sidecar").join("lookbusy-server.exe")];
    if let Some(res) = resource_dir {
        candidates.push(res.join("sidecar").join("lookbusy-server.exe"));
    }
    candidates.push(exe_dir.join("lookbusy-server.exe"));
    if let Some(res) = resource_dir {
        candidates.push(res.join("lookbusy-server.exe"));
    }
    candidates.into_iter().find(|p| p.is_file())
}

pub fn resolve_runtime_paths(resource_dir: Option<&Path>) -> RuntimePaths {
    if cfg!(debug_assertions) {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let repo_root = manifest_dir
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_else(|| manifest_dir.clone());
        let data_dir = std::env::var("LOOKBUSY_DATA_DIR")
            .ok()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| repo_root.join("data"));
        let icons_dir = repo_root.join("assets").join("icons");
        return RuntimePaths {
            repo_root: Some(repo_root),
            resource_dir: None,
            data_dir,
            icons_dir,
        };
    }

    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(Path::to_path_buf))
        .unwrap_or_else(|| PathBuf::from("."));
    let data_dir = resolve_release_data_dir(
        &exe_dir,
        std::env::var("LOOKBUSY_DATA_DIR").ok().as_deref(),
        std::env::var("LOCALAPPDATA").ok().as_deref(),
    );

    let mut icons_dir = exe_dir.join("assets").join("icons");
    if let Some(res) = resource_dir {
        let candidate_direct = res.join("assets").join("icons");
        let candidate_up = res.join("_up_").join("assets").join("icons");
        if candidate_direct.is_dir() {
            icons_dir = candidate_direct;
        } else if candidate_up.is_dir() {
            icons_dir = candidate_up;
        }
    }

    RuntimePaths {
        repo_root: None,
        resource_dir: resource_dir.map(Path::to_path_buf),
        data_dir,
        icons_dir,
    }
}

#[cfg(windows)]
struct JobObjectHandle(usize);

#[cfg(windows)]
impl JobObjectHandle {
    fn create_kill_on_close() -> Result<Self, String> {
        use std::ffi::c_void;
        use std::mem::size_of;
        use windows::Win32::System::JobObjects::{
            CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        };

        unsafe {
            let handle = CreateJobObjectW(None, None)
                .map_err(|e| format!("CreateJobObjectW failed: {e}"))?;
            let mut info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if let Err(e) = SetInformationJobObject(
                handle,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const c_void,
                size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            ) {
                let _ = windows::Win32::Foundation::CloseHandle(handle);
                return Err(format!("SetInformationJobObject failed: {e}"));
            }
            Ok(Self(handle.0 as usize))
        }
    }

    fn assign_process(&self, child: &Child) -> Result<(), String> {
        use std::ffi::c_void;
        use windows::Win32::Foundation::HANDLE;
        use windows::Win32::System::JobObjects::AssignProcessToJobObject;

        unsafe {
            let job = HANDLE(self.0 as *mut c_void);
            let proc_handle = HANDLE(child.as_raw_handle() as *mut c_void);
            AssignProcessToJobObject(job, proc_handle)
                .map_err(|e| format!("AssignProcessToJobObject failed: {e}"))
        }
    }
}

#[cfg(windows)]
impl Drop for JobObjectHandle {
    fn drop(&mut self) {
        use std::ffi::c_void;
        use windows::Win32::Foundation::{CloseHandle, HANDLE};

        if self.0 != 0 {
            unsafe {
                let _ = CloseHandle(HANDLE(self.0 as *mut c_void));
            }
            self.0 = 0;
        }
    }
}

pub struct SidecarGuard {
    child: Option<Child>,
    #[cfg(windows)]
    job: Option<JobObjectHandle>,
    pub api_base: String,
}

impl SidecarGuard {
    pub fn start(paths: &RuntimePaths) -> Result<Self, String> {
        let _ = std::fs::create_dir_all(&paths.data_dir);
        let parent_pid = std::process::id().to_string();

        let mut cmd = build_sidecar_command(paths, &parent_pid)?;
        cmd.stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .env("LOOKBUSY_DATA_DIR", &paths.data_dir)
            .env("PYTHONUNBUFFERED", "1");

        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let mut child = cmd
            .spawn()
            .map_err(|e| format!("启动 Python Sidecar 失败: {e}"))?;

        #[cfg(windows)]
        let job = match JobObjectHandle::create_kill_on_close() {
            Ok(j) => {
                if let Err(err) = j.assign_process(&child) {
                    eprintln!("[sidecar] warning: {err}");
                }
                Some(j)
            }
            Err(err) => {
                eprintln!("[sidecar] warning: {err}");
                None
            }
        };

        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| "无法读取 Sidecar stdout".to_string())?;
        let stderr = child.stderr.take();

        let (tx, rx) = mpsc::channel::<Result<String, String>>();
        thread::Builder::new()
            .name("lookbusy-sidecar-stdout".to_string())
            .spawn(move || {
                let reader = BufReader::new(stdout);
                let mut sent_ready = false;
                for line in reader.lines() {
                    match line {
                        Ok(text) => {
                            let trimmed = text.trim();
                            if !sent_ready {
                                if let Some(json_part) = trimmed.strip_prefix("LOOKBUSY_READY ") {
                                    match serde_json::from_str::<ReadyPayload>(json_part) {
                                        Ok(payload) if !payload.url.trim().is_empty() => {
                                            sent_ready = true;
                                            let _ = tx.send(Ok(payload.url));
                                        }
                                        Ok(_) => {
                                            sent_ready = true;
                                            let _ = tx.send(Err("LOOKBUSY_READY url 为空".to_string()));
                                        }
                                        Err(e) => {
                                            sent_ready = true;
                                            let _ = tx.send(Err(format!("解析 LOOKBUSY_READY 失败: {e}")));
                                        }
                                    }
                                }
                            }
                        }
                        Err(e) => {
                            if !sent_ready {
                                sent_ready = true;
                                let _ = tx.send(Err(format!("读取 Sidecar 输出失败: {e}")));
                            }
                            break;
                        }
                    }
                }
                if !sent_ready {
                    let _ = tx.send(Err("Sidecar 在输出就绪信号前已退出".to_string()));
                }
            })
            .map_err(|e| format!("创建 Sidecar 日志线程失败: {e}"))?;

        if let Some(err_stream) = stderr {
            let _ = thread::Builder::new()
                .name("lookbusy-sidecar-stderr".to_string())
                .spawn(move || {
                    let reader = BufReader::new(err_stream);
                    for line in reader.lines().map_while(Result::ok) {
                        if !line.trim().is_empty() {
                            eprintln!("[sidecar:stderr] {line}");
                        }
                    }
                });
        }

        let api_base = match rx.recv_timeout(Duration::from_secs(20)) {
            Ok(Ok(url)) => url,
            Ok(Err(err)) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(err);
            }
            Err(_) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("等待 Python Sidecar 启动超时（20s）".to_string());
            }
        };

        Ok(Self {
            child: Some(child),
            #[cfg(windows)]
            job,
            api_base,
        })
    }

    pub fn shutdown(&mut self) {
        if let Some(mut child) = self.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
        #[cfg(windows)]
        {
            self.job.take();
        }
    }
}

impl Drop for SidecarGuard {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn build_sidecar_command(paths: &RuntimePaths, parent_pid: &str) -> Result<Command, String> {
    let args = [
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--parent-pid",
        parent_pid,
    ];

    if !cfg!(debug_assertions) {
        if let Ok(exe) = std::env::current_exe() {
            if let Some(exe_dir) = exe.parent() {
                if let Some(candidate) =
                    find_packaged_sidecar_exe(exe_dir, paths.resource_dir.as_deref())
                {
                    let mut cmd = Command::new(candidate);
                    cmd.args(args);
                    cmd.current_dir(exe_dir);
                    return Ok(cmd);
                }
            }
        }
    }

    let repo_root = paths
        .repo_root
        .clone()
        .or_else(|| {
            std::env::current_exe()
                .ok()
                .and_then(|p| p.parent().map(Path::to_path_buf))
        })
        .ok_or_else(|| "无法定位项目根目录以启动 Sidecar".to_string())?;

    let venv_python = if cfg!(windows) {
        repo_root.join(".venv").join("Scripts").join("python.exe")
    } else {
        repo_root.join(".venv").join("bin").join("python")
    };

    let mut cmd = if venv_python.is_file() {
        Command::new(venv_python)
    } else if cfg!(windows) {
        Command::new("python.exe")
    } else {
        Command::new("python3")
    };

    cmd.arg("-m").arg("backend.server_entry").args(args);
    cmd.current_dir(repo_root);
    Ok(cmd)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_dir(label: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "lookbusy-sidecar-test-{label}-{}-{nanos}",
            std::process::id()
        ));
        std::fs::create_dir_all(&dir).expect("create temp test dir");
        dir
    }

    #[test]
    fn test_release_data_dir_env_override() {
        let exe_dir = make_temp_dir("env");
        std::fs::write(exe_dir.join("portable.flag"), "portable").expect("write portable.flag");
        let custom = exe_dir.join("custom-data");
        let resolved = resolve_release_data_dir(
            &exe_dir,
            Some(custom.to_string_lossy().as_ref()),
            Some(r"C:\Users\demo\AppData\Local"),
        );
        assert_eq!(resolved, custom);
        let _ = std::fs::remove_dir_all(&exe_dir);
    }

    #[test]
    fn test_release_data_dir_portable_flag() {
        let exe_dir = make_temp_dir("portable");
        std::fs::write(exe_dir.join("portable.flag"), "portable").expect("write portable.flag");
        let resolved = resolve_release_data_dir(
            &exe_dir,
            Some("   "),
            Some(r"C:\Users\demo\AppData\Local"),
        );
        assert_eq!(resolved, exe_dir.join("data"));
        let _ = std::fs::remove_dir_all(&exe_dir);
    }

    #[test]
    fn test_release_data_dir_installed_localappdata() {
        let exe_dir = make_temp_dir("installed");
        let local_app = exe_dir.join("LocalAppData");
        let resolved = resolve_release_data_dir(
            &exe_dir,
            None,
            Some(local_app.to_string_lossy().as_ref()),
        );
        assert_eq!(resolved, local_app.join("LookBusyReader").join("data"));
        let _ = std::fs::remove_dir_all(&exe_dir);
    }

    #[test]
    fn test_release_data_dir_fallback_without_localappdata() {
        let exe_dir = make_temp_dir("fallback");
        let resolved = resolve_release_data_dir(&exe_dir, None, Some(""));
        assert_eq!(resolved, exe_dir.join("data"));
        let _ = std::fs::remove_dir_all(&exe_dir);
    }

    #[test]
    fn test_find_packaged_sidecar_exe_priority() {
        let root = make_temp_dir("priority");
        let exe_dir = root.join("exe");
        let res_dir = root.join("res");
        let exe_sidecar = exe_dir.join("sidecar").join("lookbusy-server.exe");
        let res_sidecar = res_dir.join("sidecar").join("lookbusy-server.exe");
        let exe_flat = exe_dir.join("lookbusy-server.exe");

        std::fs::create_dir_all(exe_flat.parent().unwrap()).unwrap();
        std::fs::write(&exe_flat, b"flat").unwrap();
        assert_eq!(
            find_packaged_sidecar_exe(&exe_dir, Some(&res_dir)),
            Some(exe_flat.clone())
        );

        std::fs::create_dir_all(res_sidecar.parent().unwrap()).unwrap();
        std::fs::write(&res_sidecar, b"res-sidecar").unwrap();
        assert_eq!(
            find_packaged_sidecar_exe(&exe_dir, Some(&res_dir)),
            Some(res_sidecar.clone())
        );

        std::fs::create_dir_all(exe_sidecar.parent().unwrap()).unwrap();
        std::fs::write(&exe_sidecar, b"exe-sidecar").unwrap();
        assert_eq!(
            find_packaged_sidecar_exe(&exe_dir, Some(&res_dir)),
            Some(exe_sidecar)
        );

        let _ = std::fs::remove_dir_all(&root);
    }
}
