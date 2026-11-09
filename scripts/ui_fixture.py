#!/usr/bin/env python3
"""GTK4 fixture for exercising the desktop MCP beyond a single button.

It exposes an entry, submit button, check box, drop-down, slider, scrollable
text view, and quit button. Every state change is appended to a JSONL file so a
test can assert what the app actually received.

Run: python3 scripts/ui_fixture.py --events /tmp/events.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402


class Fixture:
    def __init__(self, app: Gtk.Application, events_path: str, title: str):
        self.events_path = events_path
        self.window = Gtk.ApplicationWindow(application=app, title=title)
        self.window.set_default_size(460, 620)

        # A real drag surface: GTK4 has no automatic titlebar drag.
        handle = Gtk.WindowHandle()
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.set_margin_top(6)
        header.set_margin_bottom(6)
        header.set_margin_start(12)
        header.set_margin_end(12)
        header.append(Gtk.Label(label="drag handle"))
        handle.set_child(header)
        self.window.set_titlebar(handle)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)
        self.window.set_child(box)

        heading = Gtk.Label(label="desktop-mcp fixture")
        heading.add_css_class("title-2")
        box.append(heading)

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Name")
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], ["Name"])
        box.append(self.entry)

        submit = Gtk.Button(label="Submit")
        submit.connect("clicked", self.on_submit)
        box.append(submit)

        self.check = Gtk.CheckButton(label="Enable feature")
        self.check.connect("toggled", self.on_check)
        box.append(self.check)

        self.dropdown = Gtk.DropDown.new_from_strings(["Alpha", "Beta", "Gamma"])
        self.dropdown.update_property([Gtk.AccessibleProperty.LABEL], ["Mode"])
        self.dropdown.connect("notify::selected", self.on_dropdown)
        box.append(self.dropdown)

        scale_label = Gtk.Label(label="Level")
        scale_label.set_halign(Gtk.Align.START)
        box.append(scale_label)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], ["Level"])
        self.scale.set_size_request(380, -1)
        self.scale.connect("value-changed", self.on_scale)
        box.append(self.scale)

        self.scale_value = Gtk.Label(label="Level: 0")
        self.scale_value.set_halign(Gtk.Align.START)
        box.append(self.scale_value)

        self.status = Gtk.Label(label="Status: idle")
        self.status.set_halign(Gtk.Align.START)
        box.append(self.status)

        self.text = Gtk.TextView()
        self.text.set_editable(False)
        self.text.set_cursor_visible(False)
        self.text.get_buffer().set_text("\n".join(f"row {i}" for i in range(200)))
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_child(self.text)
        self.scroll.set_size_request(-1, 180)
        self.scroll.get_vadjustment().connect("value-changed", self.on_scroll)
        box.append(self.scroll)

        for widget in (self.scroll, self.window):
            wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
            wheel.connect("scroll", self.on_wheel)
            widget.add_controller(wheel)

        quit_button = Gtk.Button(label="Quit")
        quit_button.connect("clicked", lambda *_: self.window.close())
        box.append(quit_button)

        self.window.present()

    def emit(self, event: str, **values) -> None:
        record = {"event": event, "ts": time.time(), **values}
        with open(self.events_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def on_submit(self, _button) -> None:
        value = self.entry.get_text()
        self.status.set_text(f"Submitted: {value}")
        self.emit("submit", text=value)

    def on_check(self, button) -> None:
        self.emit("check", active=button.get_active())

    def on_dropdown(self, dropdown, _param) -> None:
        self.emit("dropdown", selected=int(dropdown.get_selected()))

    def on_scale(self, scale) -> None:
        value = float(scale.get_value())
        if hasattr(self, "scale_value"):
            self.scale_value.set_text(f"Level: {value:.0f}")
        self.emit("scale", value=value)

    def on_scroll(self, adjustment) -> None:
        self.emit("scroll", value=float(adjustment.get_value()))

    def on_wheel(self, _controller, dx: float, dy: float) -> bool:
        self.emit("wheel", dx=dx, dy=dy)
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    parser.add_argument("--title", default="desktop-mcp-fixture")
    args = parser.parse_args()

    app = Gtk.Application(application_id="dev.desktop_mcp.fixture")
    holder: dict[str, Fixture] = {}

    def activate(application: Gtk.Application) -> None:
        holder["fixture"] = Fixture(application, args.events, args.title)

    app.connect("activate", activate)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
