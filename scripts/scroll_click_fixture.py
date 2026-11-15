#!/usr/bin/env python3
"""Seeded virtualized scroll/click corpus with a private outcome oracle."""
import argparse
import json
import random
import time

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--events', required=True)
    parser.add_argument('--truth', required=True)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--rows', type=int, default=1000)
    parser.add_argument('--scenario', choices=('search', 'duplicate', 'absent'), default='search')
    args = parser.parse_args()
    rng = random.Random(args.seed)
    target = rng.randint(15, min(60, args.rows-1))
    target_label = 'Atlas — November 12'
    rows = [{'id':f'record-{i}', 'label':f'{rng.choice(("Boreal", "Cedar", "Delta", "Elm"))} — report {i+1}'}
            for i in range(args.rows)]
    if args.scenario != 'absent':
        rows[target]['label'] = target_label
    rows[max(0,target-3)]['label'] = 'Atlas — November 11'
    truth = {'seed':args.seed, 'scenario':args.scenario, 'target_label':target_label,
             'target_id':rows[target]['id'] if args.scenario != 'absent' else None,
             'target_position':target if args.scenario != 'absent' else None,
             'rows':args.rows, 'pane':'Deployment records'}
    with open(args.truth,'w') as f:
        json.dump(truth,f,indent=2)
    def event(kind, **fields):
        with open(args.events,'a') as f:
            f.write(json.dumps({'kind':kind,'t_ns':time.monotonic_ns(),**fields})+'\n')
    app = Gtk.Application(application_id='dev.desktop_mcp.ScrollCorpus')
    def activate(app):
        window = Gtk.ApplicationWindow(application=app,title='desktop-mcp-scroll-corpus')
        window.set_default_size(1100,700)
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=16)
        for side in ('top','bottom','start','end'):
            getattr(root,f'set_margin_{side}')(16)
        window.set_child(root)
        stack = Gtk.Stack()
        stack.set_hexpand(True)
        stack.set_vexpand(True)
        def clicked(row, pane):
            event('click', row_id=row['id'], pane=pane)
            text = f'Deployment report details: {row["label"]}' if pane=='Deployment records' else f'Shortcut: {row["label"]}'
            stack.add_named(Gtk.Label(label=text),f'details-{time.monotonic_ns()}')
            stack.set_visible_child(stack.get_last_child())
        navigation = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8)
        navigation.set_size_request(240,-1)
        navigation.append(Gtk.Label(label='Navigation shortcuts'))
        if args.scenario in ('duplicate','absent'):
            decoy=Gtk.Button(label=target_label)
            decoy.connect('clicked',lambda _:clicked({'id':'shortcut-atlas','label':target_label},'Navigation shortcuts'))
            navigation.append(decoy)
        root.append(navigation)
        root.append(stack)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12)
        page.append(Gtk.Label(label='Deployment records — open the requested deployment report here'))
        scroller=Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        page.append(scroller)
        model=Gtk.StringList.new([r['label'] for r in rows])
        selection=Gtk.SingleSelection.new(model)
        factory=Gtk.SignalListItemFactory()
        def setup(_, item):
            button=Gtk.Button()
            button.set_size_request(-1,48)
            button.connect('clicked',lambda _:clicked(rows[item.get_position()],'Deployment records'))
            item.set_child(button)
        def bind(_, item):
            item.get_child().set_label(item.get_item().get_string())
        factory.connect('setup',setup)
        factory.connect('bind',bind)
        listing=Gtk.ListView.new(selection,factory)
        scroller.set_child(listing)
        adjustment=scroller.get_vadjustment()
        adjustment.connect('value-changed',lambda a:event('scroll',pane='Deployment records',position=a.get_value()))
        wheel=Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect('scroll',lambda _,dx,dy:event('wheel',pane='Deployment records',dx=dx,dy=dy) or False)
        scroller.add_controller(wheel)
        stack.add_named(page,'records')
        stack.set_visible_child_name('records')
        window.present()
        event('ready',scenario=args.scenario,seed=args.seed)
    app.connect('activate',activate)
    app.run([])


if __name__=='__main__':
    main()
