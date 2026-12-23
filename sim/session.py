"""Private vehicle UART and monitor for the local TFT emulator."""

import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import socket
import struct
import subprocess
import tempfile
from threading import Event, Thread
import time
import zlib

import tires


RIDE_TOPIC = 0
READINGS_TOPIC = 2
READING_WIDTHS = {0xA4F6D064: 8, 0xAC440AC5: 16, 0xDDAA7A89: 32, 0x179E08BC: 24}
RIDE_WIDTHS = {0x7E765289: 16, 0x7FF07632: 1, 0xCED8CD19: 4}
POWER_RATINGS = {0xCF64F87E: 2600, 0x1B019A97: 1300}
DEFAULT_READINGS = {0xA4F6D064: 100, 0xAC440AC5: 0, 0xDDAA7A89: 0}


def vehicle_frame(source, command, index, body):
    content = bytes((len(body), source, 0x23, command, index)) + body
    return b"\x5a\xa5" + content + ((~sum(content)) & 0xFFFF).to_bytes(2, "little")


def received_frames(buffer):
    while len(buffer) >= 9:
        start = buffer.find(b"\x5a\xa5")
        if start < 0:
            del buffer[:-1]
            return
        del buffer[:start]
        if len(buffer) < 9:
            return
        size = 9 + buffer[2]
        if len(buffer) < size:
            return
        packet = buffer[:size]
        if int.from_bytes(packet[-2:], "little") != (~sum(packet[2:-2])) & 0xFFFF:
            del buffer[:2]
            continue
        del buffer[:size]
        yield packet[3], packet[4], packet[5], packet[6], bytes(packet[7:-2])


def topic_payload(topic, fields, values):
    bits = offset = 0
    for property_hash, width in fields:
        bits |= (values.get(property_hash, 0) & ((1 << width) - 1)) << offset
        offset += width
    return bytes((topic,)) + bits.to_bytes((offset + 7) // 8, "little")


def encode_png(ppm):
    magic, size, depth, pixels = ppm.split(b"\n", 3)
    width, height = map(int, size.split())
    row_size = width * 3
    pitch, remainder = divmod(len(pixels), height)
    if magic != b"P6" or depth != b"255" or remainder or pitch not in {row_size, (row_size + 3) & ~3}:
        raise ValueError("QEMU 返回了不支持的截图格式")

    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    # QEMU writes each Pixman row with its original four-byte alignment.
    rows = b"".join(b"\0" + pixels[i:i + row_size] for i in range(0, len(pixels), pitch))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
                       + chunk(b"IDAT", zlib.compress(rows, 2)) + chunk(b"IEND", b""))


