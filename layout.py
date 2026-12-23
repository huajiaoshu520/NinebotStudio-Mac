"""Layout editing for the factory 854 by 480 TFT 2.5.15, 2.5.17 and 2.6.2.

Coordinates are screen pixels. Keep shared layers inside their native parent,
and move the existing LVGL objects including their hidden state variants. The
dash continues to own values, timing, fonts, alerts and screen transitions.
"""
from hashlib import sha256
from struct import Struct, pack, unpack_from
from zlib import crc32

# The original application stores each UI resource's address in obj.user_data.
# IDs below designate the word immediately preceding that resource. They do not
# depend on the address of any dynamically allocated LVGL instance.
# id, label, selection bounds, allowed dx/dy relative to the factory layout, IDs
# The central ring is below the other items; it should be hit-tested last.
_GROUPS = (
    ('dial', '车速表盘与刻度', (235, 48, 384, 385), (-235, 235, -48, 47),
     (0x6020, 0x60b8, 0x6110, 0x6758, 0x6720, 0x9e80)),
    ('clock', '时间', (10, 8, 100, 30), (-10, 744, -8, 8), (0x5af0,)),
    ('weather', '天气与气温', (751, 4, 95, 38), (-734, 8, -4, 4),
     (0x5c38, 0x5bec, 0x5ba0, 0x5a98, 0x5b48)),
    ('connection', '信号与连接', (130, 6, 112, 32), (-130, 612, -6, 8),
     (0x55f0, 0x563c, 0x5934)),
    ('indicators', '灯光与辅助指示', (250, 6, 72, 32), (-250, 532, -6, 8),
     (0x5720, 0x5688, 0x57b8, 0x5804, 0x5850)),
    ('ready', '就绪与转向灯', (340, 6, 172, 32), (-340, 342, -6, 8),
     (0x5980, 0x5a4c, 0x59cc)),
    ('alerts', '车辆状态指示', (530, 6, 192, 32), (-530, 132, -6, 8),
     (0x589c, 0x56d4, 0x55a4, 0x58e8, 0x576c)),
    ('menu', '左侧菜单', (5, 132, 42, 210), (-5, 807, -132, 138),
     (0x63bc, 0x6408, 0x6538, 0x6584, 0x615c, 0x61a8, 0x64a0, 0x64ec, 0xaacc, 0xab18)),
    ('trip', '行驶时间与里程', (50, 165, 180, 150), (-50, 624, -135, 135),
     (0x6608, 0x6678, 0x66b0, 0x6640, 0xb450)),
    ('gear', '挡位', (352, 132, 150, 28), (-352, 352, -132, 320),
     (0x6240, 0x628c, 0x62d8)),
    # Bounds describe visible ink in the reference frame. The stock LVGL
    # label starts 12 px higher. One, two and three digits move together.
    ('speed', '车速数字', (322, 184, 210, 112), (-283, 289, -148, 166),
     (0xb190, 0xb348, 0xb2f0, 0xb1e8, 0xb298, 0xb240)),
    ('park', 'P / R / H 大字', (349, 182, 160, 116), (-283, 289, -148, 140),
     (0x6454,)),
    ('speedUnit', '车速单位', (397, 318, 60, 20), (-397, 397, -318, 142), (0xaf8c,)),
    ('power', '功率表与动能回收', (640, 139, 201, 204), (-640, 13, -139, 137),
     (0xa01c, 0x9fd0, 0xb3f8, 0xb4a8, 0xb500, 0xb558, 0xb5b0, 0xafd8, 0xb030, 0xb088,
      0xb0e0, 0xa14c, 0xa100, 0xa0b4, 0xa198, 0xa788, 0xa7d4, 0xa820, 0xa86c, 0xa8b8,
      0xa904, 0xa950, 0xa99c, 0xa9e8, 0xa610, 0xa65c, 0xa6a8, 0xa6f4, 0xa740,
      0xa360, 0xa3ac, 0xa3f8, 0xa444, 0xa490, 0xa4dc, 0xa528, 0xa574, 0xa5c0, 0xa1e8,
      0xa234, 0xa280, 0xa2cc, 0xa318)),
    ('frontTire', '前轮胎压与温度', (16, 421, 99, 58), (-16, 718, -1, 1),
     (0x4e64, 0x4f14, 0x51d4, 0x4fc4, 0x5284, 0x522c, 0x52dc, 0x4db4)),
    ('rearTire', '后轮胎压与温度', (119, 421, 99, 59), (-119, 613, -1, 0),
     (0x501c, 0x4ec0, 0x5074, 0x4f70, 0x5124, 0x50cc, 0x517c, 0x4e0c)),
    ('battery', '电量百分比', (239, 437, 106, 38), (-235, 509, -17, 5),
     (0x4994, 0x49ec, 0x4238, 0x41ec, 0x4284)),
    ('batteryBar', '电量进度条', (347, 450, 160, 12), (-347, 347, -12, 10),
     (0x42d0, 0x3ea8, 0x43d0, 0x3ef4, 0x44d0, 0x3f40, 0x40bc, 0x4070,
      0x45d0, 0x3f8c, 0x46d0, 0x3fd8, 0x4108, 0x47d0, 0x4024, 0x4154, 0x41a0)),
    ('range', '剩余续航', (515, 437, 116, 38), (-515, 199, -17, 5),
     (0x4a44, 0x54ec, 0x5494, 0x543c)),
    ('odometer', '总里程与单程里程', (660, 441, 170, 32), (-643, 24, -21, 7),
     (0x4bfc, 0x4c54, 0x4ba4, 0x4af4, 0x4a9c, 0x4b4c, 0x538c, 0x5334, 0x53e4, 0x4cac)),
)

