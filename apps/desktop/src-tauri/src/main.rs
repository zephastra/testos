#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod startup;

use serde_json::{json, Value};
use std::os::windows::process::CommandExt;
use std::{
    io::Write,
    path::PathBuf,
    process::{Command, Stdio},
};
use tauri::Manager;

fn base() -> Result<PathBuf, String> {
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(PathBuf::from))
        .ok_or_else(|| "TestOS runtime unavailable".to_owned())
}

fn smoke() -> bool {
    std::env::args_os().any(|arg| arg == "--smoke")
}

fn run_bridge(mut request: Value) -> Result<Value, String> {
    let root = base()?;
    let op = request["op"].as_str().ok_or("Invalid request")?;
    if op == "pick" {
        let picker = rfd::FileDialog::new().set_title("TestOS · 打开项目");
        return Ok(json!(picker.pick_folder()));
    }
    if op == "json_pair" {
        let pick = |title: &str| {
            rfd::FileDialog::new()
                .add_filter("JSON", &["json"])
                .set_title(title)
                .pick_file()
        };
        let Some(rule) = pick("选择确认过的规则") else {
            return Ok(Value::Null);
        };
        let Some(candidate) = pick("选择候选模型") else {
            return Ok(Value::Null);
        };
        request = json!({"op":"compare","rule":rule,"candidate":candidate});
    }
    if request["op"] == "startup" {
        request["smoke"] = json!(smoke());
    }
    let mut cmd = Command::new(root.join("runtime/python.exe"));
    if request["op"] == "update" {
        if smoke() {
            return Ok(Value::Null);
        }
        request["parent"] = json!(std::process::id());
        cmd.args(["-I", "-B", "-X", "utf8", "-m", "testos_cli.desktop_update"]);
    } else {
        cmd.args(["-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"]);
    }
    cmd.current_dir(&root)
        .creation_flags(0x08000000)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    if smoke() {
        cmd.env("TESTOS_PROJECT_HOME", root.join("smoke-state"));
    }
    let mut child = cmd
        .spawn()
        .map_err(|_| "Missing TestOS runtime. Extract the entire package.")?;
    let bytes = serde_json::to_vec(&request).map_err(|_| "Request encoding failed")?;
    let mut pipe = child.stdin.take().ok_or("Unable to open input")?;
    let sent = pipe.write_all(&bytes);
    drop(pipe);
    let output = child.wait_with_output().map_err(|_| "Runner unavailable")?;
    if !output.status.success() || sent.is_err() {
        return Err("TestOS 执行器异常退出，请检查运行环境".into());
    }
    let result: Value =
        serde_json::from_slice(&output.stdout).map_err(|_| "Invalid runner response")?;
    if let Some(err) = result["error"].as_str() {
        return Err(err.to_string());
    }
    Ok(result["data"].clone())
}

#[tauri::command]
async fn desktop(window: tauri::Webview, request: Value) -> Result<Value, String> {
    if window.label() != "main" {
        return Err("Local window required".into());
    }
    tauri::async_runtime::spawn_blocking(move || run_bridge(request))
        .await
        .map_err(|_| "Desktop task failed".to_string())?
}

// Keep the native frame until the local React shell has mounted its controls.
// A remote team webview never has access to the host window commands.
#[tauri::command]
async fn window_chrome(window: tauri::Webview, action: String) -> Result<Value, String> {
    if window.label() != "main" {
        return Err("Local view required".into());
    }
    let win = window.window();
    let op = match action.as_str() {
        "follow" => win.set_theme(None),
        "dark" => win.set_theme(Some(tauri::Theme::Dark)),
        "light" => win.set_theme(Some(tauri::Theme::Light)),
        "drag" => win.start_dragging(),
        "minimize" => win.minimize(),
        "maximize" if win.is_maximized().map_err(|e| e.to_string())? => win.unmaximize(),
        "maximize" => win.maximize(),
        "close" => return win.close().map(|_| Value::Null).map_err(|e| e.to_string()),
        "state" => Ok(()),
        _ => return Err("Unknown window action".into()),
    };
    op.map_err(|e| e.to_string())?;
    Ok(json!({
        "integrated": !win.is_decorated().map_err(|e| e.to_string())?,
        "maximized": win.is_maximized().map_err(|e| e.to_string())?,
    }))
}

#[tauri::command]
fn finish_smoke(window: tauri::Webview, app: tauri::AppHandle, ok: bool) {
    if smoke() && window.label() == "main" {
        app.exit(if ok { 0 } else { 2 });
    }
}

fn team_url(server: &str, path: &str) -> Result<tauri::Url, String> {
    let mut url = tauri::Url::parse(server.trim()).map_err(|_| "Invalid server URL")?;
    let host = url.host_str().ok_or("Missing host")?;
    if !(url.scheme() == "https"
        || (url.scheme() == "http" && matches!(host, "localhost" | "127.0.0.1" | "[::1]")))
        || matches!(host, "tauri.localhost" | "ipc.localhost")
        || !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
        || url.path() != "/"
    {
        return Err("请输入 HTTPS 站点根地址，本机开发可使用 http://127.0.0.1:3001".into());
    }
    if !path.starts_with('/')
        || !path[1..]
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-')
    {
        return Err("Invalid page".into());
    }
    url.set_path(path);
    Ok(url)
}

