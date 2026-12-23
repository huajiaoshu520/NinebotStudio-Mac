#!/usr/bin/python3
"""Standalone TFT Studio preview bridge. Only local QEMU sockets are used.

    /usr/bin/python3 -u simulator.py <16 MiB NOR image> <session directory>

Give one UTF-8 JSON object per line on stdin. All controls are optional. An
empty mode means riding. EOF, {"quit":true}, SIGINT and SIGTERM stop QEMU.
A frame event always follows an atomic replacement of session/screen.png.
"""
import json
import os
from pathlib import Path
import select
import signal
import sys
import tempfile
import time
from collections import deque

sys.dont_write_bytecode = True
RESOURCES = Path(__file__).resolve().parent / "sim"
sys.path.insert(0, str(RESOURCES))
import font
from session import Session, encode_png

GEARS = {"E": 0, "A": 3, "C": 1, "F": 2, "D": 7, "S": 8, "X1": 4, "X2": 5}
KEYS = {1, 2, 3, 5, 6, 64, 1024}
DEFAULTS = dict(gear="A", mode="", speed=25, watts=0, soc=85, range=74, odo=16101,
                temp=24, front=2.4, rear=2.6, frontTemp=25, rearTemp=24,
                time="15:25", kw=False, ble=False, nitro=False, nos=100,
                charging=False, full=False, minutes=306)
LIMITS = dict(speed=(0,99.9), watts=(-3000,5000), soc=(0,100), range=(0,999),
              odo=(0,999999), temp=(-50,100), front=(0,9.9), rear=(0,9.9),
              frontTemp=(-40,125), rearTemp=(-40,125), nos=(0,100), minutes=(0,65534))
stopping = False


def stop(*_):
    global stopping
    stopping = True


def notify(event, **params):
    print(json.dumps(dict(event=event, **params), ensure_ascii=False), flush=True)


def update(current, request):
    if not isinstance(request, dict):
        raise ValueError("预览控制需要一行 JSON 对象")
    candidate = dict(current)
    for name in DEFAULTS:
        if name not in request:
            continue
        value = request[name]
        if name in LIMITS:
            lo, hi = LIMITS[name]
            if type(value) not in (int, float) or not lo <= value <= hi:
                raise ValueError(f"{name} 超出范围（{lo}–{hi}）")
            if name not in ("speed", "range", "odo", "front", "rear"):
                value = round(value)
        elif name == "gear":
            if not isinstance(value, str) or value.upper() not in GEARS:
                raise ValueError("不支持此挡位")
            value = value.upper()
        elif name == "mode":
            if type(value) is not str or value.upper() not in ("", "P", "R", "H"):
                raise ValueError("状态可选 P、R、H 或空串")
            value = value.upper()
        elif name == "time":
            try:
                hour, minute = map(int, value.split(":"))
                if not (0 <= hour < 24 and 0 <= minute < 60):
                    raise ValueError()
                value = f"{hour:02d}:{minute:02d}"
            except (ValueError, AttributeError):
                raise ValueError("时间应为 HH:mm")
        elif not isinstance(value, bool):
            raise ValueError(f"{name} 需要布尔值")
        candidate[name] = value
    key = request.get("key")
    if key is not None and (type(key) is not int or key not in KEYS):
        raise ValueError("不支持此按键")
    hold = request.get("hold", False)
    if type(hold) is bool:
        hold = .85 if hold else .22
    if type(hold) not in (float, int) or not .05 <= hold <= 3:
        raise ValueError("按键时长应为 0.05 到 3 秒")
    if "charging" in request and not request.get("full", False):
        candidate["full"] = False
    if request.get("full"):
        candidate["charging"] = True
    return candidate, key, hold


def apply(vm, values, previous):
    """Keep the user's riding values while the guest shows P, R, H or charging."""
    v = values
    plugged = v["charging"]
    mode = "" if plugged else v["mode"]
    moving = not (mode or plugged)
    speed = round(v["speed"]*10) if moving else 0
    if previous is None or speed != previous.get("_speed"):
        vm.send_frame(3, 0x6c, speed.to_bytes(2, "little"))
    if previous is None or v["temp"] != previous["temp"]:
        vm.send_frame(0x67, 0, bytes((1,2,2,1,1,3,1,v["temp"]+50)), source=9)
    vm.gear(GEARS[v["gear"]])
    vm.power_in_kw = v["kw"]
    vm.power_watts(v["watts"] if moving else 0)
    vm.clock(*map(int, v["time"].split(":")), 0)
    vm.nitro(v["nitro"] and moving and v["nos"] > 0, v["nos"])
    vm.tire_readings(v["front"], v["frontTemp"], v["rear"], v["rearTemp"])
    vm.indicators(mode=mode,ble=v["ble"])
    vm.readings(100 if v["full"] else v["soc"], v["range"], v["odo"],
                v["minutes"] if plugged and not v["full"] else 0)
    vm.charging(64 if v["full"] else 32 if plugged else 0)
    return dict(values, _speed=speed)


