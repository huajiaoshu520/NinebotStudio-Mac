"""Feed simulated tire readings to the local v2.5.17 QEMU fixture."""

from pathlib import Path
import socket
import stat


TOPIC = 3
FIELDS = (
    (0x36F7D143, 16),  # Tire faults
    (0xE52F9BCA, 8),   # Front sensor state
    (0xED2ECC64, 8),   # Rear sensor state
    (0x18CC0D78, 16),  # Front pressure
    (0x36FF0B70, 16),  # Rear pressure
    (0xD623336F, 8),   # Front temperature
    (0x424A48ED, 8),   # Rear temperature
)

# The v2.5.17 AP owns this RAM table. Its entries are a property ID followed
# by the bit width. Tire readings normally reach the AP through Bluetooth.
# In the emulator, reserve topic 3 for the same tire properties.
_DESCRIPTORS = 0x34001B84
_TOPIC_RECORD = 0x34035D04
_ORIGINAL_FIELDS = (
    (0x0E5D5F1C, 16), (0x07DC13D6, 16), (0x73DA89C8, 16),
    (0x417AB3BA, 16), (0x4E96CBE9, 16), (0x5BB2438C, 16),
    (0xC31BE98C, 16), (0x6DB00E85, 16), (0xAA4860EA, 16),
    (0xC343DD59, 16), (0xC34BE343, 16),
)


TIRE_FIELDS = FIELDS
FIELDS = ((0x17b28d98,8),(0x08890246,8),(0x1710f8b1,8),(0xe24a9d84,8))+TIRE_FIELDS

def properties(front_bar, front_celsius, rear_bar, rear_celsius):
    """Encode a pair of connected, healthy virtual tire sensors."""
    values = (0, 3, 3, round(front_bar * 50), round(rear_bar * 50),
              round(front_celsius + 40), round(rear_celsius + 40))
    if any(value < 0 or value >= 1 << width
           for (_, width), value in zip(TIRE_FIELDS, values)):
        raise ValueError("胎压或胎温超出仪表模拟范围")
    return {property_id: value for (property_id, _), value in zip(TIRE_FIELDS, values)}


def _exchange(stream, command, response_prefix):
    stream.write(command.encode("ascii") + b"\n")
    stream.flush()
    for _ in range(64):
        line = stream.readline(256)
        if not line:
            break
        if line.startswith(response_prefix):
            return line
    raise RuntimeError("QEMU 未返回预期的胎压控制响应")


def _peek(stream, address, count):
    reply = _exchange(stream, f"peek {address:08x} {count}", f"peek {address:08x} ".encode("ascii"))
    words = tuple(int(word, 16) for word in reply.split()[2:])
    if len(words) != count:
        raise RuntimeError("QEMU 返回的胎压控制数据长度异常")
    return words


def _poke(stream, address, value):
    command = f"{address:08x} {value:08x}"
    _exchange(stream, f"poke {command}", f"poked {command}\n".encode("ascii"))


def setup(control_path: Path, fields, modern=False):
    """Reserve the virtual tire topic after its original subscription is confirmed."""
    descriptors, record = (0x34001cd0, 0x34044488) if modern else (_DESCRIPTORS, _TOPIC_RECORD)
    announced = tuple(tuple(field) for field in fields)
    if announced not in (_ORIGINAL_FIELDS, FIELDS):
        raise RuntimeError("当前仪表固件的订阅格式与 TFT 胎压模拟不匹配")
    if not stat.S_ISSOCK(control_path.lstat().st_mode):
        raise RuntimeError("QEMU 的本地胎压控制套接字无效")

    expected = tuple(word for field in _ORIGINAL_FIELDS for word in field)
    replacement = tuple(word for field in FIELDS for word in field)
    with socket.socket(socket.AF_UNIX) as control:
        control.settimeout(1.5)
        control.connect(str(control_path))
        with control.makefile("rwb") as stream:
            configuration, pointer, count = _peek(stream, record, 3)
            if pointer != descriptors or configuration & 0xFFFF != 0x6401:
                raise RuntimeError("当前 QEMU 仪表的胎压订阅尚未就绪或布局不匹配")
            original = _peek(stream, descriptors, 16) + _peek(stream, descriptors + 64, 6)
            staged = replacement + expected[len(replacement):]
            if original == staged and count & 0xFF == len(FIELDS):
                return FIELDS
            if original != expected or count & 0xFF != len(_ORIGINAL_FIELDS):
                raise RuntimeError("当前 QEMU 仪表的内存布局与 TFT 胎压模拟不匹配")

            changes = []
            for offset, (before, after) in enumerate(zip(original, replacement)):
                if before != after:
                    changes.append((descriptors + offset * 4, before, after))
            changes.append((record + 8, count, (count & ~0xFF) | len(FIELDS)))
            attempted = []
            try:
                for address, before, after in changes:
                    attempted.append((address, before))
                    _poke(stream, address, after)
            except (OSError, RuntimeError):
                try:
                    for address, before in reversed(attempted):
                        _poke(stream, address, before)
                except (OSError, RuntimeError):
                    pass
                raise
    return FIELDS
