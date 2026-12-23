"""Run from the built app's Python. Use only user-provided, unmodified BINs."""
from pathlib import Path
import json
import select
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

resources = Path(__file__).resolve().parents[1] / 'dist/TFT Studio.app/Contents/Resources'
sys.path.insert(0, str(resources))
import studio
import layout
import boot


def pixels_of(png):
    """Measure visible digits on the canvas references and a live QEMU frame."""
    # sim/session.py writes 854x480 RGB, one IDAT, one zero filter byte per row.
    assert png.startswith(studio.sig) and png[37:41] == b'IDAT'
    pixels = zlib.decompress(png[41:41+int.from_bytes(png[33:37], 'big')])
    stride = 1 + 854 * 3
    assert len(pixels) == 480 * stride and not any(pixels[::stride])
    return pixels, stride


def digits(png, count, center):
    pixels, stride = pixels_of(png)
    rows, cols = [], []
    for x in range(305,550):
        for y in range(170 if center == 240 else 140,310):
            i = y*stride + 1 + 3*x
            if min(pixels[i:i+3]) > 180:
                rows.append(y)
                cols.append(x)
    gaps = [b-a-1 for a,b in zip(cols,cols[1:]) if b-a>1]
    assert rows and abs((min(rows)+max(rows))/2-center)<=3, (center, min(rows,default=None), max(rows,default=None))
    assert len(gaps)==count-1 and min(gaps)>=7, gaps
    unit = next((y for y in range(300,341) if any(
        min(pixels[i:i+3])>60 for i in range(y*stride+1+390*3,y*stride+1+464*3,3))), None)
    assert unit and unit-max(rows)-1>=12, (unit,max(rows))
    return unit


def check_readouts(png):
    pixels, stride = pixels_of(png)
    for field, left, top, right, bottom, center in [
        ('clock', 18, 5, 107, 40, 22.5),
        ('trip', 83, 270, 174, 317, 289.5),
        ('power', 699, 202, 772, 290, 242.5),
        ('battery', 258, 430, 320, 479, 457),
        ('range', 515, 420, 563, 479, 457),
        ('odo', 710, 439, 839, 479, 456.5),
    ]:
        rows = []
        for y in range(top, bottom):
            start = y * stride + 1
            if sum(min(pixels[i:i+3]) > 175 for i in range(start+3*left, start+3*right, 3)) > 3:
                rows.append(y)
        assert rows and abs((rows[0] + rows[-1])/2 - center) <= 1, (field, rows)


