use serde::{Deserialize, Serialize};
use std::fs::{self, File};
use std::io::{BufWriter, Cursor};
use std::path::{Path, PathBuf};
use tauri::image::Image;

const MAX_CUSTOM_ICON_BYTES: u64 = 2 * 1024 * 1024;
const WINDOW_STATE_FILE: &str = ".window_state.json";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WindowState {
    pub width: f64,
    pub height: f64,
    pub x: Option<i32>,
    pub y: Option<i32>,
    pub maximized: bool,
}

impl Default for WindowState {
    fn default() -> Self {
        Self {
            width: 1280.0,
            height: 820.0,
            x: None,
            y: None,
            maximized: false,
        }
    }
}

pub fn normalize_skin_id(raw: &str) -> String {
    let cleaned = raw.trim().to_ascii_lowercase();
    match cleaned.as_str() {
        "outlook" | "mail" => "mail".to_string(),
        "feishu" | "docs" => "docs".to_string(),
        "wps" | "writer" => "writer".to_string(),
        "mono" | "mono-dark" => "mono-dark".to_string(),
        other => {
            let valid_len = !other.is_empty() && other.len() <= 48;
            let mut chars = other.chars();
            let valid_start = chars
                .next()
                .map(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
                .unwrap_or(false);
            let valid_rest = chars.all(|c| {
                c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-' || c == '_'
            });
            if valid_len && valid_start && valid_rest {
                other.to_string()
            } else {
                "mail".to_string()
            }
        }
    }
}

pub fn resolve_builtin_icon_paths(icons_dir: &Path, skin_id: &str) -> (PathBuf, PathBuf) {
    let canonical = normalize_skin_id(skin_id);
    let stem = canonical.replace('-', "_");
    let skin_png = icons_dir.join(format!("skin_{stem}.png"));
    let skin_ico = icons_dir.join(format!("skin_{stem}.ico"));
    let app_png = icons_dir.join("app.png");
    let app_ico = icons_dir.join("app.ico");

    let png = if skin_png.is_file() { skin_png } else { app_png };
    let ico = if skin_ico.is_file() { skin_ico } else { app_ico };
    (png, ico)
}

fn validate_custom_icon(custom_icon_path: Option<&str>, allowed_exts: &[&str]) -> Option<PathBuf> {
    let raw = custom_icon_path?.trim();
    if raw.is_empty() {
        return None;
    }
    let path = PathBuf::from(raw);
    let ext = path
        .extension()
        .and_then(|e| e.to_str())
        .map(|s| s.to_ascii_lowercase())?;
    if !allowed_exts.contains(&ext.as_str()) {
        return None;
    }
    let meta = fs::metadata(&path).ok()?;
    if !meta.is_file() || meta.len() == 0 || meta.len() > MAX_CUSTOM_ICON_BYTES {
        return None;
    }
    Some(path)
}

pub fn load_tauri_icon(
    icons_dir: &Path,
    skin_id: &str,
    custom_icon_path: Option<&str>,
) -> Result<Image<'static>, String> {
    if let Some(custom_path) = validate_custom_icon(custom_icon_path, &["ico", "png"]) {
        if let Ok(bytes) = fs::read(&custom_path) {
            if let Ok(img) = Image::from_bytes(&bytes) {
                return Ok(img.to_owned());
            }
        }
    }

    let (builtin_png, builtin_ico) = resolve_builtin_icon_paths(icons_dir, skin_id);
    if let Ok(bytes) = fs::read(&builtin_png) {
        if let Ok(img) = Image::from_bytes(&bytes) {
            return Ok(img.to_owned());
        }
    }
    if let Ok(bytes) = fs::read(&builtin_ico) {
        if let Ok(img) = Image::from_bytes(&bytes) {
            return Ok(img.to_owned());
        }
    }
    Err(format!(
        "无法加载皮肤图标（icons_dir={}，skin={}）",
        icons_dir.display(),
        skin_id
    ))
}

fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for b in bytes {
        hash ^= *b as u64;
        hash = hash.wrapping_mul(0x0100_0000_01b3);
    }
    hash
}

