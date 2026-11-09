#!/usr/bin/env python3
"""Multi-page GTK4 workbench fixture.

This is deliberately less trivial than the single-form fixture: it has a
sidebar, hidden pages, a settings form, live filtering, a scrollable list, and
a modal dialog. Every page change, save, filter, and dialog action is appended
to a JSONL event log.

Run: python3 scripts/ui_workbench.py --events /tmp/workbench.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

MESSAGES = [
    ("error", "error: cache miss for vector index"),
    ("info", "info: theme reloaded"),
    ("warning", "warning: slow query took 812 ms"),
    ("error", "error: failed to open socket"),
    ("info", "info: workspace synchronized"),
    ("error", "error: permission denied for /etc/shadow"),
    ("info", "info: export finished"),
    ("warning", "warning: retry scheduled"),
    ("error", "error: checksum mismatch"),
    ("info", "info: connection established"),
    ("error", "error: timeout while reading block"),
    ("info", "info: index rebuilt"),
    ("warning", "warning: disk usage at 81%"),
    ("error", "error: invalid configuration key"),
    ("info", "info: snapshot created"),
    ("error", "error: remote closed the connection"),
    ("info", "info: cleanup complete"),
    ("warning", "warning: queue depth above threshold"),
    ("error", "error: unable to parse response"),
    ("info", "info: ready"),
]


class Workbench:
    def __init__(self, app: Gtk.Application, events_path: str, title: str):
        self.events_path = events_path
        self.mode = "Alpha"
        self.window = Gtk.ApplicationWindow(application=app, title=title)
        self.window.set_default_size(900, 680)

        handle = Gtk.WindowHandle()
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.set_margin_top(6)
        header.set_margin_bottom(6)
        header.set_margin_start(12)
        header.set_margin_end(12)
        header.append(Gtk.Label(label="workbench drag handle"))
        handle.set_child(header)
        self.window.set_titlebar(handle)

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.window.set_child(root)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sidebar.set_size_request(180, -1)
        sidebar.set_margin_top(16)
        sidebar.set_margin_bottom(16)
        sidebar.set_margin_start(16)
        sidebar.set_margin_end(8)
        root.append(sidebar)

        heading = Gtk.Label(label="Workbench")
        heading.add_css_class("title-3")
        heading.set_halign(Gtk.Align.START)
        sidebar.append(heading)

        for name, label in (("overview", "Overview"), ("settings", "Settings"), ("logs", "Logs")):
            button = Gtk.Button(label=label)
            button.connect("clicked", self.on_page, name)
            sidebar.append(button)

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.stack.set_transition_duration(0)
        self.stack.set_margin_top(16)
        self.stack.set_margin_bottom(16)
        self.stack.set_margin_end(16)
        root.append(self.stack)

        self.stack.add_named(self.build_overview(), "overview")
        self.stack.add_named(self.build_settings(), "settings")
        self.stack.add_named(self.build_logs(), "logs")
        self.stack.connect("notify::visible-child-name", self.on_visible_page)
        self.window.present()

    # ---- pages ---------------------------------------------------------
    def build_overview(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(12)
        page.set_margin_start(12)
        page.set_margin_end(12)

        title = Gtk.Label(label="Overview")
        title.add_css_class("title-1")
        title.set_halign(Gtk.Align.START)
        page.append(title)

        total = Gtk.Label(label=f"Items: {len(MESSAGES)}")
        total.set_halign(Gtk.Align.START)
        page.append(total)

        details = Gtk.Button(label="Open details")
        details.connect("clicked", self.on_open_details)
        page.append(details)

        menu = Gtk.MenuButton(label="Menu")
        popover = Gtk.Popover()
        menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        menu_box.set_margin_top(6)
        menu_box.set_margin_bottom(6)
        menu_box.set_margin_start(6)
        menu_box.set_margin_end(6)
        for label in ("New", "Archive", "Delete"):
            item = Gtk.Button(label=label)
            item.connect("clicked", self.on_menu_action, label)
            menu_box.append(item)
        popover.set_child(menu_box)
        menu.set_popover(popover)
        self.menu_popover = popover
        page.append(menu)
        return page

    def build_settings(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(12)
        page.set_margin_start(12)
        page.set_margin_end(12)

        title = Gtk.Label(label="Settings")
        title.add_css_class("title-1")
        title.set_halign(Gtk.Align.START)
        page.append(title)

        self.workspace = Gtk.Entry()
        self.workspace.set_placeholder_text("Workspace")
        self.workspace.update_property([Gtk.AccessibleProperty.LABEL], ["Workspace"])
        page.append(self.workspace)

        self.sync = Gtk.CheckButton(label="Enable sync")
        page.append(self.sync)

        self.mode_button = Gtk.Button(label=f"Mode: {self.mode}")
        self.mode_button.update_property([Gtk.AccessibleProperty.LABEL], ["Mode"])
        self.mode_button.connect("clicked", self.on_cycle_mode)
        page.append(self.mode_button)

        self.mode_status = Gtk.Label(label=f"Mode status: {self.mode}")
        self.mode_status.set_halign(Gtk.Align.START)
        page.append(self.mode_status)

        threshold_label = Gtk.Label(label="Threshold")
        threshold_label.set_halign(Gtk.Align.START)
        page.append(threshold_label)
        self.threshold = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.threshold.update_property([Gtk.AccessibleProperty.LABEL], ["Threshold"])
        self.threshold.set_size_request(380, -1)
        self.threshold.connect("value-changed", self.on_threshold)
        page.append(self.threshold)
        self.threshold_value = Gtk.Label(label="Threshold: 0")
        self.threshold_value.set_halign(Gtk.Align.START)
        page.append(self.threshold_value)

        save = Gtk.Button(label="Save")
        save.connect("clicked", self.on_save)
        page.append(save)

        self.settings_status = Gtk.Label(label="Settings: unsaved")
        self.settings_status.set_halign(Gtk.Align.START)
        page.append(self.settings_status)
        return page

    def build_logs(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.set_margin_top(12)
        page.set_margin_start(12)
        page.set_margin_end(12)

        title = Gtk.Label(label="Logs")
        title.add_css_class("title-1")
        title.set_halign(Gtk.Align.START)
        page.append(title)

        self.filter = Gtk.Entry()
        self.filter.set_placeholder_text("Filter")
        self.filter.update_property([Gtk.AccessibleProperty.LABEL], ["Filter"])
        self.filter.connect("changed", self.on_filter)
        page.append(self.filter)

        self.matches = Gtk.Label(label=f"Matches: {len(MESSAGES)}")
        self.matches.set_halign(Gtk.Align.START)
        page.append(self.matches)

        self.listbox = Gtk.ListBox()
        self.rows: list[tuple[Gtk.ListBoxRow, str]] = []
        for category, message in MESSAGES:
            row = Gtk.ListBoxRow()
            label = Gtk.Label(label=message)
            label.set_halign(Gtk.Align.START)
            label.set_margin_top(4)
            label.set_margin_bottom(4)
            label.set_margin_start(8)
            label.set_margin_end(8)
            row.set_child(label)
            self.listbox.append(row)
            self.rows.append((row, message))

        scroll = Gtk.ScrolledWindow()
        scroll.set_child(self.listbox)
        scroll.set_vexpand(True)
        page.append(scroll)
        return page

    # ---- events --------------------------------------------------------
    def emit(self, event: str, **values) -> None:
        record = {"event": event, "ts": time.time(), **values}
        with open(self.events_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def on_page(self, _button, name: str) -> None:
        self.stack.set_visible_child_name(name)
        self.emit("page", name=name)

    def on_visible_page(self, stack, _param) -> None:
        self.emit("visible_page", name=stack.get_visible_child_name())

    def on_cycle_mode(self, _button) -> None:
        modes = ["Alpha", "Beta", "Gamma"]
        self.mode = modes[(modes.index(self.mode) + 1) % len(modes)]
        self.mode_button.set_label(f"Mode: {self.mode}")
        self.mode_status.set_text(f"Mode status: {self.mode}")
        self.emit("mode", value=self.mode)

    def on_threshold(self, scale) -> None:
        value = float(scale.get_value())
        self.threshold_value.set_text(f"Threshold: {value:.0f}")
        self.emit("threshold", value=value)

    def on_save(self, _button) -> None:
        sync = bool(self.sync.get_active())
        workspace = self.workspace.get_text()
        threshold = float(self.threshold.get_value())
        self.settings_status.set_text(
            f"Settings saved: {workspace or '(empty)'} | sync={str(sync).lower()} | mode={self.mode} | threshold={threshold:.0f}"
        )
        self.emit("save", workspace=workspace, sync=sync, mode=self.mode, threshold=threshold)

    def on_filter(self, entry) -> None:
        text = entry.get_text().lower()
        visible = 0
        for row, message in self.rows:
            matches = text in message.lower()
            row.set_visible(matches)
            if matches:
                visible += 1
        self.matches.set_text(f"Matches: {visible}")
        self.emit("filter", text=text, matches=visible)

    def on_menu_action(self, _button, action: str) -> None:
        self.emit("menu", action=action)
        self.menu_popover.popdown()

    def on_open_details(self, _button) -> None:
        dialog = Gtk.Window(application=self.window.get_application(), title="Details")
        dialog.set_transient_for(self.window)
        dialog.set_modal(True)
        dialog.set_default_size(320, 180)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)

        label = Gtk.Label(label="Details page")
        label.add_css_class("title-2")
        box.append(label)

        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: dialog.close())
        box.append(close)
        dialog.set_child(box)

        dialog.connect("close-request", self.on_details_closed)
        self.details = dialog
        dialog.present()
        self.emit("dialog_open", title="Details")

    def on_details_closed(self, _dialog) -> bool:
        self.emit("dialog_close", title="Details")
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    parser.add_argument("--title", default="desktop-mcp-workbench")
    args = parser.parse_args()

    app = Gtk.Application(application_id=f"dev.desktop_mcp.workbench.p{os.getpid()}")
    holder: dict[str, Workbench] = {}

    def activate(application: Gtk.Application) -> None:
        holder["workbench"] = Workbench(application, args.events, args.title)

    app.connect("activate", activate)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
