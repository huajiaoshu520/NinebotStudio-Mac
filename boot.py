"""Convert local artwork to the stock TFT boot movie."""

import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile


WIDTH, HEIGHT = 856, 480
FPS, FRAMES = 15, 30
MOVIE_BYTES = 134364
PAYLOAD_START, PAYLOAD_END = 48, 133475
TABLE_START, TABLE_END = 134126, 134246
MAX_PAYLOAD = PAYLOAD_END - PAYLOAD_START
# Keep even the largest individual sample within the factory movie's envelope.
MAX_SAMPLE = 15327
LENGTHS = struct.Struct(">30I")
SHELL_SHA256 = "372f1635bdacdc4a87cf64166230fdf1bda94ef7b15493c37963d2f4471837fd"


def _ffmpeg():
    here = Path(__file__).resolve().parent
    candidates = [here / "ffmpeg", here.parent / "MacOS" / "ffmpeg"]
    # Development checkout. A packaged app only needs the standalone executable.
    candidates.extend((here.parent / "venv/lib").glob(
        "python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-*"))
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise ValueError("缺少开机画面转换工具，请重新安装完整的编辑器。")


def _run(args, message):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=90)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("处理开机画面超时，请改用较短的视频或较小的图片。") from exc
    except OSError as exc:
        raise ValueError("无法启动开机画面转换工具，请检查应用是否完整。") from exc
    if p.returncode:
        raise ValueError(message)
    return p.stdout


def _is_template(data):
    if len(data) != MOVIE_BYTES:
        return False
    # The original container, timelines, codec configuration and chunk offsets
    # are identical on both firmware versions, including the Asuka charge build.
    shell = data[:PAYLOAD_START] + data[PAYLOAD_END:TABLE_START] + data[TABLE_END:]
    return hashlib.sha256(shell).hexdigest() == SHELL_SHA256


SHORT_BYTES = 47757
SHORT_TABLE = struct.Struct(">22I")
SHORT_START = 964
SHORT_SHA = "83404cf9d2477ed58d8dccdc1b0cea9646e9fec07715377d89d8b547ed4c568c"


def validate(data: bytes) -> None:
    """Reject unknown layouts and invalid sample tables before touching the XIP."""
    if len(data) == SHORT_BYTES:
        if hashlib.sha256(data[:742]+data[830:SHORT_START]).hexdigest() != SHORT_SHA:
            raise ValueError("开机视频容器与 2.6.2 不匹配。")
        return _samples(data, SHORT_TABLE.unpack_from(data,742), SHORT_START, SHORT_BYTES, 5214)
    if not _is_template(data):
        raise ValueError("开机资源与原厂 2.5.15 / 2.5.17 的视频结构不匹配。")
    sizes = LENGTHS.unpack_from(data, TABLE_START)
    _samples(data, sizes, PAYLOAD_START, PAYLOAD_END, MAX_SAMPLE)


def _samples(data, sizes, cursor, limit, peak):
    if min(sizes) < 5 or max(sizes) > peak or sum(sizes) > limit-cursor:
        raise ValueError("开机视频的帧大小或总长度超出原厂范围。")
    # Length-prefixed AVC samples must not contain alternate in-band codec
    # parameters. These movies have one initial IDR followed by predicted pictures.
    for i, size in enumerate(sizes):
        end = cursor + size
        picture = False
        while cursor < end:
            if end - cursor < 5:
                raise ValueError("开机视频第 %d 帧的数据不完整。" % (i + 1))
            length = struct.unpack_from(">I", data, cursor)[0]
            kind = data[cursor + 4] & 31
            cursor += 4 + length
            if not length or cursor > end or kind not in (6, 5 if i == 0 else 1):
                raise ValueError("开机视频第 %d 帧的编码不符合原厂格式。" % (i + 1))
            picture |= kind != 6
        if not picture:
            raise ValueError("开机视频第 %d 帧缺少画面。" % (i + 1))
    if any(data[cursor:limit]):
        raise ValueError("开机视频的末尾填充异常，请检查所选固件。")


