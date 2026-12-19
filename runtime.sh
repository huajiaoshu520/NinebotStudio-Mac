#!/bin/bash
# Build the private, relocatable Python used by the editor and the QEMU bridge.
set -euo pipefail
cd "$(dirname "$0")"
studio="$PWD"
prefix=/opt/homebrew/opt/python@3.14
framework="$prefix/Frameworks/Python.framework/Versions/3.14"
build_python="$prefix/bin/python3.14"
if [[ ! -x "$build_python" || ! -f "$framework/Python" ]]; then
    echo "构建时需要 Apple 芯片版 Homebrew Python 3.14。" >&2
    exit 1
fi
build=$(mktemp -d "$studio/runtime-build.XXXXXXXX")
relocation=$(mktemp -d /private/tmp/tft-runtime.XXXXXXXX)
trap 'rm -rf "$build" "$relocation"' EXIT
dest="$build/runtime"
mkdir -p "$dest/bin" "$dest/lib/python3.14/lib-dynload"
cp "$framework/lib/python3.14/LICENSE.txt" "$dest/PYTHON-LICENSE.txt"
cp "$framework/Python" "$dest/lib/libpython3.14.dylib"
chmod u+w "$dest/lib/libpython3.14.dylib"
install_name_tool -id '@executable_path/../lib/libpython3.14.dylib' "$dest/lib/libpython3.14.dylib"
codesign --force --sign - --timestamp=none "$dest/lib/libpython3.14.dylib"

# Resolve the library root from this executable. Do not allow a user's shell
# paths, virtual environment or site packages to shadow the app's modules.
cat > "$build/main.c" <<'C'
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    char self[PATH_MAX], home[PATH_MAX];
    uint32_t size = sizeof self;
    if (_NSGetExecutablePath(self, &size) || !realpath(self, home)) return 1;
    for (int i = 0; i < 2; ++i) {
        char *end = strrchr(home, '/');
        if (!end) return 1;
        *end = '\0';
    }
    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.use_environment = 0;
    config.user_site_directory = 0;
    config.site_import = 0;
    config.write_bytecode = 0;
    config.parse_argv = 1;
    PyStatus st = PyConfig_SetBytesString(&config, &config.home, home);
    if (!PyStatus_Exception(st)) st = PyConfig_SetBytesArgv(&config, argc, argv);
    if (!PyStatus_Exception(st)) st = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(st)) Py_ExitStatusException(st);
    return Py_RunMain();
}
C
xcrun clang -O2 -arch arm64 -I"$framework/Headers" "$build/main.c" \
    -L"$dest/lib" -lpython3.14 -o "$dest/bin/python3"
codesign --force --sign - --timestamp=none "$dest/bin/python3"

# Only application dependencies. In particular hashlib uses CPython's built-in
# MD5/SHA modules, so no OpenSSL, Homebrew, pip or system Python is required.
"$build_python" -IBS - "$framework/lib/python3.14" "$dest/lib" <<'PY'
import pathlib, py_compile, shutil, sys, zipfile
source, lib = map(pathlib.Path, sys.argv[1:])
modules = """
_bisect _blake2 _bz2 _codecs_cn _codecs_hk _codecs_iso2022 _codecs_jp _codecs_kr
_codecs_tw _csv _heapq _json _md5 _multibytecodec _pickle _posixsubprocess
_queue _random _sha1 _sha2 _sha3 _socket _struct _uuid array binascii fcntl
grp math mmap resource select termios unicodedata zlib
"""
for name in modules.split():
    extension, = (source / "lib-dynload").glob(name + ".cpython-314-*.so")
    shutil.copy2(extension, lib / "python3.14/lib-dynload" / extension.name)
packages = """
collections compression concurrent email encodings html importlib json logging
pathlib re tomllib unittest urllib zipfile
"""
files = [p for p in source.glob("*.py") if not p.name.startswith("_sysconfigdata")]
for package in packages.split():
    files.extend((source / package).rglob("*.py"))
# The GUI starts a short-lived worker per operation. Ship precompiled modules
# so a slider or file change does not recompile the standard library each time.
scratch = lib.parent.parent / "module.pyc"
with zipfile.ZipFile(lib / "python314.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(files):
        relative = p.relative_to(source).as_posix()
        py_compile.compile(str(p), cfile=str(scratch), dfile=relative, doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        z.writestr(relative + "c", scratch.read_bytes())
PY

# Check every Mach-O dependency before exercising the relocated copy.
for file in "$dest/bin/python3" "$dest/lib/"*.dylib "$dest/lib/python3.14/lib-dynload/"*.so; do
    codesign --verify "$file"
    otool -L "$file" | awk '
        NR == 1 {next}
        $1 ~ /^\/usr\/lib\// || $1 ~ /^\/System\/Library\// {next}
        $1 == "@executable_path/../lib/libpython3.14.dylib" {next}
        {print "Unexpected dependency: " $1 > "/dev/stderr"; exit 1}'
done
testroot="$relocation/测试 应用.app/Contents/Resources"
mkdir -p "$testroot"
mv "$dest" "$testroot/runtime"
cp background.py boot.py simulator.py studio.py layout.py "$testroot/"
mkdir "$testroot/sim"
cp sim/*.py sim/*.ttf "$testroot/sim/"
(
    cd "$testroot"
    env -i PATH=/usr/bin:/bin LANG=en_US.UTF-8 PYTHONHOME="$testroot/runtime" \
        PYTHONPATH=/does/not/exist "$testroot/runtime/bin/python3" -B -u - <<'PY'
import hashlib, io, pathlib, sys, zipfile, zlib
import boot, layout, simulator, studio
root = pathlib.Path.cwd() / "runtime"
assert pathlib.Path(sys.prefix).resolve() == root.resolve()
assert all(not p or pathlib.Path(p).is_relative_to(root) for p in sys.path[1:]), sys.path
assert hashlib.md5(b"abc").hexdigest() == "900150983cd24fb0d6963f7d28e17f72"
assert studio.sha(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
assert zlib.decompress(zlib.compress(b"ok")) == b"ok"
tmp = io.BytesIO()
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("文件", b"test")
with zipfile.ZipFile(tmp) as z:
    assert z.read("文件") == b"test"
print("独立运行时校验通过", sys.version.split()[0], sys.prefix)
PY
)
if [[ -e runtime ]]; then
    [[ -f runtime/PYTHON-LICENSE.txt && -x runtime/bin/python3 ]] || exit 1
    mv runtime "$build/old"
fi
mv "$testroot/runtime" "$studio/runtime"
du -sh "$studio/runtime"
