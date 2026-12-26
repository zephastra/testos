//! Pre-WebView startup. No settings, registry writes, downloads or admin rights.
use std::env;
use std::mem::size_of;
use std::os::windows::ffi::OsStrExt;
use std::os::windows::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};

use windows_sys::Win32::{
    Security::{
        Cryptography::{CertGetNameStringW, CERT_NAME_SIMPLE_DISPLAY_TYPE},
        WinTrust::*,
    },
    UI::Shell::{SHGetFolderPathW, CSIDL_PROGRAM_FILES, CSIDL_PROGRAM_FILESX86},
};

const OVERRIDE: &str = "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER";
const FILES: &[&str] = &[
    "resources/bridge.py",
    "resources/local_models.py",
    "resources/cloud.py",
    "runtime/python.exe",
    "runtime/python312.dll",
    "runtime/Lib/encodings/__init__.py",
    "modules/testos_cli/project_suite.py",
    "resources/testos_cli.agent_hook.py",
    "resources/node-catalog.json",
];

fn version(s: &str) -> Option<[u32; 4]> {
    let mut parts = s.split('.');
    let mut v = [0; 4];
    for n in &mut v {
        let p = parts.next()?;
        *n = p.parse().ok()?;
        if p != n.to_string() {
            return None;
        }
    }
    (parts.next().is_none() && v[0] != 0).then_some(v)
}

fn plain(p: &Path) -> bool {
    p.symlink_metadata()
        .is_ok_and(|m| m.file_attributes() & 0x400 == 0)
}

// The paths for recovery must come from Windows, not PATH, a project or a user profile.
fn machine_root(folder: u32) -> Option<PathBuf> {
    let mut buffer = [0u16; 260];
    // SAFETY: SHGetFolderPathW requires a writable MAX_PATH buffer.
    let hr = unsafe {
        SHGetFolderPathW(
            null_mut(),
            folder as i32,
            null_mut(),
            0,
            buffer.as_mut_ptr(),
        )
    };
    if hr != 0 {
        return None;
    }
    let len = buffer.iter().position(|&c| c == 0)?;
    let mut path = PathBuf::from(String::from_utf16(&buffer[..len]).ok()?);
    if !path.is_absolute() || !plain(&path) {
        return None;
    }
    for component in ["Microsoft", "EdgeWebView", "Application"] {
        path.push(component);
        if !plain(&path) {
            return None;
        }
    }
    Some(path)
}

fn microsoft_signed(path: &Path) -> bool {
    let wide: Vec<u16> = path.as_os_str().encode_wide().chain([0]).collect();
    let mut file = WINTRUST_FILE_INFO {
        cbStruct: size_of::<WINTRUST_FILE_INFO>() as u32,
        pcwszFilePath: wide.as_ptr(),
        ..Default::default()
    };
    let mut trust = WINTRUST_DATA {
        cbStruct: size_of::<WINTRUST_DATA>() as u32,
        dwUIChoice: WTD_UI_NONE,
        dwUnionChoice: WTD_CHOICE_FILE,
        Anonymous: WINTRUST_DATA_0 { pFile: &mut file },
        dwStateAction: WTD_STATEACTION_VERIFY,
        dwProvFlags: WTD_CACHE_ONLY_URL_RETRIEVAL,
        ..Default::default()
    };
    let mut policy = WINTRUST_ACTION_GENERIC_VERIFY_V2;
    // SAFETY: the input buffers outlive both calls. Use the signer of the verified
    // chain only while the state handle is open, then close even on failure.
    unsafe {
        let ok = WinVerifyTrust(
            null_mut(),
            &mut policy,
            (&mut trust as *mut WINTRUST_DATA).cast(),
        ) == 0;
        let publisher = ok
            && !trust.hWVTStateData.is_null()
            && (|| {
                let data = WTHelperProvDataFromStateData(trust.hWVTStateData);
                if data.is_null() {
                    return false;
                }
                let signer = WTHelperGetProvSignerFromChain(data, 0, 0, 0);
                if signer.is_null()
                    || (*signer).csCertChain == 0
                    || (*signer).pasCertChain.is_null()
                {
                    return false;
                }
                let cert = (*(*signer).pasCertChain).pCert;
                if cert.is_null() {
                    return false;
                }
                let mut label = [0u16; 256];
                let n = CertGetNameStringW(
                    cert,
                    CERT_NAME_SIMPLE_DISPLAY_TYPE,
                    0,
                    null(),
                    label.as_mut_ptr(),
                    label.len() as u32,
                ) as usize;
                n > 1
                    && n <= label.len()
                    && String::from_utf16_lossy(&label[..n - 1]) == "Microsoft Corporation"
            })();
        trust.dwStateAction = WTD_STATEACTION_CLOSE;
        WinVerifyTrust(
            null_mut(),
            &mut policy,
            (&mut trust as *mut WINTRUST_DATA).cast(),
        );
        publisher
    }
}

