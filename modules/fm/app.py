# SPDX-License-Identifier: GPL-2.0-only
import json
from pathlib import Path
import subprocess
import sys
import threading
import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Pango', '1.0')
from gi.repository import Adw, Gio, GLib, Gtk, Pango
from radio import LOW, HIGH

STATE = Path(GLib.get_user_config_dir())/'rephone-fm.json'


def button(icon, title, action):
    widget = Gtk.Button.new_from_icon_name(icon)
    widget.set_tooltip_text(title)
    widget.set_size_request(46, 46)
    widget.add_css_class('circular')
    widget.connect('clicked', lambda *_: action())
    return widget


class Radio(Adw.Application):
    def __init__(self):
        super().__init__(application_id='org.rephone.FM')
        self.proc = None
        self.serial = 0
        self.scanning = False
        self.debounce = 0
        self.updating = False
        self.channel = 977
        self.saved = set()
        try:
            state = json.loads(STATE.read_text())
            self.channel = min(HIGH, max(LOW, int(state['channel'])))
            self.saved = {int(c) for c in state['saved'] if LOW <= int(c) <= HIGH}
        except (OSError, KeyError, ValueError, TypeError):
            pass

    def do_activate(self):
        if self.get_active_window():
            self.get_active_window().present()
            return
        window = Adw.ApplicationWindow(application=self, title='FM Radio')
        window.set_default_size(360, 620)
        window.connect('close-request', self.close)
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.star = button('non-starred-symbolic', 'Save station', self.favorite)
        header.pack_end(self.star)
        view.add_top_bar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                      margin_top=24, margin_bottom=24, margin_start=16, margin_end=16)
        clamp = Adw.Clamp(maximum_size=420, child=box)
        scroll = Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER)
        view.set_content(scroll)
        window.set_content(view)
        self.station = Gtk.Label()
        self.station.add_css_class('title-1')
        box.append(self.station)
        self.radiotext = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                   justify=Gtk.Justification.CENTER, max_width_chars=36)
        self.radiotext.set_visible(False)
        box.append(self.radiotext)
        self.freq = Gtk.Label()
        box.append(self.freq)
        self.info = Gtk.Label(label='Wired headphones serve as the antenna', wrap=True,
                              justify=Gtk.Justification.CENTER)
        self.info.add_css_class('dim-label')
        box.append(self.info)
        self.meter = Gtk.LevelBar(min_value=0, max_value=100)
        box.append(self.meter)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, LOW, HIGH, 1)
        self.scale.set_round_digits(0)
        self.scale.set_size_request(-1, 44)
        for f in (875, 930, 980, 1030, 1080):
            self.scale.add_mark(f, Gtk.PositionType.BOTTOM, f'{f/10:g}')
        self.scale.connect('value-changed', self.slide)
        box.append(self.scale)
        row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.play = button('media-playback-start-symbolic', 'Listen', self.toggle)
        self.play.set_size_request(60, 60)
        self.play.add_css_class('suggested-action')
        self.prev = button('media-skip-backward-symbolic', 'Previous station', lambda: self.seek(-1))
        self.next = button('media-skip-forward-symbolic', 'Next station', lambda: self.seek(1))
        for widget in (self.prev, button('list-remove-symbolic', 'Down 0.1 MHz', lambda: self.step(-1)),
                       self.play, button('list-add-symbolic', 'Up 0.1 MHz', lambda: self.step(1)), self.next):
            widget.set_valign(Gtk.Align.CENTER)
            row.append(widget)
        box.append(row)
        box.append(Gtk.Separator())
        heading = Gtk.Label(label='Saved stations', xalign=0)
        heading.add_css_class('heading')
        box.append(heading)
        self.presets = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.presets.add_css_class('boxed-list')
        box.append(self.presets)
        self.empty = Gtk.Label(label='Tap the star to save a frequency.')
        self.empty.add_css_class('dim-label')
        box.append(self.empty)
        self.refresh()
        self.display(self.channel)
        self.controls(False)
        for name, fn in [('listen', self.toggle), ('forward', lambda: self.seek(1)),
                         ('backward', lambda: self.seek(-1)), ('save', self.favorite)]:
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', lambda *_, cb=fn: cb())
            self.add_action(action)
        window.present()

    def metadata(self, name='', text=''):
        self.station.set_text(name)
        self.radiotext.set_text(text)
        self.radiotext.set_visible(bool(text))

    def controls(self, playing):
        self.prev.set_sensitive(playing)
        self.next.set_sensitive(playing)
        self.play.set_icon_name('media-playback-stop-symbolic' if playing else 'media-playback-start-symbolic')
        self.play.set_tooltip_text('Stop' if playing else 'Listen')

    def display(self, channel):
        self.channel = channel
        self.freq.set_markup(f'<span size="38000" weight="bold">{channel/10:.1f}</span>  MHz')
        self.updating = True
        self.scale.set_value(channel)
        self.updating = False
        saved = channel in self.saved
        self.star.set_icon_name('starred-symbolic' if saved else 'non-starred-symbolic')
        self.star.set_tooltip_text('Remove station' if saved else 'Save station')

    def persist(self):
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(dict(channel=self.channel, saved=sorted(self.saved))))

    def refresh(self):
        while self.presets.get_first_child():
            self.presets.remove(self.presets.get_first_child())
        self.empty.set_visible(not self.saved)
        for c in sorted(self.saved):
            row = Adw.ActionRow(title=f'{c/10:.1f} MHz', activatable=True)
            row.add_suffix(Gtk.Image.new_from_icon_name('go-next-symbolic'))
            row.connect('activated', lambda *_, channel=c: self.choose(channel))
            self.presets.append(row)

    def favorite(self):
        self.saved.symmetric_difference_update({self.channel})
        self.display(self.channel)
        self.refresh()
        self.persist()

    def cancel_timer(self):
        if self.debounce:
            GLib.source_remove(self.debounce)
            self.debounce = 0

    def slide(self, scale):
        if self.updating:
            return
        self.cancel_timer()
        self.metadata()
        self.display(round(scale.get_value()))
        self.debounce = GLib.timeout_add(220, self.commit)

    def commit(self):
        self.debounce = 0
        self.send(self.channel)
        return False

    def step(self, delta):
        self.choose(LOW + (self.channel - LOW + delta) % (HIGH - LOW + 1))

    def choose(self, channel):
        self.cancel_timer()
        self.display(channel)
        self.send(channel)

    def seek(self, direction):
        if self.proc:
            self.cancel_timer()
            self.send(direction)

    def send(self, value):
        if self.proc:
            try:
                self.metadata()
                self.serial += 1
                self.proc.stdin.write(f'{self.serial} {value}\n')
                self.proc.stdin.flush()
            except BrokenPipeError:
                pass

    def monitor(self, proc):
        for line in proc.stdout:
            GLib.idle_add(self.result, proc, json.loads(line))
        code = proc.wait()
        GLib.idle_add(self.result, proc, {'error': 'Radio stopped' if code else 'Stopped'})

    def result(self, proc, msg):
        if proc != self.proc:
            return False
        if 'error' in msg:
            self.stop(msg['error'])
        elif not self.debounce and msg['serial'] == self.serial:
            self.metadata(msg['ps'], msg['rt'])
            self.display(msg['channel'])
            self.meter.set_value(msg['level'])
            mode = 'Scanning…' if msg['scanning'] else ('Stereo' if msg['stereo'] else 'Mono')
            self.info.set_label(f"{mode}  ·  Signal {msg['level']}%")
        return False

    def toggle(self):
        if self.proc:
            self.stop('Stopped')
            return
        self.cancel_timer()
        self.serial = 0
        self.info.set_label('Tuning…')
        self.proc = subprocess.Popen([sys.executable, Path(__file__).with_name('radio.py'),
                                      str(self.channel)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True)
        threading.Thread(target=self.monitor, args=(self.proc,), daemon=True).start()
        self.controls(True)

    def stop(self, message):
        self.cancel_timer()
        if self.proc:
            proc, self.proc = self.proc, None
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
        self.controls(False)
        self.metadata()
        self.info.set_label(message)
        self.meter.set_value(0)
        self.persist()

    def close(self, *_):
        self.stop('Stopped')
        return False


if __name__ == '__main__':
    sys.exit(Radio().run(sys.argv))
