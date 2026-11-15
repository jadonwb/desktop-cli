//! Persistent, unprivileged Wayland pointer. JSON lines in; acknowledgments out.
use serde::Deserialize;
use serde_json::json;
use std::collections::HashMap;
use std::io::{self, BufRead, Read, Write};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};
use wayland_client::globals::{registry_queue_init, GlobalListContents};
use wayland_client::protocol::{wl_output, wl_pointer, wl_registry};
use wayland_client::{Connection, Dispatch, QueueHandle};
use wayland_protocols_wlr::virtual_pointer::v1::client::{
    zwlr_virtual_pointer_manager_v1::ZwlrVirtualPointerManagerV1 as Manager,
    zwlr_virtual_pointer_v1::ZwlrVirtualPointerV1 as Pointer,
};

#[derive(Default)]
struct State {
    outputs: HashMap<u32, (wl_output::WlOutput, String)>,
}
static INTERRUPTED: AtomicBool = AtomicBool::new(false);
extern "C" fn interrupt(_: libc::c_int) {
    INTERRUPTED.store(true, Ordering::Relaxed);
}
impl Dispatch<wl_registry::WlRegistry, GlobalListContents> for State {
    fn event(
        _: &mut Self,
        _: &wl_registry::WlRegistry,
        _: wl_registry::Event,
        _: &GlobalListContents,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}
impl Dispatch<wl_output::WlOutput, u32> for State {
    fn event(
        state: &mut Self,
        _: &wl_output::WlOutput,
        event: wl_output::Event,
        id: &u32,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let wl_output::Event::Name { name } = event {
            if let Some(output) = state.outputs.get_mut(id) {
                output.1 = name;
            }
        }
    }
}
wayland_client::delegate_noop!(State: ignore Manager);
wayland_client::delegate_noop!(State: ignore Pointer);

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Command {
    action: String,
    output: Option<String>,
    x: Option<u32>,
    y: Option<u32>,
    width: Option<u32>,
    height: Option<u32>,
    to_x: Option<u32>,
    to_y: Option<u32>,
    button: Option<u32>,
    dx: Option<f64>,
    dy: Option<f64>,
    duration_ms: Option<u64>,
    continuous: Option<bool>,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    unsafe {
        libc::signal(libc::SIGUSR1, interrupt as *const () as libc::sighandler_t);
    }
    let connection = Connection::connect_to_env()?;
    let (globals, mut queue) = registry_queue_init::<State>(&connection)?;
    let qh = queue.handle();
    let manager: Manager = globals.bind(&qh, 2..=2, ())?;
    let mut state = State::default();
    for global in globals.contents().clone_list() {
        if global.interface == "wl_output" && global.version >= 4 {
            let output = globals.registry().bind::<wl_output::WlOutput, _, _>(
                global.name,
                4,
                &qh,
                global.name,
            );
            state.outputs.insert(global.name, (output, String::new()));
        }
    }
    queue.roundtrip(&mut state)?;
    let mut pointer: Option<Pointer> = None;
    let mut bound_output = String::new();
    let clock = Instant::now();
    let stamp = || clock.elapsed().as_millis() as u32;
    let mut held: Option<u32> = None;
    let mut stdout = io::stdout().lock();
    writeln!(stdout, "{}", json!({"ok":true,"ready":true}))?;
    stdout.flush()?;
    // Limit each request before allocation. Commands contain coordinates, never pixels.
    let mut reader = io::stdin().lock();
    loop {
        let mut bytes = Vec::new();
        let count = reader.by_ref().take(65537).read_until(b'\n', &mut bytes)?;
        if count == 0 {
            break;
        }
        if bytes.len() > 65536 || !bytes.ends_with(b"\n") {
            break;
        }
        let result = (|| -> Result<(), String> {
            INTERRUPTED.store(false, Ordering::Relaxed);
            let c: Command = serde_json::from_slice(&bytes).map_err(|e| e.to_string())?;
            if !["move", "click", "scroll", "drag", "release"].contains(&c.action.as_str()) {
                return Err("unknown pointer action".into());
            }
            let duration = c.duration_ms.unwrap_or(250);
            if duration > 5000 {
                return Err("duration exceeds 5000ms".into());
            }
            let button = c.button.unwrap_or(272);
            if !(272..=276).contains(&button) {
                return Err("unsupported pointer button".into());
            }
            if c.action == "release" {
                if let (Some(p), Some(b)) = (&pointer, held.take()) {
                    p.button(stamp(), b, wl_pointer::ButtonState::Released);
                    p.frame();
                }
                connection.flush().map_err(|e| e.to_string())?;
                return Ok(());
            }
            let output_name = c.output.as_ref().ok_or("output is required")?;
            if pointer.is_none() || *output_name != bound_output {
                if held.is_some() {
                    return Err("release button before changing output".into());
                }
                let output = state
                    .outputs
                    .values()
                    .find(|(_, name)| name == output_name)
                    .ok_or("output is unavailable; reconnect after display changes")?;
                if let Some(old) = pointer.take() {
                    old.destroy();
                }
                pointer = Some(manager.create_virtual_pointer_with_output(
                    None,
                    Some(&output.0),
                    &qh,
                    (),
                ));
                bound_output = output_name.clone();
                queue.roundtrip(&mut state).map_err(|e| e.to_string())?;
            }
            let p = pointer.as_ref().ok_or("pointer unavailable")?;
            let (x, y, w, h) = (
                c.x.ok_or("x required")?,
                c.y.ok_or("y required")?,
                c.width.ok_or("width required")?,
                c.height.ok_or("height required")?,
            );
            if w == 0 || h == 0 || x >= w || y >= h {
                return Err("point outside output".into());
            }
            let end = if c.action == "drag" {
                let tx = c.to_x.ok_or("to_x required")?;
                let ty = c.to_y.ok_or("to_y required")?;
                if tx >= w || ty >= h {
                    return Err("drag endpoint outside output".into());
                }
                Some((tx, ty))
            } else {
                None
            };
            let dx = c.dx.unwrap_or(0.0);
            let dy = c.dy.unwrap_or(0.0);
            if !dx.is_finite() || !dy.is_finite() || dx.abs() > 1000.0 || dy.abs() > 1000.0 {
                return Err("scroll magnitude outside limits".into());
            }
            p.motion_absolute(stamp(), x, y, w, h);
            p.frame();
            connection.flush().map_err(|e| e.to_string())?;
            if c.action == "click" || c.action == "drag" {
                p.button(stamp(), button, wl_pointer::ButtonState::Pressed);
                p.frame();
                held = Some(button);
                connection.flush().map_err(|e| e.to_string())?;
                if let Some((tx, ty)) = end {
                    let start = Instant::now();
                    let steps = (duration / 8).clamp(1, 625);
                    for i in 1..=steps {
                        if INTERRUPTED.load(Ordering::Relaxed) {
                            return Err("pointer action cancelled".into());
                        }
                        let until = Duration::from_millis(duration * i / steps);
                        std::thread::sleep(until.saturating_sub(start.elapsed()));
                        let ix = x as f64 + (tx as f64 - x as f64) * i as f64 / steps as f64;
                        let iy = y as f64 + (ty as f64 - y as f64) * i as f64 / steps as f64;
                        p.motion_absolute(stamp(), ix as u32, iy as u32, w, h);
                        p.frame();
                        connection.flush().map_err(|e| e.to_string())?;
                    }
                } else {
                    std::thread::sleep(Duration::from_millis(20));
                }
                p.button(stamp(), button, wl_pointer::ButtonState::Released);
                p.frame();
                held = None;
            } else if c.action == "scroll" {
                for (axis, delta) in [
                    (wl_pointer::Axis::HorizontalScroll, dx),
                    (wl_pointer::Axis::VerticalScroll, dy),
                ] {
                    if delta == 0.0 {
                        continue;
                    }
                    if c.continuous.unwrap_or(false) {
                        p.axis(stamp(), axis, delta * 10.0);
                        p.axis_source(wl_pointer::AxisSource::Continuous);
                    } else {
                        p.axis_discrete(stamp(), axis, delta * 10.0, delta as i32);
                        p.axis_source(wl_pointer::AxisSource::Wheel);
                    }
                }
                p.frame();
            }
            queue.roundtrip(&mut state).map_err(|e| e.to_string())?;
            Ok(())
        })();
        // Every error path releases any input owned by this connection.
        if result.is_err() {
            if let (Some(p), Some(b)) = (&pointer, held.take()) {
                p.button(stamp(), b, wl_pointer::ButtonState::Released);
                p.frame();
                let _ = connection.flush();
            }
        }
        let reply = match result {
            Ok(()) => json!({"ok":true}),
            Err(message) => json!({"ok":false,"reason":"input_error","message":message}),
        };
        writeln!(stdout, "{reply}")?;
        stdout.flush()?;
    }
    if let Some(p) = pointer {
        if let Some(b) = held {
            p.button(stamp(), b, wl_pointer::ButtonState::Released);
            p.frame();
        }
        p.destroy();
    }
    let _ = connection.flush();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::Command;

    #[test]
    fn pointer_commands_accept_only_declared_fields() {
        assert!(serde_json::from_str::<Command>(
            r#"{"action":"move","x":10,"y":20,"width":100,"height":100,"output":"eDP-1"}"#
        )
        .is_ok());
        assert!(
            serde_json::from_str::<Command>(r#"{"action":"move","command":"echo unsafe"}"#)
                .is_err()
        );
    }

    #[test]
    fn output_coordinates_are_unsigned_and_typed() {
        assert!(serde_json::from_str::<Command>(r#"{"action":"move","x":-1}"#).is_err());
        assert!(serde_json::from_str::<Command>(r#"{"action":"move","x":"10"}"#).is_err());
        assert!(serde_json::from_str::<Command>(r#"{"action":"scroll","dy":null}"#).is_ok());
    }

    #[test]
    fn release_needs_no_coordinates() {
        let command = serde_json::from_str::<Command>(r#"{"action":"release"}"#).unwrap();
        assert_eq!(command.action, "release");
        assert!(command.output.is_none());
    }
}
