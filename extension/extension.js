// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
// Auralis - виджет верхней панели GNOME: живой спектр, сцены, объём, усиление и эффекты.
import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as Slider from 'resource:///org/gnome/shell/ui/slider.js';

const APP = 'io.github.vanserhii.Auralis', BUS = `${APP}.Service`, PATH = '/io/github/vanserhii/Auralis';
const COLORS = ['#1c9bff', '#2ee6a6', '#d9ff7a'], SLEEP = [15, 30, 60, 90];
const MINI = 'Auralis Mini';                   // то же имя, что в auralis/__init__.py
const V = Clutter.Orientation.VERTICAL, KINDS = ['wave', 'bars', 'orbit', 'ridge', 'lights', 'sparks'];
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);

/** Данные службы: состояние, команды и кадры спектра. */
class Link {
    constructor(onState, onFrame, onOsd) {
        this._onOsd = onOsd;
        this.s = null;
        this.bands = new Array(48).fill(0);
        this.active = false;
        this.loud = this.low = this.mid = this.high = 0;
        this._onState = onState;
        this._onFrame = onFrame;
        this._stop = new Gio.Cancellable();
        this.bus = Gio.DBus.session;
        this._sig = this.bus.signal_subscribe(BUS, BUS, 'Changed', PATH, null, Gio.DBusSignalFlags.NONE, (_c, _s, _p, _i, _n, v) => {
            if (!this.s)
                return;
            const d = JSON.parse(v.deepUnpack()[0]);
            if (d.quit) {                        // программу закрыли полностью: больше ничего не спрашиваем
                this.s = null;
                this.active = false;
                this.closed = true;
                this._onState();
                return;
            }
            this._stamp(d);
            if (d.osd) {
                this._onOsd(d.osd);
                return;
            }
            Object.assign(this.s, d);
            this._onState();
        });
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, BUS, Gio.BusNameWatcherFlags.NONE,
            () => this._send('GetState', null, r => {
                this.s = JSON.parse(r[0]);
                this.closed = false;
                this._stamp(this.s);
                this.call('shell', {on: true});
                this._onState();
            }),
            () => {
                this.s = null;
                this.active = false;
                this.bands.fill(0);
                this._onState();
            });
    }

    /** Служба сообщает, сколько осталось до сна; запоминаем сам миг. */
    _stamp(d) {
        if ('sleep' in d)
            this.sleepAt = d.sleep ? Date.now() + d.sleep.left * 1000 : 0;
    }

    _send(method, args, cb) {
        this.bus.call(BUS, PATH, BUS, method, args, null, Gio.DBusCallFlags.NO_AUTO_START, 3000, this._stop, (c, res) => {
            let out = null;
            try {
                out = c.call_finish(res).deepUnpack();
            } catch (e) {
                if (e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                    return;
            }
            if (out && cb)
                cb(out);
            else if (!out)
                this._busy = false;
        });
    }

    call(cmd, args = {}) {
        this._send('Call', new GLib.Variant('(ss)', [cmd, JSON.stringify(args)]));
    }

    set(key, value) {
        if (!this.s)
            return;
        this.s.params[key] = value;
        this._send('Set', new GLib.Variant('(a{sd})', [{[key]: value}]));
        this._onState();
    }

    frame() {
        if (!this.s || this._busy)
            return;
        this._busy = true;
        this._send('GetFrame', new GLib.Variant('(u)', [48]), r => {
            this._busy = false;
            const [sp, m] = r;
            this.active = m[9] > 0;
            let top = 0;
            for (let i = 0; i < 48; i++) {
                const v = sp[i] / 255, b = this.bands[i];
                this.bands[i] = b + (v - b) * (v > b ? .75 : .28);
                top = Math.max(top, this.bands[i]);
            }
            this.loud = top;
            const mean = (a, b) => this.bands.slice(a, b).reduce((x, y) => x + y, 0) / (b - a);
            this.low = mean(0, 12);
            this.mid = mean(12, 30);
            this.high = mean(30, 48);
            this._onFrame();
        });
    }

    destroy() {
        // служба снова покажет подсказки обычными уведомлениями
        this.bus.call(BUS, PATH, BUS, 'Call', new GLib.Variant('(ss)', ['shell', '{"on": false}']), null, Gio.DBusCallFlags.NO_AUTO_START, 1000, null, null);
        this._stop.cancel();
        this.bus.signal_unsubscribe(this._sig);
        Gio.bus_unwatch_name(this._watch);
    }
}

