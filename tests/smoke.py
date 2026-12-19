"""Run from the built app's Python. Use only user-provided, unmodified BINs."""
from pathlib import Path
import json
import select
import subprocess
import sys
import tempfile
import time
import zipfile

resources = Path(__file__).resolve().parents[1] / 'dist/TFT Studio.app/Contents/Resources'
sys.path.insert(0, str(resources))
import studio
import layout
import boot


def preview(image, folder):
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
                assert (folder / 'screen.png').read_bytes().startswith(studio.sig)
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
    assert len(paths) == 2, 'Supply both original BINs'
    model = studio.load(paths)
    assert sorted(model['versions']) == ['2.5.15', '2.5.17']
    assert len(model['layers']) == 20 and len(model['gallery']) == 446
    assert model['edits']['positions'] == {'speed':[322,184],'park':[347,182]}
    sources = studio.source_list(list(map(Path, paths)))
    with tempfile.TemporaryDirectory(prefix='TFT Studio ') as directory:
        root = Path(directory)
        legacy = root / 'legacy.tftproj'
        legacy.write_text(json.dumps(dict(format='tft-studio-1', sources=model['paths'],
                                         edits={'positions':{'speed':[324,163]}})))
        assert studio.load([legacy])['edits']['positions'] == {'speed':[324,201], 'park':[351,173]}
        for src in sources:
            for coords, expected in [({},{}),({'park':[347,182]},{'park':(-2,0)}),
                                     ({'speed':[322,184]},{'speed':(0,-26)}),
                                     (model['edits']['positions'],{'park':(-2,0),'speed':(0,-26)})]:
                assert layout._read(src.render({'positions':coords})) == expected
        movie = studio.run(dict(op='boot', file=str(resources/'web/stock.png'), paths=paths))['movie']
        boot.validate(studio.un64(movie))
        edits = {'positions': {'speed': [322, 163]}, 'movie': movie}
        request = dict(paths=paths, edits=edits)
        project = root / '测试.tftproj'
        studio.run(dict(op='save', dest=str(project), **request))
        assert studio.load([str(project)])['edits'] == edits
        archive = root / 'test.zip'
        studio.run(dict(op='export', dest=str(archive), **request))
        with zipfile.ZipFile(archive) as z:
            assert len(z.namelist()) == 2 and z.testzip() is None
            for p in sources:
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
                preview(image, root / version)
                print(version, 'OK', flush=True)


if __name__ == '__main__':
    main(sys.argv[1:])