def preview(image, folder, speed_center):
    proc = subprocess.Popen(
        [sys.executable, '-B', '-u', str(resources / 'simulator.py'), str(image), str(folder)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
    )
    try:
        proc.stdin.write(b'{"speed":32,"gear":"F","soc":83}\n')
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if not select.select([proc.stdout], [], [], 1)[0]:
                continue
            line = proc.stdout.readline()
            assert line, 'QEMU bridge stopped before preview'
            event = json.loads(line)
            assert event['event'] != 'error', event
            if event['event'] == 'ready':
                # The bridge can accept input before the dashboard finishes painting.
                screen = folder / 'screen.png'
                until = time.monotonic()+6
                while True:
                    frame = screen.read_bytes()
                    try:
                        check_readouts(frame)
                        assert digits(frame, 2, speed_center) >= 317
                        break
                    except AssertionError:
                        if time.monotonic() >= until:
                            raise
                        time.sleep(.2)
                for soc, count in [(85,2),(100,3),(83,2)]:
                    charging = soc != 83
                    proc.stdin.write((json.dumps(dict(charging=charging,soc=soc))+'\n').encode())
                    until = time.monotonic()+6
                    while True:
                        time.sleep(.2)
                        try:
                            unit = digits(screen.read_bytes(),count,240 if charging else speed_center)
                            assert (unit < 316) == charging, unit
                            break
                        except AssertionError:
                            if time.monotonic() >= until:
                                raise
                break
        else:
            raise TimeoutError('QEMU preview')
    finally:
        if proc.poll() is None:
            proc.stdin.write(b'{"quit":true}\n')
            proc.stdin.close()
        proc.wait(timeout=12)
    assert proc.returncode == 0


def main(paths):
    assert len(paths) in (2,3), 'Supply the 2.5.x pair and optionally 2.6.2'
    for frame in ('stock.png', 'park.png'):
        check_readouts((resources/'web'/frame).read_bytes())
    digits((resources/"web/stock.png").read_bytes(),2,240)
    model = studio.load(paths)
    assert sorted(model['versions']) == ['2.5.15', '2.5.17', '2.6.2'][:len(paths)]
    assert len(model['layers']) == 20 and len(model['gallery']) == 446
    assert model['edits']['positions'] == {'speed':[322,184],'park':[347,182]}
    sources = studio.source_list(list(map(Path, paths)))
    with tempfile.TemporaryDirectory(prefix='TFT Studio ') as directory:
        root = Path(directory)
        legacy = root / 'legacy.tftproj'
        legacy.write_text(json.dumps(dict(format='tft-studio-1', sources=model['paths'],
                                         edits={'positions':{'speed':[324,163]}})))
        assert studio.load([legacy])['edits']['positions'] == {'speed':[324,175], 'park':[351,173]}
        legacy.write_text(json.dumps(dict(format='tft-studio-1', layoutRevision=2,
                                          sources=model['paths'], edits=model['edits'])))
        assert studio.load([legacy])['edits'] == model['edits']
        for src in sources:
            for coords, expected in [({},{}),({'park':[347,182]},{'park':(-2,0)}),
                                     ({'speed':[322,163]},{'speed':(0,-21)}),
                                     (model['edits']['positions'],{'park':(-2,0)})]:
                assert layout._read(src.render({'positions':coords})) == expected
        movie = studio.run(dict(op='boot', file=str(resources/'web/stock.png'), paths=paths))['movie']
        for src in sources:
            clip = movie[src.family] if isinstance(movie,dict) else movie
            boot.validate(studio.un64(clip))
            assert len(studio.un64(clip))==len(src.template)
            assert studio.images(src.x)==studio.images(sources[0].x)
            assert len(dict(layout._tags(src.x)))==149
            moved = {layer['id']:[layer['x']+1,layer['y']] for layer in model['layers']}
            assert len(layout._read(src.render({'positions':moved})))==20
            single = root / (src.version+'.bin')
            studio.run(dict(op='export', paths=[str(src.path)], dest=str(single), edits={}))
            assert single.read_bytes()==src.source
        edits = {'positions': {'speed': [322, 163]}, 'movie': movie}
        request = dict(paths=paths, edits=edits)
        project = root / '测试.tftproj'
        studio.run(dict(op='save', dest=str(project), **request))
        assert studio.load([str(project)])['edits'] == edits
        archive = root / 'test.zip'
        studio.run(dict(op='export', dest=str(archive), **request))
        with zipfile.ZipFile(archive) as z:
            assert len(z.namelist()) == len(paths) and z.testzip() is None
            for p in reversed(sources):
                assert p.build({})[0] == p.source
                result = z.read('TFT_v' + p.version + '_Studio.bin')
                raw = studio.crypto('decode', result) if p.wrapped else result
                version, parts = studio.parts(raw, False)
                assert p.version == version and raw[:128] == p.raw[:128]
                assert parts[studio.XIP] == p.render(edits)
                speed = next(x for x in layout.components(parts[studio.XIP]) if x['id']=='speed')
                assert [speed['x'], speed['y']] == [322, 163]
                image = root / (version + '.img')
                studio.run(dict(op='preview', version=version, dest=str(image), **request))
                preview(image, root / version, 219)
                studio.run(dict(op='preview', version=version, dest=str(image),
                                paths=paths, edits=model['edits']))
                preview(image, root / (version+'-default'), 240)
                print(version, 'OK', flush=True)


if __name__ == '__main__':
    main(sys.argv[1:])
