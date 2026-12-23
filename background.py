"""Stock dashboard underlay, keeping the native foreground and dial fade."""
import struct, zlib, hashlib
from functools import lru_cache
from struct import pack
W,H=854,480
CALL=0x1332b2
HOOK=0x4401a4
ART=0x257bec
CAP=0x49800
ADDRESS=0x34357be8
ROUTINE=bytes.fromhex('10b50446044b9847606818b103490022034b984710bd0000c1fd1b34e87b3534c3351c34')
def chunk(tag,d):
    return pack('>I',len(d))+tag+d+pack('>I',zlib.crc32(tag+d))
def pngdata(rgba):
    raw=b''.join(b'\0'+rgba[i:i+4*W] for i in range(0,len(rgba),4*W))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',pack('>IIBBBBB',W,H,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(raw,7))+chunk(b'IEND',b'')
@lru_cache(maxsize=1)
def encode(pixels):
    if len(pixels)!=W*H*4:raise ValueError('主屏背景尺寸应为 854 × 480。')
    limit=CAP-24-64-192*196
    for bits in (8,7,6,5,4,3):
        source=pixels
        if bits<8:
            levels=(1<<bits)-1
            lut=bytes(round(round(k*levels/255)*255/levels) for k in range(256))
            source=pixels.translate(lut)
        png=pngdata(source)
        if len(png)<=limit:return png
    raise ValueError('底图细节超过原厂空间，请用深色、噪点较少的图片。')
def profile(xip):
    if len(xip) == 0x446004:
        routine = ROUTINE[:-12] + pack('<3I',0x341c242d,0x3436a014,0x341c5c2f)
        return (0x1366ca,0x445a04,0x26a018,routine,bytes.fromhex('8bf7b1fe'),
                bytes.fromhex('0ff39bf9'),'199de1e4d0b56bd98b9ad95a416e692ccaa7cabea330ecd00a9c929079610c97')
    return (CALL,HOOK,ART,ROUTINE,bytes.fromhex('8cf787fd'),bytes.fromhex('0cf377ff'),
            '5903b0bbb9c4c28c448899fc02ccd3b47eca11f56f40a2a673abd10b92dd8a68')

def apply(xip,pixels):
    CALL,HOOK,ART,ROUTINE,original,custom,digest = profile(xip)
    ADDRESS = 0x340ffffc + ART
    if xip[CALL:CALL+4]!=original or any(xip[HOOK:HOOK+len(ROUTINE)]) or hashlib.sha256(xip[ART-24:ART+CAP]).hexdigest()!=digest:
        raise ValueError('底图资源与原厂布局不符。')
    png=encode(pixels)
    data=pack('<6I',0x219,W+(H<<16),0,len(png),ADDRESS+24,0)+png
    data+=bytes(-len(data)%4)
    # Original 384 x 196 bottom arc mask, packed into the indexed native format.
    alpha=[(a+8)//17 for a in xip[ART+3:ART+CAP:4]]
    sm=b''.join(bytes((0,0,0,i*17)) for i in range(16))+bytes((a<<4)|b for a,b in zip(alpha[::2],alpha[1::2]))
    fade=pack('<6I',0x919,384+(196<<16),192,len(sm),ADDRESS+len(data),0)
    x=bytearray(xip)
    x[ART-24:ART+CAP]=fade+(data+sm).ljust(CAP,b'\0')
    x[CALL:CALL+4]=custom
    x[HOOK:HOOK+len(ROUTINE)]=ROUTINE
    return x