def _decode(ff, source, raw, count):
    if source.suffix.lower() in {".heic", ".heif"}:
        # ImageIO on macOS reassembles tiled photos from iPhone cameras.
        png = raw.parent / "photo.png"
        _run(["/usr/bin/sips", "-s", "format", "png", source, "--out", png],
             "无法读取 HEIC 照片，请换用 PNG 或 JPEG。")
        source = png
    # Use the first two seconds. Hold the final picture for a short clip or
    # a still image. Centre cropping before scaling avoids stretching portraits.
    filters = (
        f"setpts=PTS-STARTPTS,fps={FPS}:start_time=0:round=near:eof_action=pass,"
        "tpad=stop_mode=clone:stop_duration=2,"
        f"crop=w='max(1,min(iw,ih*{WIDTH}/{HEIGHT}/sar))':"
        f"h='max(1,min(ih,iw*{HEIGHT}/{WIDTH}*sar))':exact=1,"
        f"scale={WIDTH}:{HEIGHT}:flags=lanczos:alphablend=uniform_color,setsar=1,format=yuv420p"
    )
    _run(ff + ["-protocol_whitelist", "file", "-threads", "2", "-max_pixels", "100000000",
               "-i", source, "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", filters,
               "-frames:v", str(count), "-threads", "1", "-f", "rawvideo", raw],
         "无法读取画面，请选择可正常播放的 MP4、MOV 视频或 PNG、JPEG、HEIC 图片。")
    if not raw.exists() or raw.stat().st_size != WIDTH * HEIGHT * 3 // 2 * count:
        raise ValueError("未能读取完整画面，请检查素材是否损坏。")


def _extract(encoded, reference):
    """Read only our own single-track, unfragmented FFmpeg output."""
    error = "转换结果与仪表的视频格式不匹配，请检查应用内的编码器。"
    if encoded[44:48] != b"mdat":
        raise ValueError(error)
    end = 40 + struct.unpack_from(">I", encoded, 40)[0]
    meta = encoded[end:]
    if meta[4:8] != b"moov":
        raise ValueError(error)
    # stss (one IDR), stsc (one chunk), stsz header (30 variable samples),
    # stco (chunk at byte 48), and exact avcC including the SPS and PPS.
    if (reference[134058:TABLE_START] not in meta
            or reference[TABLE_END:TABLE_END + 20] not in meta
            or reference[133986:134034] not in meta):
        raise ValueError(error)
    table = meta.find(b"stsz") + 16
    if table < 16 or table + LENGTHS.size > len(meta):
        raise ValueError(error)
    sizes = LENGTHS.unpack_from(meta, table)
    if sum(sizes) != end - PAYLOAD_START or min(sizes) < 5:
        raise ValueError(error)
    return encoded[PAYLOAD_START:end], sizes


def _encode(ff, raw, reference):
    # The factory SPS specifies 12 fps, whereas the original MP4 sample table
    # plays all 30 frames at 15 fps. Preserve both instead of changing the SPS.
    movie = raw.parent / "encoded.mp4"
    base = ff + ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{WIDTH}x{HEIGHT}",
                 "-framerate", "12", "-i", raw, "-an", "-c:v", "libx264",
                 "-profile:v", "main", "-level:v", "2.2", "-preset", "medium",
                 "-vf", "setsar=1", "-refs", "1", "-bf", "0", "-g", str(FRAMES),
                 "-threads", "1", "-x264-params",
                 "ref=1:bframes=0:scenecut=0:stitchable=1:weightp=2:chroma-qp-offset=2:"
                 "aq-mode=1:vbv-maxrate=1200:vbv-bufsize=116:vbv-init=1"]
    error = "开机画面编码失败，请改用其他图片或视频。"
    # Photos and low-motion clips usually fit at high quality. For busy clips,
    # allocate the available bytes across the actual 30 frames with two passes.
    for rate in (None, 408, 365, 300):
        if rate:
            args = base + ["-b:v", f"{rate}k", "-passlogfile", raw.parent / "rate"]
            _run(args + ["-pass", "1", "-f", "null", os.devnull], error)
            args += ["-pass", "2"]
        else:
            args = base + ["-crf", "16"]
        _run(args + ["-video_track_timescale", "15000", movie], error)
        payload, sizes = _extract(movie.read_bytes(), reference)
        if len(payload) <= MAX_PAYLOAD and max(sizes) <= MAX_SAMPLE:
            out = bytearray(reference)
            out[PAYLOAD_START:PAYLOAD_END] = payload.ljust(MAX_PAYLOAD, b"\0")
            LENGTHS.pack_into(out, TABLE_START, *sizes)
            return bytes(out)
    raise ValueError("画面细节或运动过多，压缩后仍超出原厂空间，请换一段较平稳的素材。")


