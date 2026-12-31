# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""かんたん起動版: コマンドを打たずに、画面だけで機材をつないで遊ぶ。

    brainpuppet            (何も付けずに起動すると、これが開きます)
    brainpuppet start

画面(web/launcher.html)の流れ:
  1. 機材を選ぶ(機材なし / Muse / OpenBCI Cyton / Arduino の筋電セット)
  2. 装着を確かめる(脳波の電極、または筋電センサー)
  3. 調整(キャリブレーション)
  4. 合図と反応を結び付ける(使えない合図は選べない)
  5. 遊ぶ(ボクシング / 自由に試す / 配信用)

設定や調整の結果は、利用者のフォルダ(~/.brainpuppet)に機材ごとに保存します。
"""
from __future__ import annotations

import glob
import json
import os
import re
import socket
import sys

from .hub import Hub
from .sources import Source, open_source

HOME = os.path.abspath(os.path.expanduser(os.environ.get("BRAINPUPPET_HOME") or "~/.brainpuppet"))


class IdleSource(Source):
    """まだ何もつないでいない状態。"""

    kind = "idle"
    name = "未接続"
    fs = 250
    eeg_names: list = []
    emg_names: list = []
    has_accel = False

    def start(self):
        self.status = "idle"

    def read(self):
        return None


def has_brainflow() -> bool:
    try:
        import brainflow  # noqa: F401
        return True
    except ImportError:
        return False


def serial_ports() -> list[dict]:
    """つながっているシリアルポート(Arduino・Cyton のドングルなど)。"""
    try:
        from serial.tools import list_ports
        out = []
        for p in list_ports.comports():
            desc = " ".join(x for x in (p.description, p.manufacturer or "") if x and x != "n/a")
            known_vid = getattr(p, "vid", None) in (0x2341, 0x2A03, 0x1A86, 0x10C4)  # Arduino・互換機の USB
            usb = bool(re.search(r"usb", desc, re.I)) and not re.search(r"bluetooth", desc, re.I)
            out.append({"port": p.device, "label": f"{p.device}  {desc}".strip(),
                        "arduino": known_vid or usb or bool(re.search(r"arduino|ch340|usb-serial|wch|cp210", desc, re.I)),
                        "ftdi": "ftdi" in desc.lower() or "ft231" in desc.lower()})
        return out
    except ImportError:
        pass
    pats = ["/dev/ttyACM*", "/dev/ttyUSB*", "/dev/cu.usbmodem*", "/dev/cu.usbserial*", "/dev/cu.wchusbserial*"]
    return [{"port": p, "label": p, "arduino": "ACM" in p or "usbmodem" in p or "wch" in p, "ftdi": "usbserial" in p}
            for pat in pats for p in sorted(glob.glob(pat))]


def devices() -> list[dict]:
    bf = has_brainflow()
    need_bf = "" if bf else "BrainFlow が入っていません(pip install brainflow)"
    need_serial = "" if (os.name != "nt" or _has_pyserial()) else "pyserial が入っていません(pip install pyserial)"
    return [
        {"id": "keyboard", "label": "機材なし", "sub": "キーボードとダミーの信号で試す", "icon": "keyboard",
         "missing": "", "signals": ["eeg", "emg", "accel"]},
        {"id": "muse", "label": "Muse 2 / Muse S", "sub": "頭にかぶる脳波計", "icon": "headband",
         "missing": need_bf, "signals": ["eeg", "accel"],
         "models": [{"id": "MUSE_2_BOARD", "label": "Muse 2"}, {"id": "MUSE_S_BOARD", "label": "Muse S"}]},
        {"id": "cyton", "label": "OpenBCI Cyton", "sub": "8ch。腕にも貼れば拳も使える", "icon": "board",
         "missing": need_bf, "signals": ["eeg", "accel", "emg?"], "needs_port": True},
        {"id": "arduino", "label": "筋電セット", "sub": "Arduino＋腕に貼る筋電センサー", "icon": "arm",
         "missing": need_serial, "signals": ["emg"], "needs_port": True},
    ]


def _has_pyserial() -> bool:
    try:
        import serial  # noqa: F401
        return True
    except ImportError:
        return False


def make_source(msg: dict) -> tuple[Source, str]:
    """画面で選んだ機材から、ソースと保存用の名前(機材ごとのフォルダ名)を作る。"""
    dev = msg.get("device")
    port = (msg.get("port") or "").strip()
    if dev == "keyboard":
        return open_source("dummy"), "keyboard"
    if dev == "muse":
        model = msg.get("model") or "MUSE_2_BOARD"
        return open_source(model), model.lower()
    if dev == "cyton":
        if not port:
            raise ValueError("Cyton のドングルのポートを選んでください")
        emg = [int(c) for c in msg.get("emg") or []]
        return open_source("CYTON_BOARD", serial_port=port, emg_channels=emg or None), "cyton"
    if dev == "arduino":
        if not port:
            raise ValueError("Arduino のポートを選んでください")
        return open_source("arduino:" + port), "arduino"
    raise ValueError(f"知らない機材です: {dev}")


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w\-]+", "_", str(name)).strip("_")
    return name[:60] or "config"


class Launcher:
    """Hub に「機材を選ぶ」「設定を保存する」を足す。"""

    def __init__(self, hub: Hub, home: str = HOME):
        self.hub = hub
        self.home = home
        self.device: dict = {}
        os.makedirs(os.path.join(home, "configs"), exist_ok=True)
        hub.handlers.append(self.handle)
        for f in glob.glob(os.path.join(home, "configs", "*.json")):
            self._route(f)

    def _route(self, path):
        rel = os.path.relpath(path, self.home).replace(os.sep, "/")
        self.hub.server.routes["/user/" + rel] = path
        return "/user/" + rel

    def info(self) -> dict:
        from . import __version__
        configs = sorted(os.path.splitext(os.path.basename(f))[0]
                         for f in glob.glob(os.path.join(self.home, "configs", "*.json")))
        last = {}
        try:
            with open(os.path.join(self.home, "last_device.json"), encoding="utf-8") as f:
                last = json.load(f)
        except (OSError, ValueError):
            pass
        return {"type": "launcher", "version": __version__, "devices": devices(), "ports": serial_ports(),
                "home": self.home, "configs": configs, "device": self.device, "last": last}

    async def handle(self, msg: dict):
        cmd = msg.get("cmd")
        b = self.hub.broadcast
        if cmd == "launcher":
            await b(self.info())
        elif cmd == "robot_start":
            await self._robot_stop()
            if self.device.get("id") != "arduino":
                await b({"type": "robot", "running": False, "error": "ロボットアームは、筋電セット(Arduino)をつないだときに使えます"})
                return
            from .hub import WEB_DIR
            from .rules import Rules
            try:
                Rules(self.hub, path=os.path.join(WEB_DIR, "configs", "arm.json"))
            except Exception as e:
                await b({"type": "robot", "running": False, "error": f"動かせませんでした: {e}"})
                return
            await b({"type": "robot", "running": True, "error": ""})
            await b({"type": "vrchat", "running": False, "error": ""})
            await b({"type": "vts", "running": False, "error": ""})
        elif cmd == "vrchat_start":               # VRChat に送る(どの機材でも使える。VRChat の OSC をオンにしておく)
            await self._robot_stop()
            from .hub import WEB_DIR
            from .rules import Rules
            try:
                Rules(self.hub, path=os.path.join(WEB_DIR, "configs", "vrchat.json"))
            except Exception as e:
                await b({"type": "vrchat", "running": False, "error": f"始められませんでした: {e}"})
                return
            await b({"type": "vrchat", "running": True, "error": ""})
            await b({"type": "robot", "running": False, "error": ""})
            await b({"type": "vts", "running": False, "error": ""})
        elif cmd == "vrchat_stop":
            await self._robot_stop()
            await b({"type": "vrchat", "running": False, "error": ""})
        elif cmd == "vts_start":                  # VTube Studio に送る(どの機材でも使える。VTube Studio の API をオンにしておく)
            await self._robot_stop()
            from .hub import WEB_DIR
            from .rules import Rules
            try:
                Rules(self.hub, path=os.path.join(WEB_DIR, "configs", "vtubestudio.json"))
            except Exception as e:
                await b({"type": "vts", "running": False, "error": f"始められませんでした: {e}"})
                return
            await b({"type": "vts", "running": True, "error": ""})
            await b({"type": "vrchat", "running": False, "error": ""})
            await b({"type": "robot", "running": False, "error": ""})
        elif cmd == "vts_stop":
            await self._robot_stop()
            await b({"type": "vts", "running": False, "error": ""})
        elif cmd == "robot_stop":
            await self._robot_stop()
            await b({"type": "robot", "running": False, "error": ""})
        elif cmd == "connect":
            await self._robot_stop()
            await self._all_stopped()
            try:
                src, slug = make_source(msg)
            except (ValueError, ImportError) as e:
                await b({"type": "connected", "ok": False, "error": str(e)})
                return
            folder = os.path.join(self.home, "devices", slug)
            os.makedirs(folder, exist_ok=True)
            ok = await self.hub.switch_source(src, calibration_file=os.path.join(folder, "calibration.json"),
                                              custom_file=os.path.join(folder, "custom_cues.json"))
            self.device = {"id": msg.get("device"), "slug": slug, "port": msg.get("port", "") if msg.get("device") in ("cyton", "arduino") else "",   # ポートを使わない機材に、前に選んだポートを付けない
                           "model": msg.get("model", ""), "emg": msg.get("emg") or []}
            if ok:
                self._remember()
            await b({"type": "connected", "ok": ok, "error": src.error, "device": self.device,
                     "calibrated": self.hub.calibrated})
        elif cmd == "disconnect":
            await self._robot_stop()
            await self._all_stopped()
            await self.hub.switch_source(IdleSource())
            self.device = {}
            await b({"type": "connected", "ok": False, "error": "", "device": {}})
        elif cmd == "save_config":
            name = _safe_name(msg.get("name", ""))
            path = os.path.join(self.home, "configs", name + ".json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(msg.get("config") or {}, f, ensure_ascii=False, indent=1)
            await b({"type": "saved", "name": name, "url": self._route(path)})
        elif cmd == "load_config":
            name = _safe_name(msg.get("name", ""))
            path = os.path.join(self.home, "configs", name + ".json")
            cfg = None
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    cfg = json.load(f)
            await b({"type": "config", "name": name, "config": cfg})

    async def _robot_stop(self):
        if self.hub.rules is not None:
            self.hub.rules.detach()

    async def _all_stopped(self):
        """機材を替えると送り先(ロボット・VRChat・VTube Studio)は止まるので、画面にも知らせる"""
        for kind in ("robot", "vrchat", "vts"):
            await self.hub.broadcast({"type": kind, "running": False, "error": ""})

    def _remember(self):
        with open(os.path.join(self.home, "last_device.json"), "w", encoding="utf-8") as f:
            json.dump(self.device, f, ensure_ascii=False)


def free_port(start: int = 8765) -> int:
    for port in range(start, start + 40):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def main(argv=None, open_browser: bool = True, port: int | None = None, home: str | None = None,
         duration: float | None = None, osc_in: int | None = 9100):
    port = port if port is not None else free_port()
    hub = Hub(IdleSource(), port=port, open_browser=open_browser, page="launcher.html", osc_in=osc_in,
              custom_file=None, verbose=True)
    launcher = Launcher(hub, home or HOME)
    print("brainpuppet かんたん起動版")
    print("ブラウザの画面で機材を選んでください。終わるときは、この窓を閉じるか Ctrl+C を押します。")
    if sys.platform == "win32":
        os.system("")              # Windows の黒い画面で色や \r を正しく出す
    hub.run(duration=duration)
    return launcher


if __name__ == "__main__":
    main()
