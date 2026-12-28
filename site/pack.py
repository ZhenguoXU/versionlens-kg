"""Validate and copy the local Quarto output to a single, offline HTML file."""
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
FILES = ('_quarto.yml', 'index.qmd', '_shell.html', 'style.css', 'app.js', 'notes.js',
         'cases.js', 'export_cases.py', 'pack.py', 'README.md', '.gitignore')


class OfflineCheck(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('link', 'iframe', 'img', 'source', 'embed', 'object') or attrs.get('src'):
            raise ValueError('Unbundled element: ' + tag)
        if tag == 'use' and not attrs.get('href', '').startswith('#'):
            raise ValueError('Nonlocal reference')


def package(output, zip_it):
    result = ROOT / '_site' / 'index.html'
    raw = result.read_text(encoding='utf8').lstrip()
    if not raw.lower().startswith('<!doctype html>'):
        raw = '<!DOCTYPE html>\n' + raw
    OfflineCheck().feed(raw)
    if '<html lang="zh-CN">' not in raw or 'VersionLens-KG' not in raw:
        raise ValueError('Unexpected template')
    for name in ('cases.js', 'notes.js', 'app.js'):
        if (ROOT/name).read_text(encoding='utf8') not in raw:
            raise ValueError('Missing or stale inline script: ' + name)
    js = (ROOT/'cases.js').read_text(encoding='utf8')
    snap = json.loads(js.removeprefix('window.VL_DATA = ').strip().removesuffix(';'))
    labels = set(re.findall(r'^  ([a-z_0-9]+): \[', (ROOT/'notes.js').read_text(encoding='utf8'), re.M))
    if labels != {c['id'] for c in snap['cases']}:
        raise ValueError('Synchronize the editorial annotations in notes.js')
    css = re.search(r'<style[^>]*>(.*?)</style>', raw, flags=re.S)
    if not css or '@import' in css[1] or 'url(' in css[1] or '.intro' not in css[1]:
        raise ValueError('Check styles for missing or external resources')
    if Counter(c['state'] for c in snap['cases']) != Counter(risk=10, not_impacted=6, unknown=24):
        raise ValueError('P0 results changed. Review version-specific explanations before packaging.')
    destination = output / 'VersionLens-KG.html'
    if destination.exists():
        raise FileExistsError('Choose another empty folder for the preview copy.')
    output.mkdir(parents=True, exist_ok=True)
    destination.write_text(raw, encoding='utf-8', newline='\n')
    print('Checked',len(labels),'annotated cases and', len(snap['evidence']),'evidence entries')
    print(destination)
    if zip_it:
        package_path = output / 'VersionLens-KG-Quarto.zip'
        with ZipFile(package_path, 'x', compression=ZIP_DEFLATED) as archive:
            for name in FILES:
                archive.write(ROOT/name, 'versionlens-kg-site/'+name)
        print(package_path)


if __name__ == '__main__':
    package(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT/'preview', '--zip' in sys.argv[2:])