const Indicator = GObject.registerClass(
class AuralisIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(.5, 'Auralis', false);
        this._ext = ext;
        const dir = ['/usr/share/auralis/icons', `${ext.path}/icons`, `${ext.path}/../data/icons`].find(d => GLib.file_test(d, GLib.FileTest.IS_DIR));
        this._gicon = n => Gio.icon_new_for_string(`${dir}/${n}.svg`);
        const box = new St.BoxLayout({style_class: 'panel-status-indicators-box', y_align: Clutter.ActorAlign.CENTER});
        this._icon = new St.Icon({gicon: this._gicon('auralis-symbolic'), style_class: 'system-status-icon'});
        this._mini = new St.DrawingArea({width: 40, height: 18, y_align: Clutter.ActorAlign.CENTER, visible: false});
        this._mini.connect('repaint', a => this._paintMini(a));
        box.add_child(this._icon);
        box.add_child(this._mini);
        this.add_child(box);
        this._cells = {scene: {}, space: {}, fx: {}, sleep: {}};
        this._apps = {};
        this._later = new Set();                 // отложенные дела: при выключении виджета их нужно отменить
        this._grace = 0;
        this._seen = false;                      // видел ли виджет службу хоть раз
        this._build();
        this.link = new Link(() => this._sync(), () => this._frame(), o => this._osd(o));
        const open = this.menu.open.bind(this.menu), close = this.menu.close.bind(this.menu);
        this.menu.open = a => open(this._fx() ? a : BoxPointer.PopupAnimation.NONE);
        this.menu.close = a => close(this._fx() ? a : BoxPointer.PopupAnimation.NONE);
        this.menu.connect('open-state-changed', (_m, open) => {
            this._open = open;
            this._chips.visible = false;
            this._room();
            this._left();
            this._speed();
        });
        this._watchWindows();
        this._sync();
        this._speed();
    }

    // ───── содержимое ─────
    _build() {
        const item = new PopupMenu.PopupMenuSection();
        const pop = new St.BoxLayout({orientation: V, style_class: 'au-pop', x_expand: true});
        item.box.add_child(pop);
        this.menu.addMenuItem(item);

        const head = new St.BoxLayout({style_class: 'au-row', x_expand: true});
        this._orb = new St.Button({style_class: 'au-orb', child: new St.Icon({gicon: this._gicon('auralis-power-symbolic'), x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER}), can_focus: true, y_align: Clutter.ActorAlign.CENTER});
        this._orb.connect('clicked', () => {
            if (this.link.s)
                this.link.set('power', this.link.s.params.power > .5 ? 0 : 1);
            else
                this._launch();
        });
        const col = new St.BoxLayout({orientation: V, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._title = new St.Label({style_class: 'au-title'});
        this._sub = new St.Label({style_class: 'au-sub', opacity: 170});
        col.add_child(this._title);
        col.add_child(this._sub);
        head.add_child(this._orb);
        head.add_child(col);
        this._undo = this._round('auralis-undo-symbolic', () => this.link.call('undo'));
        this._clock = this._round('auralis-timer-symbolic', () => {
            this._chips.visible = !this._chips.visible;
            this._room();
        });
        head.add_child(this._undo);
        head.add_child(this._clock);
        pop.add_child(head);

        this._chips = new St.BoxLayout({style_class: 'au-grid', x_expand: true, visible: false});
        for (const m of [...SLEEP, 0]) {
            const b = this._cell('sleep', m, null, () => {
                this.link.call('sleep', {min: m});
                this._chips.visible = false;
                this._room();
            });
            b.add_style_class_name('au-chip');
            this._chips.add_child(b);
        }
        pop.add_child(this._chips);

        // щелчок по картине меняет её на следующую
        this._stage = new St.DrawingArea({x_expand: true, y_expand: true});
        this._stage.connect('repaint', a => this._paintStage(a));
        this._pic = new St.Button({style_class: 'au-stage', child: this._stage, x_expand: true, can_focus: true});
        this._pic.connect('clicked', () => {
            if (this.link.s)
                this.link.call('option', {key: 'panel_visual', value: KINDS[(KINDS.indexOf(this._kind()) + 1) % KINDS.length]});
        });
        pop.add_child(this._pic);
        this._pop = pop;

        this._body = new St.BoxLayout({orientation: V, style_class: 'au-pop', style: 'padding: 0;', x_expand: true});
        pop.add_child(this._body);
        this._vol = this._slider('auralis-speaker-symbolic', v => this.link.call('volume', {v: v * 150}), v => `${Math.round(v * 150)} %`);
        this._boost = this._slider('auralis-boost-symbolic', v => this.link.set('boost', v * 12), v => `+${(v * 12).toFixed(1)} ${this.link?.s?.labels.ui.db ?? 'dB'}`);

        this._appbox = new St.BoxLayout({orientation: V, style_class: 'au-apps', x_expand: true, visible: false});
        this._body.add_child(this._appbox);

        const row = new St.BoxLayout({style_class: 'au-grid', x_expand: true});
        for (const k of ['off', '3d', '51', '71'])
            row.add_child(this._cell('space', k, null, () => this.link.call('space', {mode: k})));
        this._body.add_child(row);
        this._scenes = new St.BoxLayout({orientation: V, style_class: 'au-grid', x_expand: true});
        this._body.add_child(this._scenes);
        const fx = new St.BoxLayout({style_class: 'au-grid', x_expand: true});
        for (const k of ['bass', 'fid', 'amb', 'night', 'voice']) {
            const c = this._cell('fx', k, null, () => this.link.set(`${k}.on`, this.link.s.params[`${k}.on`] > .5 ? 0 : 1));
            c.add_style_class_name('au-chip');
            fx.add_child(c);
        }
        this._body.add_child(fx);
        this._openBtn = new St.Button({style_class: 'au-cell au-open', x_expand: true, can_focus: true, label: 'Auralis'});
        this._openBtn.connect('clicked', () => this._launch());
        this._quitBtn = new St.Button({style_class: 'au-cell au-open', x_expand: true, can_focus: true, label: ''});
        this._quitBtn.connect('clicked', () => this.link.call('quit'));
        const foot = new St.BoxLayout({style_class: 'au-grid', x_expand: true});
        foot.layout_manager.homogeneous = true;
        foot.add_child(this._openBtn);
        foot.add_child(this._quitBtn);
        pop.add_child(foot);
    }

    _round(icon, cb) {
        const b = new St.Button({style_class: 'au-round', child: new St.Icon({gicon: this._gicon(icon), x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER}), can_focus: true, y_align: Clutter.ActorAlign.CENTER});
        b.connect('clicked', cb);
        return b;
    }

    /** Строка с ползунком. lead - что стоит слева вместо значка. */
    _slider(icon, cb, fmt, lead = null, parent = this._body) {
        const row = new St.BoxLayout({style_class: 'au-row', x_expand: true});
        const s = new Slider.Slider(0), l = new St.Label({style_class: 'au-num', y_align: Clutter.ActorAlign.CENTER});
        s.x_expand = true;
        s._sig = s.connect('notify::value', () => {
            l.text = fmt(s.value);
            if (this._quiet)
                return;
            s._t = GLib.get_monotonic_time();
            cb(s.value);
        });
        s.put = v => {
            if (GLib.get_monotonic_time() - (s._t ?? 0) < 400000)
                return;
            this._quiet = true;
            s.value = v;
            l.text = fmt(v);
            this._quiet = false;
        };
        if (lead)
            lead.forEach(w => row.add_child(w));
        else
            row.add_child(new St.Icon({gicon: this._gicon(icon), icon_size: 17, y_align: Clutter.ActorAlign.CENTER}));
        row.add_child(s);
        row.add_child(l);
        parent.add_child(row);
        s.row = row;
        return s;
    }

    // ───── громкость программ ─────
    /** Одна строка на программу, даже если у неё несколько потоков. Сначала те, что сейчас звучат. */
    _syncApps() {
        const by = new Map();
        for (const a of this.link.s.apps) {
            const g = by.get(a.name) ?? {name: a.name, icon: a, all: [], play: false, mute: true, vol: 0};
            g.all.push(a.id);
            g.play ||= !a.paused;
            g.mute &&= a.mute;
            g.vol = Math.max(g.vol, a.vol);
            by.set(a.name, g);
        }
        const list = [...by.values()].sort((a, b) => b.play - a.play).slice(0, this._low() ? 2 : 4), names = list.map(g => g.name).sort();
        if (names.join('\n') !== this._appKey) {        // пока набор тот же, строки не пересоздаются: ползунок не выскользнет из-под руки
            this._appKey = names.join('\n');
            this._appbox.destroy_all_children();
            this._apps = {};
            for (const g of list)
                this._apps[g.name] = this._appRow(g);
        }
        for (const g of list) {
            const r = this._apps[g.name];
            r.g = g;
            r.put(g.vol / 150);
            r.style = this._vol.style;
            r.row.opacity = g.mute ? 110 : g.play ? 255 : 170;
        }
        this._appbox.visible = list.length > 0;
    }

    _appRow(g) {
        const a = g.icon, app = Shell.AppSystem.get_default().lookup_app(`${a.app_id || a.bin}.desktop`), names = [a.icon, a.app_id, a.bin, g.name.toLowerCase().replaceAll(' ', '-')].filter(x => x);
        const icon = new St.Icon({gicon: app?.get_icon() ?? new Gio.ThemedIcon({names}), fallback_gicon: this._gicon('auralis-note-symbolic'), icon_size: 20});
        const b = new St.Button({style_class: 'au-app', child: icon, can_focus: true, accessible_name: g.name, y_align: Clutter.ActorAlign.CENTER});
        const l = new St.Label({text: g.name, style_class: 'au-appname', y_align: Clutter.ActorAlign.CENTER});
        l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        const s = this._slider(null, v => s.g.all.forEach(id => this.link.call('app_volume', {id, v: v * 150})), v => `${Math.round(v * 150)} %`, [b, l], this._appbox);
        s.accessible_name = g.name;
        b.connect('clicked', () => s.g.all.forEach(id => this.link.call('app_mute', {id, on: !s.g.mute})));
        return s;
    }

    // ───── таймер сна ─────
    _left() {
        const at = this.link?.sleepAt ?? 0, left = at ? Math.max(0, at - Date.now()) / 1000 : 0, s = this.link?.s, t = left > 0 ? ` · ${left > 60 ? `${Math.ceil(left / 60)} ${s.labels.ui.min}` : `0:${String(Math.floor(left)).padStart(2, '0')}`}` : '';
        const text = s ? [s.device.name || s.labels.ui.nodev, s.device.bat >= 0 && s.device.bat !== null ? `${s.device.bat} %` : '', s.duck?.length ? s.labels.ui.calm : ''].filter(x => x).join(' · ') + t : '';
        if (this._sub.text !== text)
            this._sub.text = text;
    }

    // ───── мини-окно поверх остальных ─────
    _watchWindows() {
        this._wins = global.display.connect('window-created', () => {
            for (const ms of [120, 700, 2000]) {
                const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
                    this._later.delete(id);
                    this._pin();
                    return GLib.SOURCE_REMOVE;
                });
                this._later.add(id);
            }
        });
    }

    _pin() {
        const on = this.link?.s?.options.mini_top;
        if (on === undefined)
            return;
        for (const a of global.get_window_actors()) {
            const w = a.meta_window;
            if (w?.get_title() === MINI && (w.get_wm_class() === APP || w.get_gtk_application_id?.() === APP) && w.is_above() !== on)
                on ? w.make_above() : w.unmake_above();
        }
    }

    _cell(group, key, icon, cb) {
        const box = new St.BoxLayout({orientation: V, x_expand: true, style: 'spacing: 5px;'});
        if (icon)
            box.add_child(new St.Icon({gicon: this._gicon(icon), x_align: Clutter.ActorAlign.CENTER}));
        const l = new St.Label({x_align: Clutter.ActorAlign.CENTER, x_expand: true});
        box.add_child(l);
        const b = new St.Button({style_class: 'au-cell', child: box, x_expand: true, can_focus: true});
        b.lab = l;
        b.connect('clicked', cb);
        this._cells[group][key] = b;
        return b;
    }

    _osd(o) {
        Main.osdWindowManager.showAll(this._gicon(o.icon), o.label, o.level ?? undefined, 1);
    }

    _launch() {
        this.menu.close();
        const app = Shell.AppSystem.get_default().lookup_app(`${APP}.desktop`);
        if (app)
            app.activate();
    }

    // ───── состояние ─────
    _fx() {
        const s = this.link?.s;
        return (s?.options.panel_effects ?? true) && !s?.save?.on;
    }

    /** Невысокий экран: меню должно поместиться целиком. */
    _low() {
        const m = Main.layoutManager.primaryMonitor;
        return !!m && m.height / St.ThemeContext.get_for_stage(global.stage).scale_factor < 900;
    }

    /** Пока открыт выбор времени, он занимает место картины: меню не прыгает по высоте. */
    _room() {
        this._pic.visible = this._fx() && !this._chips.visible;
    }

    _kind() {
        const o = this.link?.s?.options, k = o?.panel_visual;
        return KINDS.includes(k) ? k : KINDS.includes(o?.visual) ? o.visual : 'wave';
    }

    _mark(b, on) {
        const [r, g, bl] = this._pal[1].map(x => Math.round(x * 255));
        b.style = on ? `background-color: rgba(${r},${g},${bl},.32); box-shadow: inset 0 0 0 1.5px rgb(${r},${g},${bl});` : null;
    }

    _sync() {
        const s = this.link?.s;
        this._pal = (s?.colors ?? COLORS).map(hex);
        this._body.visible = !!s;
        const fx = this._fx();
        this._room();
        if (fx)
            this._pop.remove_style_class_name('au-still');
        else
            this._pop.add_style_class_name('au-still');
        if (!s) {
            this._title.text = 'Auralis';
            this._sub.text = '';
            this._undo.visible = this._clock.visible = this._chips.visible = false;
            this._orb.style = 'background-color: rgba(128,150,165,.25);';
            this._mini.visible = false;
            this._icon.visible = true;
            this._icon.opacity = 120;
            this._speed(0);
            this._gone();
            return;
        }
        this._later.delete(this._grace);
        if (this._grace)
            GLib.source_remove(this._grace);
        this._grace = 0;
        this.visible = true;
        this._seen = true;
        const ui = s.labels.ui, on = s.params.power > .5 && s.options.enabled, [a, b] = [this._pal[0], this._pal[1]].map(c => `rgb(${c.map(x => Math.round(x * 255)).join(',')})`);
        this._icon.opacity = on ? 255 : 120;
        this._title.text = on ? s.labels.scenes[s.scene] ?? ui.custom : ui.off;
        this._left();
        this._undo.visible = s.undo[0] > 0;
        this._undo.accessible_name = ui.undo;
        this._clock.visible = true;
        this._clock.accessible_name = ui.sleep;
        this._mark(this._clock, !!s.sleep);
        for (const [m, c] of Object.entries(this._cells.sleep)) {
            c.lab.text = m > 0 ? `${m} ${ui.min}` : ui.stop;
            c.visible = m > 0 || !!s.sleep;
            this._mark(c, m > 0 && s.sleep?.min === Number(m));
        }
        this._pin();
        this._openBtn.label = ui.open;
        this._quitBtn.label = ui.quit;
        this._orb.style = on ? `${fx ? `background-gradient-direction: vertical; background-gradient-start: ${b}; background-gradient-end: ${a};` : `background-color: ${b};`} color: #06222b;` : 'background-color: rgba(128,150,165,.25);';
        this._vol.style = this._boost.style = `-barlevel-active-background-color: ${b};`;
        this._vol.put(s.volume.v / 150);
        this._boost.put(s.params.boost / 12);
        this._syncApps();
        for (const [k, c] of Object.entries(this._cells.space)) {
            c.lab.text = ui.space[k];
            this._mark(c, s.space === k);
        }
        for (const [k, c] of Object.entries(this._cells.fx)) {
            c.lab.text = ui.fx[k];
            this._mark(c, s.params[`${k}.on`] > .5);
        }
        const ids = s.scenes.slice(0, 12).map(x => x.id).join('|');
        if (ids !== this._ids) {
            this._ids = ids;
            this._scenes.destroy_all_children();
            this._cells.scene = {};
            let row;
            s.scenes.slice(0, 12).forEach((x, i) => {
                if (i % 4 === 0) {
                    row = new St.BoxLayout({style_class: 'au-grid', x_expand: true});
                    row.layout_manager.homogeneous = true;
                    this._scenes.add_child(row);
                }
                row.add_child(this._cell('scene', x.id, x.icon, () => this.link.call('scene', {id: x.id})));
            });
        }
        for (const [k, c] of Object.entries(this._cells.scene)) {
            c.lab.text = s.labels.scenes[k] ?? '';
            this._mark(c, s.scene === k);
        }
        this._frame();
    }

    _frame() {
        const s = this.link?.s, live = !!s && this.link.active && this.link.loud > .02 && s.params.power > .5 && s.options.panel_spectrum && this._fx();
        if (this._mini.visible !== live) {
            this._mini.visible = live;
            this._icon.visible = !live;
        }
        if (live)
            this._mini.queue_repaint();
        if (this._open && this._fx())
            this._stage.queue_repaint();
        if (this._open && this.link?.sleepAt)
            this._left();
        const fast = !s || !this._fx() ? 0 : this._open ? 33 : this.link?.active && s?.options.panel_spectrum ? 50 : 1000;
        if (fast !== this._rate)
            this._speed(fast);
    }

    /** Службы нет. Закрыли сами - значок исчезает сразу, иначе ждём: при обновлении она вернётся через секунду. */
    _gone() {
        const hide = () => {
            this.menu.close(BoxPointer.PopupAnimation.NONE);
            this.visible = false;
        };
        if (this.link?.closed || !this._seen) {
            hide();
            return;
        }
        if (this._grace)
            return;
        this._grace = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 5000, () => {
            this._later.delete(this._grace);
            this._grace = 0;
            hide();
            return GLib.SOURCE_REMOVE;
        });
        this._later.add(this._grace);
    }

    _speed(ms = !this.link?.s || !this._fx() ? 0 : this._open ? 33 : 1000) {
        this._rate = ms;
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        if (!ms)                                 // без эффектов виджет ждёт сигналов службы и сам ничего не опрашивает
            return;
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, ms, () => {
            this.link.frame();
            return GLib.SOURCE_CONTINUE;
        });
    }

    // ───── рисование ─────
    _col(t) {
        const p = this._pal, k = Math.max(0, Math.min(1, t)) * 2, i = k < 1 ? 0 : 1, f = k - i;
        return p[i].map((x, j) => x + (p[i + 1][j] - x) * f);
    }

    _bar(cr, x, y, w, h) {
        const r = Math.min(w, h) / 2;
        cr.newSubPath();
        cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
        cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
        cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
        cr.arc(x + r, y + r, r, Math.PI, 1.5 * Math.PI);
        cr.closePath();
        cr.fill();
    }

    _paintMini(area) {
        const cr = area.get_context(), [w, h] = area.get_surface_size(), n = 9, st = w / n;
        for (let i = 0; i < n; i++) {
            const v = Math.max(...this.link.bands.slice(i * 5, i * 5 + 5)), bh = Math.max(st * .6, h * Math.pow(v, 1.4));
            cr.setSourceRGBA(...this._col(i / (n - 1)), 1);
            this._bar(cr, i * st + st * .2, (h - bh) / 2, st * .6, bh);
        }
        cr.$dispose();
    }

    _paintStage(area) {
        const cr = area.get_context(), [w, h] = area.get_surface_size();
        const t = GLib.get_monotonic_time() / 1e6, kind = this._kind(), dt = Math.min(.1, t - (this._seenAt ?? t));
        this._seenAt = t;
        if (kind !== this._pic1) {                // щелчок: прежняя картина тает, новая проступает
            [this._pic0, this._pic1, this._picAt] = [this._pic1, kind, t];
            this._rows = null;
            this._dots = [];
        }
        const k = (t - this._picAt) / .5, fade = this._pic0 && k < 1 && (this.link?.s?.options.visual_fade ?? true);
        for (const [name, a] of fade ? [[this._pic0, 1 - k], [kind, k]] : [[kind, 1]]) {
            cr.save();
            if (fade)
                cr.pushGroup();
            this[`_${name}`](cr, w, h, t, dt);
            if (fade) {
                cr.popGroupToSource();
                cr.paintWithAlpha(a * a * (3 - 2 * a));
            }
            cr.restore();
        }
        cr.$dispose();
    }

    /** Громкость частоты в точке u от 0 до 1, сглаженная по соседям. */
    _at(u) {
        const b = this.link?.bands, x = Math.max(0, Math.min(1, u)) * 43 + 1, i = Math.floor(x), f = x - i;
        if (!b)
            return 0;
        const g = j => ((b[Math.max(0, j - 1)] ?? 0) + 2 * (b[j] ?? 0) + (b[Math.min(47, j + 1)] ?? 0)) / 4;
        return g(i) + (g(i + 1) - g(i)) * f;
    }

    /** Гребни: прошлые мгновения уходят вдаль, ближний закрывает дальние. */
    _ridge(cr, w, h, t, dt) {
        const N = 30, R = 10, now = Array.from({length: N + 1}, (_x, j) => Math.pow(this._at(j / N), 1.25) * Math.min(1, Math.sin(Math.PI * j / N) * 2.2));
        this._rows ??= Array.from({length: R + 1}, () => now.map(v => v * .5));
        this._run = (this._run ?? 0) + dt / .11;
        if (this._run >= 1) {
            this._run %= 1;
            this._rows.pop();
            this._rows.unshift(now);
        }
        for (let i = R; i >= 0; i--) {
            const z = i ? (i - 1 + this._run) / R : 0, row = i ? this._rows[i - 1] : now, sc = 1 - .36 * z, y0 = h * (.90 - .46 * z), x0 = w / 2 * (1 - sc * .94), ww = w * sc * .94, amp = h * .50 * sc, a = (1 - z) * (1 - z) * .9 + .1 * (1 - z);
            const p = row.map((v, j) => [x0 + ww * j / N, y0 - amp * v - h * .012 * Math.sin(Math.PI * j / N) * (1 + Math.sin(j * .5 + t + i))]);
            const line = () => {
                cr.moveTo(...p[0]);
                for (let j = 0; j < N; j++) {
                    const q = p[Math.max(0, j - 1)], b = p[j], c = p[j + 1], d = p[Math.min(N, j + 2)];
                    cr.curveTo(b[0] + (c[0] - q[0]) / 6, b[1] + (c[1] - q[1]) / 6, c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0], c[1]);
                }
            };
            line();
            cr.lineTo(p[N][0], y0 + 2);
            cr.lineTo(p[0][0], y0 + 2);
            cr.closePath();
            cr.setOperator(Cairo.Operator.DEST_OUT);
            cr.setSourceRGBA(0, 0, 0, 1);
            cr.fillPreserve();
            cr.setOperator(Cairo.Operator.OVER);
            cr.setSource(this._fade(w, .13 * a));
            cr.fill();
            line();
            cr.setLineWidth(1.1 + .7 * (1 - z));
            cr.setSource(this._fade(w, a));
            cr.stroke();
        }
    }

    /** Северный свет: два занавеса, высота складок идёт за частотами. */
    _lights(cr, w, h, t) {
        const n = Math.round(w / 3), st = w / n;
        cr.setAntialias(Cairo.Antialias.NONE);
        for (let l = 1; l >= 0; l--) {
            for (let i = 0; i < n; i++) {
                const u = (i + .5) / n, edge = Math.min(1, Math.sin(Math.PI * u) * 2), k0 = 5 - l * 1.2;
                const q = Math.min(1, this._at(u) * 1.25), f = .5 + .5 * Math.sin(u * k0 * 4 + t * (.5 + .2 * l) + 2.2 * Math.sin(u * k0 + t * .2 + l * 2));
                const y = h * (.90 - .12 * l) + h * .05 * Math.sin(u * k0 + t * .4 + l * 1.7), len = h * (.26 + .60 * q) * (.75 + .25 * f), a = (.30 + .62 * q) * (.4 + .6 * f) * edge * (l ? .7 : .95);
                const g = new Cairo.LinearGradient(0, y + h * .04, 0, y - len), c0 = this._col(.18 + .62 * u + .1 * l), c1 = this._col(l ? 1 - .5 * u : .55 * u);
                g.addColorStopRGBA(0, ...c0, 0);
                g.addColorStopRGBA(.10, ...c0, a);
                g.addColorStopRGBA(.5, ...c0.map((x, j) => (x + c1[j]) / 2), a * .42);
                g.addColorStopRGBA(1, ...c1, 0);
                cr.setSource(g);
                cr.rectangle(i * st, y - len, st, len + h * .04);
                cr.fill();
            }
        }
    }

    /** Искры: чем громче частота, тем чаще и выше они взлетают. */
    _sparks(cr, w, h, t, dt) {
        const base = h * .94, dots = this._dots;
        for (let i = 0; i < 24; i++) {
            const u = (i + .5) / 24, q = this._at(u), x = (.06 + .88 * u) * w, r = w / 15, a = (.06 + .42 * q) * Math.min(1, Math.sin(Math.PI * u) * 1.6);
            const g = new Cairo.RadialGradient(0, 0, 0, 0, 0, r), c = this._col(u);
            g.addColorStopRGBA(0, ...c, a * .6);
            g.addColorStopRGBA(1, ...c, 0);
            cr.save();
            cr.translate(x, base);
            cr.scale(1, .3 + 1.1 * q);
            cr.setSource(g);
            cr.arc(0, 0, r, 0, 2 * Math.PI);
            cr.fill();
            cr.restore();
            if (dots.length < 70 && Math.random() < dt * (.25 + 7 * q * q))
                dots.push({u: u + (Math.random() - .5) / 24, y: 0, v: .40 + .95 * q + .3 * Math.random(), life: 1, r: .9 + 1.3 * Math.random() * (.5 + q), p: Math.random() * 6});
        }
        for (const d of dots) {
            d.life -= dt / 1.5;
            d.v *= 1 - .9 * dt;
            d.y += d.v * dt * .75;
            const x = (.06 + .88 * d.u) * w + Math.sin(t * 1.4 + d.p) * 4, y = base - d.y * h, a = Math.max(0, Math.min(1, d.life * 1.6)) * Math.min(1, d.y * 14), c = this._col(d.u);
            const halo = new Cairo.RadialGradient(x, y, 0, x, y, d.r * 4.5), tail = new Cairo.LinearGradient(0, y, 0, y + 5 + d.v * 14);
            halo.addColorStopRGBA(0, ...c, a * .5);
            halo.addColorStopRGBA(.4, ...c, a * .15);
            halo.addColorStopRGBA(1, ...c, 0);
            cr.setSource(halo);
            cr.arc(x, y, d.r * 4.5, 0, 2 * Math.PI);
            cr.fill();
            tail.addColorStopRGBA(0, ...c, a * .6);
            tail.addColorStopRGBA(1, ...c, 0);
            cr.setSource(tail);
            cr.moveTo(x - d.r * .8, y);
            cr.lineTo(x + d.r * .8, y);
            cr.lineTo(x, y + 5 + d.v * 14);
            cr.closePath();
            cr.fill();
            cr.setSourceRGBA(...c, a);
            cr.arc(x, y, d.r, 0, 2 * Math.PI);
            cr.fill();
        }
        this._dots = dots.filter(d => d.life > 0);
    }

    _bars(cr, w, h) {
        const n = 36, pad = 14, st = (w - 2 * pad) / n, base = h * .74;
        for (let i = 0; i < n; i++) {
            const v = this.link ? this.link.bands[Math.floor(i * 48 / n)] : 0, bh = Math.max(3, (h * .62) * Math.pow(v, 1.3)), x = pad + i * st + st * .2, c = this._col(i / n);
            cr.setSourceRGBA(...c, 1);
            this._bar(cr, x, base - bh, st * .6, bh);
            cr.setSourceRGBA(...c, .22);
            this._bar(cr, x, base + 3, st * .6, Math.max(2, bh * .28));
        }
    }

    /** Цвета палитры слева направо: края прозрачные, чтобы линия таяла у границ. */
    _fade(w, a) {
        const g = new Cairo.LinearGradient(0, 0, w, 0);
        for (const [x, k] of [[0, 0], [.16, 1], [.5, 1], [.84, 1], [1, 0]])
            g.addColorStopRGBA(x, ...this._col(x), a * k);
        return g;
    }

    /** Лента: пара зеркальных кривых с общими концами. Низкие, средние и высокие частоты качают каждая свою. */
    _wave(cr, w, h, t) {
        const l = this.link, N = 28, mid = h / 2;
        [[l?.low ?? 0, 1.5, .9, .95], [l?.mid ?? 0, 2.3, -1.25, .80], [l?.high ?? 0, 3.4, 1.7, .62]].forEach(([e, f, sp, hi], i) => {
            const amp = h * (.05 + .46 * hi * Math.min(1, Math.pow(e, .8) * 1.35)), top = [], low = [];
            for (let j = 0; j <= N; j++) {
                const x = j / N, env = Math.pow(Math.sin(Math.PI * x), 1.6), p = x * f * 2 * Math.PI + t * sp + i * 1.9;
                const y = Math.sin(p) * .72 + Math.sin(p * .53 - t * .7) * .28, d = .34 + .16 * Math.sin(p * .8 + 1);
                top.push([x * w, mid - amp * env * (y + d)]);
                low.push([x * w, mid - amp * env * (y - d) * .82]);
            }
            const path = (q, start) => {
                if (start)
                    cr.moveTo(...q[0]);
                for (let j = 0; j < N; j++) {
                    const a = q[Math.max(0, j - 1)], b = q[j], c = q[j + 1], d = q[Math.min(N, j + 2)];
                    cr.curveTo(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0], c[1]);
                }
            };
            path(top, true);
            path([...low].reverse(), false);
            cr.closePath();
            cr.setSource(this._fade(w, .20));
            cr.fill();
            path(low, true);
            cr.setLineWidth(1);
            cr.setSource(this._fade(w, .45));
            cr.stroke();
            path(top, true);
            cr.setLineWidth(5);
            cr.setSource(this._fade(w, .16));
            cr.strokePreserve();
            cr.setLineWidth(1.8);
            cr.setSource(this._fade(w, 1));
            cr.stroke();
        });
    }

    _orbit(cr, w, h, t) {
        const l = this.link, n = 48, cx = w / 2, cy = h / 2, r0 = h * (.22 + .03 * (l?.low ?? 0)), len = h * .27;
        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setLineWidth(2.4);
        for (let i = 0; i < n; i++) {
            const k = i < n / 2 ? i * 2 : (n - 1 - i) * 2, v = Math.pow(l?.bands[Math.min(47, k)] ?? 0, 1.2), a = i / n * 2 * Math.PI - Math.PI / 2 + t * .12, r = r0 + 3;
            cr.setSourceRGBA(...this._col(k / 47), .95);
            cr.moveTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r);
            cr.lineTo(cx + Math.cos(a) * (r + .5 + len * v), cy + Math.sin(a) * (r + .5 + len * v));
            cr.stroke();
        }
        cr.setLineWidth(1);
        for (let i = 1; i < 5; i++) {              // круги расходятся в стороны и тают
            const k = (i + t * .35 % 1) / 5, e = Math.min(1, (l?.loud ?? 0) * 1.2);
            for (const s of [0, Math.PI]) {
                cr.setSourceRGBA(...this._col(k), .5 * (1 - k) * (.25 + .75 * e));
                cr.newSubPath();
                cr.arc(cx, cy, h * .5 + k * (w / 2 - h * .5), s - .42, s + .42);
                cr.stroke();
            }
        }
        cr.setSourceRGBA(...this._col(.4), .20 + .5 * (l?.low ?? 0));
        cr.newSubPath();
        cr.arc(cx, cy, r0 * .62, 0, 2 * Math.PI);
        cr.fill();
    }

    destroy() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this._later.forEach(id => GLib.source_remove(id));
        this._later.clear();
        global.display.disconnect(this._wins);
        this.link.destroy();
        super.destroy();
    }
});

export default class AuralisExtension extends Extension {
    enable() {
        this._ind = new Indicator(this);
        Main.panel.addToStatusArea(this.uuid, this._ind);
    }

    disable() {
        this._ind?.destroy();
        this._ind = null;
    }
}