# At the final step of lv_obj_refr_pos the ROM calls lv_obj_move_to(obj,x,y).
# Only intercept that call, after alignment and before clipping/invalidation.
# The displacement is relative to the original calculation on every refresh.
# No absolute RAM object pointers, display buffers, polling or writes to data
# sources are needed. This is a fixed Thumb-2 leaf routine, not a code template.
_SIZE = 0x441004
_CALL = 0x341c6c02 - 0x340ffffc
_STOCK = bytes.fromhex('fff75cff')  # bl 0x341c6abe
_EDITED = bytes.fromhex('79f3fdff')  # bl 0x34540c00
_START = 0x34540c00 - 0x340ffffc
_ROW = Struct('<Hhh')
_CODE = bytes.fromhex(
    '30b4 0369 1c0c 43f60e05 ac42 0dd1 '  # push r4,r5; check user_data high word 0x380e
    '9bb2 0ba4 2588 ab42 01d9 0634 fae7 '  # sorted resource IDs at +64, 6 bytes per row
    '05d1 b4f90250 4919 b4f90450 5219 '    # add signed dx and dy on exact match
    '30bc dff800f0 bf6a1c34'                # restore r4,r5; tail call lv_obj_move_to
)
_MAGIC = b'TFTLAY01'
_END = _ROW.pack(0xffff, 0, 0)
_SHA = '75041b630c3ada179eaf68561f7bff521efaf9b263ffc46cfd28ad7235bdd52c'


def _check(ok, error='固件布局与已验证的原厂 2.5.15、2.5.17 或 2.6.2 不匹配。'):
    if not ok:
        raise ValueError(error)


# 2.6.2 retains the widget geometry, with three relocated resource groups.
def _profile(xip):
    if len(xip) == 0x446004:
        return (0xc9272, 0x445b04, bytes.fromhex('7cf347fc'),
                _CODE.replace(bytes.fromhex('43f60e05'), bytes.fromhex('43f60b05'))[:-4]
                + pack('<I', 0x341c912b),
                '17ee47805b6f4d660fa817059d38d76f98b92c7d25b012b227efdc0c5cab059e')
    _check(len(xip) == _SIZE)
    return _CALL, _START, _EDITED, _CODE, _SHA