fn recovery() -> Option<([u32; 4], PathBuf)> {
    let mut candidates = Vec::new();
    for base in [CSIDL_PROGRAM_FILESX86, CSIDL_PROGRAM_FILES]
        .into_iter()
        .filter_map(machine_root)
    {
        if let Ok(entries) = base.read_dir() {
            for entry in entries.flatten() {
                let path = entry.path();
                let Some(v) = version(&entry.file_name().to_string_lossy()) else {
                    continue;
                };
                if plain(&path) && path.is_dir() {
                    candidates.push((v, path));
                }
            }
        }
    }
    // Don't silently try older builds if the latest installation fails verification.
    let (v, path) = candidates.into_iter().max()?;
    let mut loader = path.clone();
    for part in ["EBWebView", "x64", "EmbeddedBrowserWebView.dll"] {
        loader.push(part);
        if !plain(&loader) {
            return None;
        }
    }
    let exe = path.join("msedgewebview2.exe");
    (plain(&exe) && microsoft_signed(&exe) && microsoft_signed(&loader)).then_some((v, path))
}

fn probe() -> Option<String> {
    tauri::webview_version()
        .ok()
        .filter(|s| !s.trim().is_empty() && s != "0.0.0.0")
}

fn runtime() -> Result<(&'static str, String), String> {
    let explicit = env::var_os(OVERRIDE).is_some();
    if let Some(v) = probe() {
        return Ok((if explicit { "configured" } else { "system" }, v));
    }
    if explicit {
        return Err("WV02 · 指定的 WebView2 运行时不可用。请联系管理员检查 WEBVIEW2_BROWSER_EXECUTABLE_FOLDER 后重试。\nThe configured WebView2 runtime is unavailable.".into());
    }
    if let Some((v, dir)) = recovery() {
        // Runs on the initial thread before Tauri or the bridge starts. No persistent change.
        env::set_var(OVERRIDE, dir);
        if let Some(actual) = probe().filter(|s| version(s) == Some(v)) {
            return Ok(("recovered", actual));
        }
        env::remove_var(OVERRIDE);
    }
    Err("WV01 · 未能加载 Microsoft Edge WebView2。请安装或修复微软官方 WebView2 运行时后重新打开 TestOS。离线电脑请使用 x64 独立安装包。\nInstall or repair WebView2 and reopen TestOS.\nhttps://developer.microsoft.com/microsoft-edge/webview2/".into())
}

fn package(root: &Path) -> Result<(), String> {
    for item in FILES {
        if !root
            .join(item)
            .metadata()
            .is_ok_and(|m| m.is_file() && m.len() > 0)
        {
            return Err(format!("PK01 · 缺少或损坏的文件 {item}\n请将整个压缩包解压到新目录，或重新安装 TestOS。不要单独移动 EXE。\nExtract the complete archive or reinstall TestOS."));
        }
    }
    Ok(())
}

pub fn check(diagnostic: bool) -> Result<(), String> {
    if diagnostic || !cfg!(debug_assertions) {
        package(&super::base()?)?;
    }
    let (source, version) = runtime()?;
    if diagnostic {
        println!(
            "{}",
            serde_json::json!({"status":"ok","source":source,"webview2":version})
        );
    }
    Ok(())
}

pub fn fail(reason: &str, diagnostic: bool) -> ! {
    if diagnostic {
        println!("{}", serde_json::json!({"status":"error","message":reason}));
    } else if !super::smoke() {
        // The shared React dialog cannot render until WebView2 has started.
        rfd::MessageDialog::new()
            .set_level(rfd::MessageLevel::Error)
            .set_title("TestOS · 启动检查 / Startup check")
            .set_description(reason)
            .show();
    }
    std::process::exit(4)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn numeric_versions_only() {
        assert!(version("159.0.10.1") > version("159.0.9.11"));
        for s in [
            "",
            "0.0.0.0",
            "01.2.3.4",
            "2.3.4",
            "1.2.3.4.5",
            "+1.2.3.4",
            "1.2.3.4 beta",
        ] {
            assert!(version(s).is_none(), "{s}");
        }
    }
    #[test]
    fn partial_distribution_fails_before_runtime() {
        assert!(package(Path::new("missing-testos-files"))
            .unwrap_err()
            .contains("PK01"));
    }
    #[test]
    fn unsigned_binary_is_not_a_runtime() {
        assert!(!microsoft_signed(&env::current_exe().unwrap()));
    }
}
