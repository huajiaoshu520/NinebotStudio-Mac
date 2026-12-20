"""Offline ROMFS for the virtual second NOR. Contains two OFL preview fonts."""
from pathlib import Path
import struct

def prepare(destination):
    font = Path(__file__).with_name("Preview.ttf").read_bytes()
    digits = Path(__file__).with_name("Digits.ttf").read_bytes()
    size = 16 * 1024 * 1024
    calibration = size - 5 * 4096
    def align(n):
        return (n + 15) & ~15
    def header(name):
        return 16 + align(len(name) + 1)
    name = b"SegwayNumber.ttf"
    second = align(0xe0 + len(font))
    start = second + header(name)
    volume = align(start + len(digits))
    if volume > calibration or any(len(f) < 12 or not f.startswith(b'\x00\x01\0\0') for f in (font, digits)):
        raise ValueError("预览字库无效")
    data = bytearray((volume + 1023) & ~1023)
    def checksum(offset, count):
        total = sum(v[0] for v in struct.iter_unpack(">I",data[offset:offset+count]))
        struct.pack_into(">I",data,offset+12,(-total)&0xffffffff)
    def inode(offset, sibling, info, name, length=0):
        struct.pack_into(">IIII",data,offset,sibling,info,length,0)
        data[offset+16:offset+16+len(name)] = name
        checksum(offset,header(name))
    struct.pack_into(">8sII16s",data,0,b"-rom1fs-",volume,0,b"NinebotPreview")
    inode(0x20,0x49,0x20,b".")
    inode(0x40,0x60,0x20,b"..")
    inode(0x60,9,0x80,b"fonts")
    inode(0x80,0xa0,0x60,b".")
    inode(0xa0,0xc0,0x20,b"..")
    inode(0xc0,second | 2,0,b"FZLTZHUNHJW.TTF",len(font))
    data[0xe0:0xe0+len(font)] = font
    inode(second,2,0,name,len(digits))
    data[start:start+len(digits)] = digits
    checksum(0,512)
    data.extend(b'\xff'*(size-len(data)))
    struct.pack_into(">12I",data,calibration,0xf0f0f0f0,0xa5a5a5a5,0xff00ff00,0xaa55aa55,
                     0x00ff00ff,0x55aa55aa,0x00ff00ff,0x55aa55aa,
                     0x0000ffff,0x0000ffff,0x5555aaaa,0x5555aaaa)
    destination.write_bytes(data)
