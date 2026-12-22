"""Check public GitHub releases. Never install or run downloaded software."""
import json
import re
from urllib.request import Request, urlopen

from . import __version__

PROJECT = 'qry6868/PBZ-Editor'
RELEASES = f'https://github.com/{PROJECT}/releases'


def newest_release(releases, current=__version__):
    latest = tuple(map(int, current.split('.')))
    tag = None
    for release in releases:
        name = release.get('tag_name', '')
        if release.get('draft') or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', name):
            continue
        version = tuple(map(int, name[1:].split('.')))
        asset = 'PBZ-Editor-' + name[1:] + '-windows-x64.zip'
        if version > latest and any(a.get('name') == asset and a.get('state') == 'uploaded'
                                    for a in release.get('assets', [])):
            latest, tag = version, name
    return tag


def check_release():
    request = Request(f'https://api.github.com/repos/{PROJECT}/releases?per_page=20',
                      headers={'User-Agent': 'PBZ-Editor', 'Accept': 'application/vnd.github+json'})
    with urlopen(request, timeout=5) as response:
        releases = json.loads(response.read(2_000_000))
    if not isinstance(releases, list):
        raise ValueError('Invalid GitHub release list')
    return newest_release(releases)
