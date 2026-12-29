"""Build a portable Skill from committed files. Requires Git and FFmpeg."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from _build_info import snapshot_info

NOTE = """
## 轻量版

内置 19 套主题的压缩底图，支持用户提供的图片。高清底图、原尺寸摄影示例和 PPTX 循环光效 GIF 可从
[完整版](https://github.com/Isaac-ingrid/otto-slide) 获取。创意主题保留 HTML 动效、PPTX 静态底图和原生入场动画。
在 Skill 目录运行 `python scripts/quick_start.py --demo` 即可检查安装并生成三页书店样稿。需要图表工作簿时加上 `--install-charts`，允许在当前 Python 环境中按需安装 python-pptx。
"""

def encode(path, data):
    width = 480
    if path.stem in ('cover', 'diagram', 'reading') or path.stem.startswith('press-'):
        width = 192
    if 'previews' in path.parts:
        width = 160
    if path.suffix == '.jpg':
        return subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-vf', 'scale=224:-2',
                               '-frames:v', '1', '-q:v', '6', '-c:v', 'mjpeg', '-f', 'image2pipe', 'pipe:1'],
                              input=data, stdout=subprocess.PIPE, check=True).stdout
    vf = (f"scale=w='min(iw,{width})':h=-1:flags=lanczos,split[a][b];"
          "[a]palettegen=max_colors=56[p];[b][p]paletteuse=dither=none")
    result = subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-filter_complex', vf,
                             '-frames:v', '1', '-pix_fmt', 'pal8', '-compression_level', '9',
                             '-c:v', 'png', '-f', 'image2pipe', 'pipe:1'],
                            input=data, stdout=subprocess.PIPE, check=True).stdout
    if not result.startswith(b'\x89PNG'):
        raise ValueError(path)
    return min(data, result, key=len)

def build(src, output):
    # Avoid pulling private files from a dirty checkout.
    commit = subprocess.check_output(["git", "rev-parse", "--verify", src + "^{commit}"],
                                     cwd=ROOT, text=True).strip()
    runtime = {}
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / 'snapshot.zip'
        subprocess.run(['git', 'archive', '--format=zip', '-o', str(snapshot),
                        commit, '--', 'SKILL.md', 'LICENSE', 'THIRD_PARTY_LICENSES.txt', 'scripts', 'assets', 'references'],
                       check=True, cwd=ROOT)
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(snapshot) as z, zipfile.ZipFile(output, 'w') as out:
            def add(name, data):
                info = zipfile.ZipInfo('otto-slide/' + name)
                info.external_attr = 0o100644 << 16
                out.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

            for name in sorted(z.namelist()):
                if name.endswith('/'):
                    continue
                path = Path(name)
                if path.is_absolute() or '..' in path.parts or '\\' in name:
                    raise ValueError(name)
                if any(s in name.lower() for s in ('pilot', 'studio', '_imports', '.exe', '.env')):
                    raise ValueError('Unexpected runtime file ' + name)
                if name.startswith('assets/readme/') or path.suffix == '.gif':
                    continue
                data = z.read(name)
                if name == 'SKILL.md':
                    data += NOTE.encode()
                if path.suffix in ('.png', '.jpg') and len(data) > 12000:
                    data = encode(path, data)
                if name == 'SKILL.md' or (path.parent == Path('scripts') and path.suffix == '.py'):
                    runtime[name] = data
                add(name, data)
            info = dict(snapshot_info(runtime), edition='public-lite', source_commit=commit)
            add('build-info.json', json.dumps(info, sort_keys=True, indent=2).encode())
            add('README.md', ('# otto-slide\n\n[中文安装与试做](https://isaac-ingrid.github.io/otto-slide/)\n' + NOTE).encode())
    print(output, output.stat().st_size, hashlib.sha256(output.read_bytes()).hexdigest())

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ref', default='HEAD')
    args = parser.parse_args()
    build(args.ref, args.output)
