"""Optional UI test. Opens the app on the signed-in Mac desktop."""
from pathlib import Path
import json, os, subprocess, sys, tempfile, shutil

root = Path(__file__).resolve().parents[1]
app = root / 'dist/TFT Studio.app/Contents/MacOS/TFTStudio'
assert len(sys.argv) == 3, 'Supply two stock BIN paths'
files = [str(Path(name).resolve(strict=True)) for name in sys.argv[1:]]
with tempfile.TemporaryDirectory(prefix='TFT Studio GUI ') as folder:
    work = Path(folder)
    shutil.copyfile(root / 'web/stock.png', work / 'test.png')
    project = dict(format='tft-studio-1', sources=files, edits={})
    (work/'input.tftproj').write_text(json.dumps(project))
    subprocess.run([str(app)], env={**os.environ, 'TFTSTUDIO_TEST_DIR': folder},
                   timeout=120, check=True)
    result = json.loads((work/'result.json').read_text())
    print(result)
    info = result['info']
    assert not info.get('error') and not result.get('lastError')
    assert info['exported'] and info['drag'] == [322,175] and info['park'] == [354,185] and info['layers']==20
    assert all(info[v][1] > 0 for v in ('2.5.15','2.5.17'))