#[tauri::command]
async fn local_workspace(window: tauri::Webview, disconnect: bool) -> Result<(), String> {
    if window.label() != "main" {
        return Err("Local view required".into());
    }
    if let Some(team) = window.app_handle().get_webview("team") {
        if disconnect {
            team.close()
        } else {
            team.hide()
        }
        .map_err(|e| e.to_string())?;
    }
    window.set_focus().map_err(|e| e.to_string())
}
fn bounds(win: &tauri::Window) -> tauri::Result<tauri::Rect> {
    let size = win.inner_size()?;
    let top = (56.0 * win.scale_factor()?).round() as u32;
    Ok(tauri::Rect {
        position: tauri::PhysicalPosition::new(0, top as i32).into(),
        size: tauri::PhysicalSize::new(size.width, size.height.saturating_sub(top).max(1)).into(),
    })
}
#[tauri::command]
async fn workspace(
    window: tauri::Webview,
    server: String,
    path: String,
    login: Option<Value>,
) -> Result<(), String> {
    if window.label() != "main" {
        return Err("Local view required".into());
    }
    let url = team_url(&server, &path)?;
    let origin = url.origin();
    let mut init = String::new();
    if let Some(auth) = login {
        let expected = format!("{}/api", origin.ascii_serialization());
        if auth["api"].as_str().map(|s| s.trim_end_matches('/')) != Some(expected.as_str())
            || !auth["user"]["access_token"].is_string()
        {
            return Err("API and web origin must match".into());
        }
        if let Some(team) = window.app_handle().get_webview("team") {
            team.close().map_err(|e| e.to_string())?;
        }
        let site = json!(origin.ascii_serialization());
        let session = json!(auth["user"].to_string());
        init=format!("if(window.top===window && location.origin==={site} && !sessionStorage.getItem('testos.bound')){{sessionStorage.setItem('testos.bound','1');sessionStorage.setItem('testos.session',{session})}}");
    }
    let win = window.window();
    let rect = bounds(&win).map_err(|e| e.to_string())?;
    if let Some(team) = window.app_handle().get_webview("team") {
        if team.url().map_err(|e| e.to_string())?.origin() != origin {
            return Err("请先断开当前团队视图再切换站点".into());
        }
        if path != "/console" {
            team.navigate(url).map_err(|e| e.to_string())?;
        }
        team.set_bounds(rect).map_err(|e| e.to_string())?;
        team.show().map_err(|e| e.to_string())?;
        return team.set_focus().map_err(|e| e.to_string());
    }
    let builder = tauri::webview::WebviewBuilder::new("team", tauri::WebviewUrl::External(url))
        .initialization_script(init)
        .on_navigation(move |next| next.origin() == origin);
    win.add_child(builder, rect.position, rect.size)
        .map_err(|e| e.to_string())?;
    Ok(())
}
#[test]
fn validates_server() {
    assert_eq!(
        team_url("https://testos.zephastra.com", "/console")
            .unwrap()
            .path(),
        "/console"
    );
    assert!(team_url("http://127.0.0.1:3001", "/drivers").is_ok());
    for s in [
        "http://example.org",
        "https://user@sample.org",
        "https://tauri.localhost",
        "file:///tmp",
        "https://sample.org/?key=x",
    ] {
        assert!(team_url(s, "/console").is_err())
    }
    assert!(team_url("https://example.org", "//other.org").is_err());
}

fn main() {
    let diagnostic = std::env::args_os().any(|arg| arg == "--check-startup");
    if let Err(reason) = startup::check(diagnostic) {
        startup::fail(&reason, diagnostic);
    }
    if diagnostic {
        return;
    }
    if let Err(error) = tauri::Builder::default()
        .on_window_event(|win, event| {
            if matches!(
                event,
                tauri::WindowEvent::Resized(_) | tauri::WindowEvent::ScaleFactorChanged { .. }
            ) {
                if let (Some(team), Ok(rect)) = (win.app_handle().get_webview("team"), bounds(win))
                {
                    let _ = team.set_bounds(rect);
                }
            }
        })
        .setup(|app| {
            if smoke() {
                if let Some(win) = app.get_webview_window("main") {
                    win.hide()?;
                }
                let handle = app.handle().clone();
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_secs(100));
                    handle.exit(3);
                });
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            desktop,
            workspace,
            local_workspace,
            window_chrome,
            finish_smoke
        ])
        .run(tauri::generate_context!())
    {
        startup::fail(&format!("WV03 · 工作窗口初始化失败。请关闭其他 TestOS 窗口，检查 WebView2 后重试。\nTestOS could not open its window.\n{error}"), false);
    }
}