def _short_encode(ff, raw, reference):
    # 2.6.2 puts moov before mdat. Keep its original 22-entry timeline and
    # codec settings, replacing only sample lengths and video bytes.
    movie = raw.parent / "short.mp4"
    for rate, buf in [(255,41),(210,36),(165,30),(125,24)]:
        _run(ff + ["-f","rawvideo","-pix_fmt","yuv420p","-s","856x480","-framerate","15",
                   "-i",raw,"-an","-c:v","libx264","-profile:v","main","-level:v","2.2",
                   "-vf","setsar=1","-refs","1","-bf","0","-threads","1","-crf","23","-x264-params",
                   "scenecut=0:colorprim=bt709:transfer=bt709:colormatrix=bt709:"
                   f"vbv-maxrate={rate}:vbv-bufsize={buf}:vbv-init=1",movie],
             "2.6.2 开机画面编码失败。")
        encoded = movie.read_bytes()
        end = 40 + struct.unpack_from(">I",encoded,40)[0]
        meta = encoded[end:]
        table = meta.find(b"stsz")
        if (encoded[44:48] != b"mdat" or meta[4:8] != b"moov" or table < 4
                or reference[543:595] not in meta or meta[table:table+16] != reference[726:742]):
            raise ValueError("编码结果与 2.6.2 的视频参数不匹配。")
        sizes = SHORT_TABLE.unpack_from(meta,table+16)
        if sum(sizes)==end-48 and end-48<=SHORT_BYTES-SHORT_START and max(sizes)<=5214:
            out = bytearray(reference)
            SHORT_TABLE.pack_into(out,742,*sizes)
            out[SHORT_START:] = encoded[48:end].ljust(SHORT_BYTES-SHORT_START,b"\0")
            return bytes(out)
    raise ValueError("画面超出 2.6.2 的开机空间，请选择变化较少的素材。")


def convert(source: Path, reference: bytes) -> bytes:
    """Return a fixed-size, decode-verified replacement. Never modify the source."""
    validate(reference)
    short = len(reference)==SHORT_BYTES
    count = 22 if short else FRAMES
    source = Path(source).resolve()
    if not source.is_file():
        raise ValueError("找不到开机素材文件，请重新选择。")
    ff = [_ffmpeg(), "-hide_banner", "-v", "error", "-nostdin", "-y", "-xerror"]
    try:
        with tempfile.TemporaryDirectory(prefix="tft-boot-") as tmp:
            folder = Path(tmp)
            original = source.read_bytes() if source.stat().st_size == MOVIE_BYTES else b""
            if not short and _is_template(original):
                result = original  # Reimport an export without generation loss.
            else:
                raw = folder / "frames.yuv"
                _decode(ff, source, raw, count)
                result = (_short_encode if short else _encode)(ff, raw, reference)
            validate(result)
            movie = folder / "checked.mp4"
            movie.write_bytes(result)
            frames = _run(ff + ["-i", movie, "-map", "0:v:0", "-fps_mode", "passthrough",
                                "-f", "framecrc", "-"],
                          "开机视频解码校验失败，未写入固件。")
            if len([line for line in frames.splitlines() if line and not line.startswith(b"#")]) != count:
                raise ValueError("开机视频帧数校验失败，需要完整的 %d 帧。" % count)
            return result
    except OSError as exc:
        raise ValueError("无法读写开机素材，请检查文件权限及剩余磁盘空间。") from exc
