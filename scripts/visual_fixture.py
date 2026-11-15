#!/usr/bin/env python3
"""Synthetic all-canvas app with accessibility disabled before GTK starts."""
import argparse
import json
import os
from pathlib import Path

os.environ['GTK_A11Y'] = 'none'
os.environ['NO_AT_BRIDGE'] = '1'

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk

parser = argparse.ArgumentParser()
parser.add_argument('--events', type=Path, required=True)
args = parser.parse_args()


def event(kind, **data):
    with args.events.open('a') as stream:
        stream.write(json.dumps({'kind': kind, **data}) + '\n')


class CanvasApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='dev.desktop_mcp.VisualFixture')
        self.page = 'home'
        self.name = ''
        self.editing = False
        self.selected = False
        self.offset = 0
        self.position = 0
        self.dragging = False

    def do_activate(self):
        window = Gtk.ApplicationWindow(application=self, title='Visual-only fixture')
        window.set_default_size(850, 760)
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_focusable(True)
        self.canvas.set_draw_func(self.draw)
        click = Gtk.GestureClick()
        click.connect('released', self.click)
        self.canvas.add_controller(click)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.key)
        self.canvas.add_controller(keys)
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect('scroll', self.scroll)
        self.canvas.add_controller(scroll)
        drag = Gtk.GestureDrag()
        drag.connect('drag-begin', self.drag_begin)
        drag.connect('drag-update', self.drag_update)
        drag.connect('drag-end', self.drag_end)
        self.canvas.add_controller(drag)
        window.set_child(self.canvas)
        window.present()
        event('started', accessibility='disabled')

    def draw(self, area, cr, width, height):
        cr.set_source_rgb(.96, .96, .96)
        cr.paint()
        def rect(x, y, w, h, color):
            cr.set_source_rgb(*color)
            cr.rectangle(x, y, w, h)
            cr.fill()
        def text(x, y, value, size=25):
            cr.set_source_rgb(.08, .1, .13)
            cr.set_font_size(size)
            cr.move_to(x, y)
            cr.show_text(value)
        if self.page == 'home':
            text(40, 55, 'Home — visual-only application')
            rect(40, 90, 260, 65, (.25, .65, .35))
            text(65, 132, 'Open Editor')
            return
        rect(40, 25, 150, 50, (.75, .8, .9))
        text(65, 59, '← Home')
        text(230, 59, 'Editor — edit name, document and position')
        text(40, 115, 'Name')
        rect(40, 130, 500, 60, (.45, .65, .95) if self.editing else (.7, .7, .7))
        rect(43, 133, 494, 54, (1, 1, 1))
        text(55, 168, self.name or '(empty)')
        text(40, 240, 'Document — scroll to reveal later rows')
        rect(40, 260, 680, 250, (.86, .89, .92))
        cr.save()
        cr.rectangle(40, 260, 680, 250)
        cr.clip()
        for row in range(6):
            text(65, 300 + row*40, f'Document row {self.offset + row + 1:03d}')
        cr.restore()
        text(40, 570, f'Position: {self.position}%')
        rect(80, 605, 500, 8, (.5, .5, .5))
        rect(70 + self.position*5, 590, 20, 38, (.15, .4, .85))
        text(65, 665, '0%', 20)
        text(550, 665, '100%', 20)

    def click(self, gesture, presses, x, y):
        if self.page == 'home' and 40 <= x <= 300 and 90 <= y <= 155:
            self.page = 'editor'
            event('page', page='editor')
        elif self.page == 'editor':
            if 40 <= x <= 190 and 25 <= y <= 75:
                self.page = 'home'
                event('page', page='home')
            self.editing = 40 <= x <= 540 and 130 <= y <= 190
            if self.editing:
                self.canvas.grab_focus()
        self.canvas.queue_draw()

    def key(self, controller, keyval, keycode, state):
        if not self.editing:
            return False
        if state & Gdk.ModifierType.CONTROL_MASK:
            self.selected = keyval in (Gdk.KEY_a, Gdk.KEY_A)
            return True
        character = Gdk.keyval_to_unicode(keyval)
        if keyval == Gdk.KEY_BackSpace:
            self.name = '' if self.selected else self.name[:-1]
        elif character and chr(character).isprintable():
            self.name = ('' if self.selected else self.name) + chr(character)
        else:
            return False
        self.selected = False
        event('name', value=self.name)
        self.canvas.queue_draw()
        return True

    def scroll(self, controller, dx, dy):
        self.offset = max(0, self.offset + (3 if dy > 0 else -3))
        event('scroll', offset=self.offset)
        self.canvas.queue_draw()
        return True

    def drag_begin(self, gesture, x, y):
        self.dragging = self.page == 'editor' and 60 <= x <= 600 and 580 <= y <= 640
        self.drag_start = x

    def drag_update(self, gesture, dx, dy):
        if self.dragging:
            self.position = round(min(100, max(0, (self.drag_start + dx - 80)/5)))
            self.canvas.queue_draw()

    def drag_end(self, gesture, dx, dy):
        if self.dragging:
            self.drag_update(gesture, dx, dy)
            event('position', value=self.position)
        self.dragging = False


CanvasApp().run([])