class Session:
    def __init__(self, qemu: Path, flash0: Path, flash1: Path, display="cocoa"):
        for path in (qemu, flash0, flash1):
            if not path.is_file():
                raise FileNotFoundError(f"找不到文件：{path}")
        with flash0.open('rb') as flash:
            flash.seek(0x380000)
            self.modern = flash.read(4) == bytes.fromhex('00446000')
        self.connected = False
        self.error = None
        self._closing = Event()
        self._packets = SimpleQueue()
        self._buttons = SimpleQueue()
        self.tire_results = SimpleQueue()
        self._display_powered = False
        self._readings = None
        self._charge_flags = 0
        self._watts = None
        self.power_in_kw = False
        self._nos_data = None
        self._speed_tenths = 0
        self._gear = None
        self._clock = None
        self._tire_readings = None
        self._temp = tempfile.TemporaryDirectory(prefix="nb-ctl-", dir="/tmp")
        self._run = Path(self._temp.name)
        self._qmp = self._run / "monitor"
        self._control = self._run / "control"
        uart = self._run / "uart"
        self._server = socket.socket(socket.AF_UNIX)
        try:
            self._server.bind(str(uart))
            self._server.listen(1)
            self._server.settimeout(0.1)
            flash0_option = str(flash0.resolve()).replace(",", ",,")
            flash1_option = str(flash1.resolve()).replace(",", ",,")
            machine = f"bes2003-tft,flash0={flash0_option},flash1={flash1_option},persist=off,ctl-chardev=tftctl"
            command = [str(qemu.resolve()), "-name", "Ninebot TFT", "-accel", "tcg,thread=multi",
                       "-M", machine, "-display", display, "-monitor", "none", "-no-user-config", "-nodefaults",
                       "-qmp", f"unix:{self._qmp},server=on,wait=off",
                       "-serial", f"file:{self._run / 'ap.log'}", "-serial", "null",
                       "-chardev", f"socket,id=serial2,path={uart}", "-serial", "chardev:serial2",
                       "-chardev", f"socket,id=tftctl,path={self._control},server=on,wait=off",
                       "-serial", "null", "-nic", "none"]
            env = {k: v for k, v in os.environ.items() if not k.startswith("BES_TFT_")}
            with (self._run / "qemu.log").open("wb") as log:
                self._child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, start_new_session=True)
        except OSError:
            self._server.close()
            self._temp.cleanup()
            raise
        self._worker = Thread(target=self._serve, daemon=True)
        self._worker.start()

    @property
    def alive(self):
        return not self._closing.is_set() and self._child.poll() is None

    @property
    def powered(self):
        return self.connected and self._display_powered

    def send_frame(self, command, index, body, source=0x01):
        if command == 3 and index == 0x6c and len(body) == 2:
            self._speed_tenths = int.from_bytes(body, "little")
        self._packets.put(vehicle_frame(source, command, index, body))

    def button(self, word, hold=0.12):
        press = vehicle_frame(0x01, 0x03, 0x61, word.to_bytes(2, "little"))
        if self.powered:
            self._buttons.put((press, hold))

    def power(self, powered):
        if not powered:
            self._nos_data = None
            self._speed_tenths = 0
        self._packets.put(bool(powered))

    def readings(self, soc, range_km, odometer_km, minutes=0):
        self._readings = {
            0xA4F6D064: soc,
            0xAD4A48AE: minutes,
            0xAC440AC5: round(range_km * 10),
            0xDDAA7A89: round(odometer_km * 1000),
        }

    def charging(self, flags):
        self._charge_flags = flags

    def power_watts(self, value):
        self._watts = value

    def nitro(self, active, level):
        self._nos_data = bool(active), int(level)

    def gear(self, value):
        self._gear = value

    def clock(self, hour, minute, second):
        self._clock = hour << 16 | minute << 8 | second

    def tire_readings(self, front_bar, front_celsius, rear_bar, rear_celsius):
        self._tire_readings = {**(self._tire_readings or {}), **tires.properties(front_bar, front_celsius, rear_bar, rear_celsius)}

    def indicators(self, mode=None, ble=None):
        updates=dict(self._tire_readings or {})
        if mode is not None:
            for field,letter in zip(tires.FIELDS,"PRH"):
                updates[field[0]]=int(mode==letter)
        if ble is not None:
            updates[0xe24a9d84]=int(ble)
        self._tire_readings=updates

    def _topic_values(self):
        readings, watts, gear, clock = self._readings, self._watts, self._gear, self._clock
        topics = {}
        if readings is not None or watts is not None or clock is not None:
            trip = dict(readings or DEFAULT_READINGS)
            if watts is not None:
                trip.update(POWER_RATINGS)
            if clock is not None:
                trip[0x179E08BC] = clock
            topics[READINGS_TOPIC] = trip
        ride = {}
        if watts is not None:
            ride.update({0x7E765289: watts, 0x7FF07632: int(self.power_in_kw)})
        if gear is not None:
            ride[0xCED8CD19] = gear
        if self._nos_data is not None:
            active, percent = self._nos_data
            topics[1] = {0x72dd56ea: 2, 0x42416f9f: 1}
            ride.update({0xdc08e820: percent, 0x6618c2bc: int(active)})
            ride.setdefault(0xced8cd19, 0)
        if ride:
            ride.update({0x6fe56c44: self._speed_tenths, 0x8ced06ad: self._speed_tenths})
        if ride and self._tire_readings:
            for field,_ in tires.FIELDS[:4]:
                if field in self._tire_readings: ride[field]=self._tire_readings[field]
        if ride:
            topics[RIDE_TOPIC] = ride
        if self.modern and READINGS_TOPIC in topics:
            # 2.6.2 moved odometer, range and SOC to the second subscription.
            trip = topics[READINGS_TOPIC]
            trip.pop(0x1B019A97, None)
            for key in DEFAULT_READINGS:
                topics.setdefault(1, {})[key] = trip.pop(key)
        return topics

    def _serve(self):
        deadline = time.monotonic() + 10
        try:
            while self.alive and time.monotonic() < deadline:
                try:
                    peer, _ = self._server.accept()
                except socket.timeout:
                    continue
                with peer:
                    self._serve_peer(peer)
                return
            if self.alive:
                self.error = "等待 QEMU 连接车辆总线超时"
        except (OSError, ValueError, RuntimeError) as error:
            if self.alive:
                self.error = str(error)
        finally:
            self.connected = False
            if not self._closing.is_set() and self._child.poll() not in (None, 0) and not self.error:
                log = (self._run / "qemu.log").read_text(errors="replace").strip().splitlines()
                self.error = log[-1] if log else f"QEMU 已退出（{self._child.returncode}）"

    def _serve_peer(self, peer):
        peer.settimeout(0.035)
        handshake_deadline = time.monotonic() + 10
        buffer = bytearray()
        release = vehicle_frame(0x01, 0x03, 0x61, b"\x00\x00")
        button_due = 0.0
        button_pressed = False
        topic_fields = {}
        published = {}
        charge_sent = 0
        tire_ready_at = 0.0
        settled_tire_readings = None
        replay_at = time.monotonic() + 8.7
        while self.alive:
            now = time.monotonic()
            if self.connected:
                try:
                    while True:
                        action = self._packets.get_nowait()
                        if action is True and not self._display_powered:
                            # After shutdown this image starts its UI from an emulated reset.
                            replay_at = time.monotonic() + 8.7
                            self._monitor_call("system_reset")
                            self.connected = False
                            topic_fields.clear()
                            published.clear()
                            settled_tire_readings = None
                            handshake_deadline = time.monotonic() + 10
                            break
                        if action is False and self._display_powered:
                            if button_pressed:
                                peer.sendall(release)
                                button_pressed = False
                            try:
                                while True:
                                    self._buttons.get_nowait()
                            except Empty:
                                pass
                            peer.sendall(vehicle_frame(0x01, 0x02, 0x25, b"\x00\x00"))
                            self._display_powered = False
                        if isinstance(action, bytes) and self.powered:
                            peer.sendall(action)
                except Empty:
                    pass
                if self.powered and now >= button_due:
                    if button_pressed:
                        peer.sendall(release)
                        button_pressed = False
                        button_due = now + 0.12
                    else:
                        try:
                            press, duration = self._buttons.get_nowait()
                        except Empty:
                            pass
                        else:
                            peer.sendall(press)
                            button_pressed = True
                            button_due = now + duration
                if self.powered:
                    topics = self._topic_values()
                    updates = self._tire_readings
                    # BT initialisation may clear a reading injected before startup finishes.
                    if now >= replay_at:
                        settled_tire_readings = None
                        published.pop(READINGS_TOPIC, None)
                        if self.modern: published.pop(1, None)
                        replay_at = now + 8
                    tire_fields = topic_fields.get(tires.TOPIC)
                    if (updates is not None and updates is not settled_tire_readings and
                            tire_fields is not None and now >= tire_ready_at):
                        settled_tire_readings = updates
                        try:
                            if tire_fields != tires.FIELDS:
                                topic_fields[tires.TOPIC] = tires.setup(self._control, tire_fields, self.modern)
                            peer.sendall(vehicle_frame(0x01, 0x03, 0xFE, topic_payload(tires.TOPIC, tires.FIELDS, updates)))
                        except (OSError, ValueError, RuntimeError) as error:
                            self.tire_results.put(str(error))
                        else:
                            self.tire_results.put(None)
                    for topic, values in topics.items():
                        if (topic == RIDE_TOPIC and 0x7E765289 in values and
                                published.get(READINGS_TOPIC) != topics[READINGS_TOPIC]):
                            continue  # The power bar needs the rated values first.
                        fields = topic_fields.get(topic)
                        if fields is not None and published.get(topic) != values:
                            if topic == RIDE_TOPIC and 0xCED8CD19 in values and published.get(topic, {}).get(0xCED8CD19) != values[0xCED8CD19]:
                                peer.sendall(vehicle_frame(0x01, 0x03, 0x1E, b"\xff\x7f"))
                            peer.sendall(vehicle_frame(0x01, 0x03, 0xFE, topic_payload(topic, fields, values)))
                            published[topic] = values
                            if topic==RIDE_TOPIC and settled_tire_readings:
                                settled_tire_readings=None
                    flags = self._charge_flags
                    if flags != charge_sent and READINGS_TOPIC in published:
                        peer.sendall(vehicle_frame(1, 3, 0x21, struct.pack("<H", flags)))
                        charge_sent = flags
            elif now >= handshake_deadline:
                self.error = "等待仪表启动通知超时，请重启模拟器"
                return

            try:
                part = peer.recv(2048)
            except socket.timeout:
                continue
            if not part:
                if self.alive:
                    self.error = "QEMU 车辆总线已断开"
                return
            buffer.extend(part)
            for source, target, command, index, body in received_frames(buffer):
                if (source, target) != (0x23, 0x01):
                    continue
                if (command, index, body) == (0x02, 0x84, b"\x01\x00"):
                    peer.sendall(vehicle_frame(0x01, 0x05, 0x00, b"\x84"))
                    if not self._display_powered:
                        self._closing.wait(0.035)
                        peer.sendall(vehicle_frame(0x01, 0x02, 0x25, b"\x01\x00"))
                        self._display_powered = True
                    self.connected = True
                elif (command, index, body) == (0x91, 0x84, b"\x02"):
                    peer.sendall(vehicle_frame(0x01, 0x94, 0x84, b"\x01\x00"))
                elif (command, index) == (0x01, 0xFC):
                    peer.sendall(vehicle_frame(0x01, 0x04, 0xFC, b"\x00\x00"))
                elif (command, index) == (0x02, 0xFD) and len(body) >= 2 and (len(body) - 2) % 5 == 0:
                    topic = body[0]
                    peer.sendall(vehicle_frame(0x01, 0x05, 0xFD, bytes((topic, 0))))
                    if topic == tires.TOPIC:
                        topic_fields[topic] = tuple(struct.iter_unpack("<IB", body[2:]))
                        settled_tire_readings = None
                        tire_ready_at = time.monotonic() + 0.05
                    elif topic == 1:
                        fields = tuple(struct.iter_unpack("<IB", body[2:]))
                        topic_fields.pop(topic, None)
                        widths = dict(fields)
                        if self.modern and any(widths.get(k) != READING_WIDTHS[k] for k in DEFAULT_READINGS):
                            continue
                        if widths.get(0x72dd56ea) == 2 and widths.get(0x42416f9f) == 1 and sum(widths.values()) < 2032:
                            topic_fields[topic] = fields
                            published.pop(topic, None)
                    elif topic in (READINGS_TOPIC, RIDE_TOPIC):
                        fields = tuple(struct.iter_unpack("<IB", body[2:]))
                        widths = dict(fields)
                        required = ({**READING_WIDTHS, **dict.fromkeys(POWER_RATINGS, 16)}
                                    if topic == READINGS_TOPIC else RIDE_WIDTHS)
                        if self.modern and topic == READINGS_TOPIC:
                            required = {0x179E08BC:24, 0xCF64F87E:16, 0xAD4A48AE:16}
                        topic_fields.pop(topic, None)
                        published.pop(topic, None)
                        if (sum(width for _, width in fields) <= 254 * 8 and
                                all(widths.get(key) == width for key, width in required.items())):
                            topic_fields[topic] = fields

    def _monitor_call(self, command, **arguments):
        with socket.socket(socket.AF_UNIX) as monitor:
            monitor.settimeout(4)
            monitor.connect(str(self._qmp))
            with monitor.makefile("rwb") as stream:
                if "QMP" not in json.loads(stream.readline()):
                    raise RuntimeError("QEMU 监视器初始化失败")

                def call(execute, params):
                    request = {"execute": execute, "arguments": params}
                    stream.write(json.dumps(request).encode() + b"\n")
                    stream.flush()
                    for line in stream:
                        response = json.loads(line)
                        if "error" in response:
                            raise RuntimeError(response["error"]["desc"])
                        if "return" in response:
                            return response["return"]
                    raise RuntimeError("QEMU 监视器已断开")

                call("qmp_capabilities", {})
                return call(command, arguments)

    def screenshot(self, path: Path):
        path = path.resolve()
        with tempfile.TemporaryDirectory(prefix="frame-", dir=self._run) as folder:
            ppm = Path(folder) / "screen.ppm"
            self._monitor_call("screendump", filename=str(ppm), format="ppm")
            if path.suffix.lower() == ".ppm":
                path.write_bytes(ppm.read_bytes())
            else:
                path.write_bytes(encode_png(ppm.read_bytes()))

    def close(self):
        if self._closing.is_set():
            return
        self._closing.set()
        if self._child.poll() is None:
            self._child.terminate()
            try:
                self._child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._child.kill()
                self._child.wait()
        self._server.close()
        self._worker.join(timeout=1)
        self._temp.cleanup()