def _tags(xip):
    for key, _, _, _, ids in _GROUPS:
        for tag in ids:
            if len(xip) == 0x446004:
                tag -= 0x388 if tag < 0x6000 else 0x380 if tag <= 0xaf8c else 0x328
            yield tag + 4, key


def _block(offsets, xip):
    _, start, _, code, _ = _profile(xip)
    space = len(xip) - start
    rows = sorted((tag, *offsets[key]) for tag,key in _tags(xip)
                  if offsets.get(key, (0, 0)) != (0, 0))
    if not rows:
        return bytes(space)
    body = b''.join(_ROW.pack(*row) for row in rows) + _END
    block = code + _MAGIC + pack('<I', crc32(body)) + body
    _check(len(block) <= space, '组件过多，已超出原厂可用布局空间。')
    return block.ljust(space, b'\0')


def _read(xip):
    import background
    pos, start, edited, code, digest = _profile(xip)
    _check(int.from_bytes(xip[:4], 'big') == len(xip) - 4)
    call = xip[pos:pos+4]
    _check(call in (_STOCK, edited))
    head = bytearray(xip[:0x140000])
    head[pos:pos+4] = _STOCK
    bgcall, hook, _, routine, original, custom, _ = background.profile(xip)
    if head[bgcall:bgcall+4] == custom:
        _check(xip[hook:hook+len(routine)] == routine)
        head[bgcall:bgcall+4] = original
    _check(sha256(head).hexdigest() == digest)
    block = xip[start:]
    if call == _STOCK:
        _check(not any(block), '原厂布局预留区域已被占用，未写入。')
        return {}
    error = '布局数据不完整或已损坏。'
    _check(block[:60] == code + _MAGIC, error)
    lookup = dict(_tags(xip))
    offsets = {}
    for i in range(64, len(block) - _ROW.size + 1, _ROW.size):
        tag, dx, dy = _ROW.unpack_from(block, i)
        if tag == 0xffff:
            break
        _check(tag in lookup, error)
        offsets[lookup[tag]] = (dx, dy)
    _check(_block(offsets, xip) == block and bool(offsets), error)
    return offsets


def _validate(label, limits, dx, dy):
    left, right, top, bottom = limits
    _check(left <= dx <= right and top <= dy <= bottom, label + '超出允许的移动范围。')


def components(xip: bytes) -> list:
    """Read the factory or edited layout. All coordinates are absolute pixels."""
    offsets = _read(xip)
    result = []
    for key, label, (x, y, width, height), limits, _ in _GROUPS:
        dx, dy = offsets.get(key, (0, 0))
        _validate(label, limits, dx, dy)
        left, right, top, bottom = limits
        result.append(dict(id=key, name=label, x=x+dx, y=y+dy, w=width, h=height,
                           minX=x+left, maxX=x+right, minY=y+top, maxY=y+bottom))
    return result


def apply(xip: bytes, positions: dict) -> bytes:
    """Apply absolute positions, preserving unspecified widgets and other assets."""
    offsets = _read(xip)
    _check(isinstance(positions, dict), '组件坐标应为字典。')
    _check(not set(positions).difference(g[0] for g in _GROUPS), '布局含有不支持的组件。')
    for key, label, (x, y, _, _), limits, _ in _GROUPS:
        if key in positions:
            xy = positions[key]
            _check(isinstance(xy, (tuple, list)) and len(xy) == 2 and
                   all(type(v) is int for v in xy), label + '需要两个整数坐标。')
            offsets[key] = (xy[0]-x, xy[1]-y)
        _validate(label, limits, *offsets.get(key, (0, 0)))
    pos, start, edited, _, _ = _profile(xip)
    block = _block(offsets, xip)
    call = edited if any(block) else _STOCK
    return bytes(xip[:pos]) + call + bytes(xip[pos+4:start]) + block
