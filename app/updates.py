"""Проверка доступных версий движков."""
import json
import re
import urllib.request

BDS_PAGE = "https://www.minecraft.net/en-us/download/server/bedrock"
PAPER_API = "https://api.papermc.io/v2/projects/paper"


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 CraftHearth/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def bedrock_versions():
    html = _get(BDS_PAGE).decode("utf-8", "replace")
    found = sorted(set(re.findall(r"bedrock-server-(\d+\.\d+\.\d+\.\d+)\.zip", html)), reverse=True)
    return found


def java_versions():
    data = json.loads(_get(PAPER_API))
    return list(reversed(data.get("versions", [])))[:10]


def latest(engine):
    if engine == "bedrock":
        v = bedrock_versions()
        return v[0] if v else None
    if engine == "java":
        v = java_versions()
        return v[0] if v else None
    return None
