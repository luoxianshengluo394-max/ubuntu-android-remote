#!/usr/bin/python3
"""GNOME 顶栏。只跟随指定的远控进程，不能开启远控。"""
import os
from pathlib import Path
from tunnel import launch
import sys

ROOT = Path(__file__).resolve().parent
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
from gi.repository import AyatanaAppIndicator3 as App, Gio, GLib, Gtk

STATUS = ROOT / 'runtime/status.txt'
STATES = {
    'starting': ('连接中', '正在建立加密隧道'),
    'waiting': ('等待手机', '已就绪，可以从 AVNC 连接'),
    'linked': ('已接入', '手机已接入，断开后继续等待'),
    'retry': ('重连中', '网络暂不可用，正在自动重试'),
}

def state_for(text):
    for prefix, state in [('正在连接','starting'), ('已就绪','waiting'),
                          ('手机已接入','linked'), ('尚未接入','retry')]:
        if text.startswith(prefix):
            return state
    return None

class Panel:
    def __init__(self, pid):
        self.pid = pid
        # pidfd 绑定这一轮启动，结束操作不会误伤下一轮。
        self.fd = os.pidfd_open(pid)
        GLib.io_add_watch(self.fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, self.finish)
        self.indicator = App.Indicator.new('ubuntu-android-remote', 'video-display-symbolic',
                                          App.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_title('手机远控')
        self.menu = Gtk.Menu()
        self.heading = Gtk.MenuItem(label='远控已开启 · 登录后自动恢复')
        self.detail = Gtk.MenuItem()
        for item in (self.heading, self.detail):
            item.set_sensitive(False)
            self.menu.append(item)
        self.menu.append(Gtk.SeparatorMenuItem())
        stop = Gtk.MenuItem(label='关闭远控…')
        stop.connect('activate', self.confirm)
        self.menu.append(stop)
        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        self.current = None
        self.message = None
        self.dialog = None
        self.monitor = Gio.File.new_for_path(str(STATUS)).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect('changed', self.refresh)
        # GNOME 要在托盘注册完成后才能接收可选的文字标签信号。
        self.label_ready = False
        self.refresh()
        GLib.timeout_add(700, self.enable_label)

    def enable_label(self):
        self.label_ready = True
        if self.current:
            self.indicator.set_label('远控 · ' + self.label, '')
        return GLib.SOURCE_REMOVE

    def refresh(self, *_):
        try:
            text = STATUS.read_text().strip()
        except OSError:
            return
        # 文件刚截断时会短暂为空，等本次写入完成。
        if not text:
            return
        state = state_for(text)
        if text == self.message:
            return
        self.message = text
        self.current = state
        if state is None:
            self.indicator.set_status(App.IndicatorStatus.PASSIVE)
            return
        label, detail = STATES[state]
        if state == 'linked':
            for kind in ('IPv6 直连', 'P2P 直连', 'VPS 中继', 'SSH 中继'):
                if kind in text:
                    label = kind
                    break
        self.label = label
        self.detail.set_label(text if state in ('linked', 'waiting') else detail)
        self.indicator.set_icon_full(str(ROOT / 'icons' / (state + '.svg')), detail)
        if self.label_ready:
            self.indicator.set_label('远控 · ' + label, '')
        self.indicator.set_status(App.IndicatorStatus.ACTIVE)

    def confirm(self, *_):
        if self.dialog:
            self.dialog.present()
            return
        self.dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION,
                                        text='关闭远控？')
        self.dialog.set_title('手机远控')
        self.dialog.format_secondary_text('手机将断开，电脑停止等待。下次登录保持关闭，直到你点击「开启远控」。')
        self.dialog.add_button('继续运行', Gtk.ResponseType.CANCEL)
        self.dialog.add_button('关闭远控', Gtk.ResponseType.OK)
        self.dialog.set_default_response(Gtk.ResponseType.CANCEL)
        self.dialog.connect('response', self.reply)
        self.dialog.present()

    def reply(self, dialog, response):
        dialog.destroy()
        self.dialog = None
        if response == Gtk.ResponseType.OK:
            launch('stop',expected_pid=self.pid)

    def finish(self, *_):
        self.indicator.set_status(App.IndicatorStatus.PASSIVE)
        self.monitor.cancel()
        if self.dialog:
            self.dialog.destroy()
        Gtk.main_quit()
        return GLib.SOURCE_REMOVE

if __name__ == '__main__':
    try:
        panel = Panel(int(sys.argv[1]))
    except ProcessLookupError:
        sys.exit(0)
    Gtk.main()