fn downscale_rgba_bilinear(src: &[u8], src_w: u32, src_h: u32, max_dim: u32) -> (Vec<u8>, u32, u32) {
    if src_w <= max_dim && src_h <= max_dim {
        return (src.to_vec(), src_w, src_h);
    }
    let scale = (max_dim as f32) / (src_w.max(src_h) as f32);
    let dst_w = ((src_w as f32 * scale).round() as u32).max(1);
    let dst_h = ((src_h as f32 * scale).round() as u32).max(1);

    let mut dst = vec![0u8; (dst_w * dst_h * 4) as usize];
    for dy in 0..dst_h {
        let sy = ((dy as f32 + 0.5) / (dst_h as f32) * (src_h as f32) - 0.5)
            .clamp(0.0, (src_h - 1) as f32);
        let y0 = sy.floor() as u32;
        let y1 = (y0 + 1).min(src_h - 1);
        let fy = sy - y0 as f32;

        for dx in 0..dst_w {
            let sx = ((dx as f32 + 0.5) / (dst_w as f32) * (src_w as f32) - 0.5)
                .clamp(0.0, (src_w - 1) as f32);
            let x0 = sx.floor() as u32;
            let x1 = (x0 + 1).min(src_w - 1);
            let fx = sx - x0 as f32;

            let i00 = ((y0 * src_w + x0) * 4) as usize;
            let i10 = ((y0 * src_w + x1) * 4) as usize;
            let i01 = ((y1 * src_w + x0) * 4) as usize;
            let i11 = ((y1 * src_w + x1) * 4) as usize;
            let di = ((dy * dst_w + dx) * 4) as usize;

            for c in 0..4 {
                let top = src[i00 + c] as f32 * (1.0 - fx) + src[i10 + c] as f32 * fx;
                let bot = src[i01 + c] as f32 * (1.0 - fx) + src[i11 + c] as f32 * fx;
                dst[di + c] = (top * (1.0 - fy) + bot * fy).round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    (dst, dst_w, dst_h)
}

fn convert_png_bytes_to_ico(png_bytes: &[u8], out_ico: &Path) -> Result<(), String> {
    let mut decoder = png::Decoder::new(Cursor::new(png_bytes));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder
        .read_info()
        .map_err(|e| format!("读取 PNG 信息失败: {e}"))?;
    let buf_size = reader
        .output_buffer_size()
        .ok_or_else(|| "无法计算 PNG 解码缓冲区大小".to_string())?;
    let mut raw = vec![0u8; buf_size];
    let info = reader
        .next_frame(&mut raw)
        .map_err(|e| format!("解码 PNG 像素失败: {e}"))?;
    let pixels = &raw[..info.buffer_size()];

    let rgba: Vec<u8> = match info.color_type {
        png::ColorType::Rgba => pixels.to_vec(),
        png::ColorType::Rgb => {
            let mut out = Vec::with_capacity((info.width * info.height * 4) as usize);
            for chunk in pixels.chunks_exact(3) {
                out.extend_from_slice(&[chunk[0], chunk[1], chunk[2], 255]);
            }
            out
        }
        png::ColorType::GrayscaleAlpha => {
            let mut out = Vec::with_capacity((info.width * info.height * 4) as usize);
            for chunk in pixels.chunks_exact(2) {
                out.extend_from_slice(&[chunk[0], chunk[0], chunk[0], chunk[1]]);
            }
            out
        }
        png::ColorType::Grayscale => {
            let mut out = Vec::with_capacity((info.width * info.height * 4) as usize);
            for &g in pixels {
                out.extend_from_slice(&[g, g, g, 255]);
            }
            out
        }
        other => return Err(format!("不支持的 PNG 颜色类型: {other:?}")),
    };

    let (scaled, w, h) = downscale_rgba_bilinear(&rgba, info.width, info.height, 256);
    let icon_img = ico::IconImage::from_rgba_data(w, h, scaled);
    let mut icon_dir = ico::IconDir::new(ico::ResourceType::Icon);
    let entry = ico::IconDirEntry::encode(&icon_img)
        .map_err(|e| format!("编码 ICO 条目失败: {e}"))?;
    icon_dir.add_entry(entry);

    if let Some(parent) = out_ico.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("创建图标缓存目录失败: {e}"))?;
    }
    let file = File::create(out_ico).map_err(|e| format!("创建 ICO 文件失败: {e}"))?;
    icon_dir
        .write(BufWriter::new(file))
        .map_err(|e| format!("写入 ICO 文件失败: {e}"))?;
    Ok(())
}

pub fn ensure_ico_for_shortcut(
    data_dir: &Path,
    icons_dir: &Path,
    skin_id: &str,
    custom_icon_path: Option<&str>,
) -> PathBuf {
    let canonical = normalize_skin_id(skin_id);

    if let Some(custom_ico) = validate_custom_icon(custom_icon_path, &["ico"]) {
        return custom_ico;
    }

    if let Some(custom_png) = validate_custom_icon(custom_icon_path, &["png"]) {
        if let Ok(bytes) = fs::read(&custom_png) {
            let hash = fnv1a_64(&bytes);
            let out_ico = data_dir
                .join(".icons")
                .join(format!("custom_{canonical}_{hash:016x}.ico"));
            if out_ico.is_file() {
                return out_ico;
            }
            if convert_png_bytes_to_ico(&bytes, &out_ico).is_ok() {
                return out_ico;
            }
        }
    }

    let (_, builtin_ico) = resolve_builtin_icon_paths(icons_dir, &canonical);
    builtin_ico
}

pub fn load_window_state(data_dir: &Path) -> WindowState {
    let path = data_dir.join(WINDOW_STATE_FILE);
    let Ok(raw) = fs::read_to_string(path) else {
        return WindowState::default();
    };
    let Ok(mut state) = serde_json::from_str::<WindowState>(&raw) else {
        return WindowState::default();
    };
    if !state.width.is_finite() || state.width < 820.0 {
        state.width = 1280.0;
    }
    if !state.height.is_finite() || state.height < 560.0 {
        state.height = 820.0;
    }
    state
}

pub fn save_window_state(data_dir: &Path, state: &WindowState) {
    let _ = fs::create_dir_all(data_dir);
    let path = data_dir.join(WINDOW_STATE_FILE);
    if let Ok(json) = serde_json::to_string_pretty(state) {
        let _ = fs::write(path, json);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_normalize_skin_id() {
        assert_eq!(normalize_skin_id("outlook"), "mail");
        assert_eq!(normalize_skin_id("MAIL"), "mail");
        assert_eq!(normalize_skin_id("feishu"), "docs");
        assert_eq!(normalize_skin_id("wps"), "writer");
        assert_eq!(normalize_skin_id("mono"), "mono-dark");
        assert_eq!(normalize_skin_id("mono-light"), "mono-light");
        assert_eq!(normalize_skin_id("slate-night"), "slate-night");
        assert_eq!(normalize_skin_id(""), "mail");
        assert_eq!(normalize_skin_id("../evil"), "mail");
    }

    #[test]
    fn test_convert_builtin_png_to_ico() {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let icons_dir = manifest_dir.parent().unwrap().join("assets").join("icons");
        let png_path = icons_dir.join("skin_mail.png");
        let temp_dir = std::env::temp_dir().join("lookbusy_ico_test");
        let _ = fs::remove_dir_all(&temp_dir);
        let out_ico = ensure_ico_for_shortcut(&temp_dir, &icons_dir, "mail", png_path.to_str());
        assert!(out_ico.is_file(), "converted ico should exist");
        let ico_bytes = fs::read(&out_ico).expect("read converted ico");
        assert!(ico_bytes.len() > 100);
        // ICO header starts with 0x00 0x00 0x01 0x00
        assert_eq!(&ico_bytes[..4], &[0x00, 0x00, 0x01, 0x00]);
        let _ = fs::remove_dir_all(&temp_dir);
    }
}