class Frames:
    def __init__(self, vm, target):
        self.vm = vm
        self.file = vm._run / "screen.ppm"
        self.target = target
        self.last = None
        self.png = None
        self.published = 0

    def capture(self, force=False):
        self.vm._monitor_call("screendump", filename=str(self.file), format="ppm")
        ppm = self.file.read_bytes()
        if not ppm.startswith(b"P6\n854 480\n255\n"):
            return False
        if ppm != self.last:
            self.png = encode_png(ppm)
            self.last = ppm
        elif not force and time.monotonic()-self.published < .15:
            return True
        with tempfile.NamedTemporaryFile(dir=self.target.parent, prefix=".preview-", delete=False) as f:
            stage = Path(f.name)
            try:
                f.write(self.png)
                f.close()
                os.replace(stage, self.target)
            finally:
                stage.unlink(missing_ok=True)
        self.published = time.monotonic()
        notify("frame")
        return True


def interact(vm, folder):
    frames = Frames(vm,folder/"screen.png")
    values = dict(DEFAULTS)
    previous = None
    pending = deque(maxlen=24)
    data = bytearray()
    parent = os.getppid()
    start = time.monotonic()
    next_frame = start
    settled = None
    activated = None
    ready = False
    log = vm._run/"ap.log"
    while not stopping and os.getppid() == parent:
        now = time.monotonic()
        if vm.error:
            raise RuntimeError(vm.error)
        if not vm.alive:
            reason = (vm._run/"qemu.log").read_text(errors="replace").strip().splitlines()
            raise RuntimeError("QEMU 已退出" + ("，" + reason[-1][:180] if reason else ""))
        if not ready and now-start > 25:
            raise RuntimeError("预览启动超时，请检查导入镜像是否匹配 TFT 2.5.15、2.5.17 或 2.6.2")
        if vm.powered and settled is None:
            trace = log.read_bytes() if log.is_file() else b""
            # Finishing video decoding is earlier than the first painted dashboard.
            if activated is None and (b"play end:" in trace or b"show_view_vehicle_info_view_after_cb" in trace or now-start >= 5.5):
                previous = apply(vm,values,None)
                activated = now
            if activated is not None and (b"a7 ready," in trace or now-activated>=6):
                settled = max(activated+1.4, now+.55)
        if activated is not None:
            if any(previous[k] != v for k,v in values.items()):
                previous = apply(vm,values,previous)
            if ready:
                while pending:
                    vm.button(*pending.popleft())
        if now >= next_frame:
            next_frame = now + .075
            if vm.powered and vm._qmp.exists():
                establishing = not ready and settled is not None and now>=settled
                try:
                    ok = frames.capture(force=establishing)
                except (FileNotFoundError, ConnectionRefusedError):
                    if ready:
                        raise
                    ok = False
                if ok and establishing:
                    ready = True
                    notify("ready")
        timeout = max(0,min(.08, next_frame-time.monotonic()))
        if not select.select([0],[],[],timeout)[0]:
            continue
        part = os.read(0,65536)
        if not part:
            break
        data.extend(part)
        if len(data)>1024*1024:
            raise ValueError("预览命令过长")
        while b"\n" in data:
            end = data.index(10)
            line = bytes(data[:end])
            del data[:end+1]
            if not line.strip():
                continue
            try:
                request = json.loads(line)
                if isinstance(request,dict) and request.get("quit") is True:
                    return
                values,key,hold = update(values, request)
                if key:
                    pending.append((key,hold))
            except (ValueError,UnicodeError) as exc:
                notify("error",message="预览命令无效，"+str(exc))


def main():
    if len(sys.argv) != 3:
        raise ValueError("用法为 simulator.py <16 MiB 镜像> <会话目录>")
    image = Path(sys.argv[1]).resolve()
    folder = Path(sys.argv[2]).resolve()
    if not image.is_file() or image.stat().st_size != 16*1024*1024:
        raise ValueError("预览需要 16 MiB 的导入镜像")
    if image == folder/"screen.png":
        raise ValueError("输入镜像不能与预览输出同名")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    exe=RESOURCES/"qemu-system-arm"
    if not os.access(exe,os.X_OK):
        raise RuntimeError("缺少可执行的 QEMU 模拟器")
    with tempfile.TemporaryDirectory(prefix="tft-font-",dir="/tmp") as work:
        nor = Path(work)/"preview.img"
        font.prepare(nor)
        vm = Session(exe,image,nor,"none")
        try:
            interact(vm,folder)
        finally:
            vm.close()


if __name__ == "__main__":
    for signum in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        signal.signal(signum,stop)
    try:
        main()
    except BrokenPipeError:
        pass
    except Exception as exc:
        try:
            notify("error",message="本地仪表预览失败，"+str(exc))
        except BrokenPipeError:
            pass
        sys.exit(1)
