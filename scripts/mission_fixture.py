#!/usr/bin/env python3
"""Synthetic nested settings + scroll animation fixture with independent events."""
from __future__ import annotations

import argparse
import json
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    parser.add_argument("--title", default="desktop-mcp-mission-fixture")
    args = parser.parse_args()
    app = Gtk.Application(application_id="dev.desktop_mcp.MissionFixture")

    def event(kind, **data):
        with open(args.events, "a") as stream:
            stream.write(json.dumps({"t_ns": time.monotonic_ns(), "kind": kind, **data}) + "\n")

    def activate(app):
        window = Gtk.ApplicationWindow(application=app, title=args.title)
        window.set_default_size(800, 640)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(16)
        window.set_child(root)
        toolbar = Gtk.Box(spacing=12)
        root.append(toolbar)
        stack = Gtk.Stack()
        stack.set_vexpand(True)
        root.append(stack)
        def page(name):
            stack.set_visible_child_name(name)
            event("page", name=name)
        for label, name in (("Home", "home"), ("Preferences", "preferences"), ("Document", "document"), ("Visual pad", "visual")):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _, name=name: page(name))
            toolbar.append(button)
        home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        home.append(Gtk.Label(label="Synthetic Reader — home"))
        stack.add_named(home, "home")
        preferences = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        preferences.append(Gtk.Label(label="Reader preferences"))
        scrolling = Gtk.Button(label="Scrolling settings")
        scrolling.connect("clicked", lambda _: page("scrolling"))
        preferences.append(scrolling)
        stack.add_named(preferences, "preferences")
        settings = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        settings.append(Gtk.Label(label="Scrolling preferences"))
        smooth = Gtk.CheckButton(label="Smooth scrolling")
        smooth.set_active(True)
        smooth.connect("toggled", lambda widget: event("toggle", checked=widget.get_active()))
        settings.append(smooth)
        settings.append(Gtk.Label(label="Settings apply immediately"))
        stack.add_named(settings, "scrolling")
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.update_property([Gtk.AccessibleProperty.LABEL], ["Synthetic document"])
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for i in range(150):
            label = Gtk.Label(label=f"Synthetic paragraph {i+1:03d}: sample text for scrolling tests")
            label.set_size_request(-1, 48)
            rows.append(label)
        scroll.set_child(rows)
        adjustment = scroll.get_vadjustment()
        adjustment.connect("value-changed", lambda widget: event("scroll", position=widget.get_value(),
                                                                 smooth=smooth.get_active()))
        controller = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        animation = {"source": None, "target": 0.0}
        def wheel(_, dx, dy):
            event("wheel", dx=dx, dy=dy, smooth=smooth.get_active())
            max_value = adjustment.get_upper() - adjustment.get_page_size()
            target = max(0.0, min(max_value, adjustment.get_value() + dy * 110))
            if animation["source"]:
                GLib.source_remove(animation["source"])
                animation["source"] = None
            if not smooth.get_active():
                adjustment.set_value(target)
                return True
            start, initial = time.monotonic(), adjustment.get_value()
            def tick():
                fraction = min(1.0, (time.monotonic() - start) / 0.3)
                adjustment.set_value(initial + (target - initial) * (1 - (1-fraction)**3))
                if fraction >= 1:
                    animation["source"] = None
                    return False
                return True
            animation["source"] = GLib.timeout_add(8, tick)
            return True
        controller.connect("scroll", wheel)
        scroll.add_controller(controller)
        stack.add_named(scroll, "document")
        visual_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        visual_page.append(Gtk.Label(label="Visual control test — custom canvas"))
        canvas = Gtk.DrawingArea()
        canvas.set_content_height(350)
        canvas.set_hexpand(True)
        mode = {"on": False}
        def draw(area, cr, width, height):
            cr.set_source_rgb(0.12,0.15,0.18)
            cr.paint()
            cr.set_source_rgb(0.15,0.65,0.3)
            cr.rectangle(40,60,330,70)
            cr.fill()
            cr.set_source_rgb(1,1,1)
            cr.select_font_face("sans")
            cr.set_font_size(23)
            cr.move_to(60,105)
            cr.show_text("Enable visual mode")
            cr.move_to(40,200)
            cr.show_text("Visual mode ON" if mode["on"] else "Visual mode OFF")
        canvas.set_draw_func(draw)
        gesture = Gtk.GestureClick()
        def click(_, presses, x, y):
            if 40 <= x <= 370 and 60 <= y <= 130:
                mode["on"] = True
                event("visual_mode", enabled=True)
                canvas.queue_draw()
        gesture.connect("released", click)
        canvas.add_controller(gesture)
        visual_page.append(canvas)
        stack.add_named(visual_page, "visual")
        stack.set_visible_child_name("home")
        window.present()
        event("ready", smooth=True)
    app.connect("activate", activate)
    app.run([])


if __name__ == "__main__":
    main()
