#!/usr/bin/env python3
"""i18n checks for the personal fork sync workflow.

report: count untranslated keys (with key list), detect stale translations
(English source changed since the recorded hash while Japanese stayed),
scan for hardcoded UI strings reintroduced by upstream, write the issue
body, and refresh the English-source hash baseline.
readd-hc <sha>: re-add fork-only hc_* English entries from a previous
commit if an upstream merge dropped them.
"""
import hashlib, json, os, re, subprocess, sys
import xml.etree.ElementTree as ET
from pathlib import Path

HASH_FILE = Path('.github/i18n/en-hashes.json')

def strings(path):
    if not Path(path).exists():
        return {}
    out = {}
    for el in ET.parse(path).getroot():
        if el.tag in ('string', 'plurals') and el.get('translatable') != 'false':
            out[el.get('name')] = ''.join(el.itertext())
    return out

def en_files():
    return sorted(Path('.').glob('*/src/*/res/values/strings.xml')) + \
           sorted(Path('.').glob('*/*/src/*/res/values/strings.xml'))

def report():
    hashes = json.loads(HASH_FILE.read_text()) if HASH_FILE.exists() else {}
    new_hashes, missing_all, stale_all = {}, [], []
    for en in en_files():
        ja = en.parent.parent / 'values-ja' / 'strings.xml'
        en_s, ja_s = strings(en), strings(ja)
        for k, v in en_s.items():
            h = hashlib.md5(v.encode()).hexdigest()[:12]
            new_hashes[f"{en}:{k}"] = h
            if k not in ja_s:
                missing_all.append(f"{en}: {k}")
            elif hashes.get(f"{en}:{k}") not in (None, h):
                stale_all.append(f"{en}: {k}")
    hardcoded = []
    pat = re.compile(r'(?:Text\(|contentDescription = )"[A-Z][^"$]{1,90}"')
    for kt in Path('.').glob('**/src/main/**/*.kt'):
        if pat.search(kt.read_text(errors='ignore')):
            hardcoded.append(str(kt))
    HASH_FILE.parent.mkdir(parents=True, exist_ok=True)
    HASH_FILE.write_text(json.dumps(new_hashes, sort_keys=True, indent=0))
    body = []
    if missing_all:
        body += [f"## 未翻訳 {len(missing_all)}件", ""] + [f"- `{m}`" for m in missing_all[:200]]
        if len(missing_all) > 200: body.append(f"- …他{len(missing_all)-200}件")
        body.append("")
    if stale_all:
        body += [f"## 陳腐化の可能性（英語原文が変わった訳）{len(stale_all)}件", ""] + [f"- `{s}`" for s in stale_all[:200]]
        body.append("")
    if hardcoded:
        body += [f"## 直書きUI文字列が残るファイル {len(hardcoded)}件", ""] + [f"- `{h}`" for h in hardcoded[:50]]
        body.append("")
    Path('/tmp/i18n-issue.md').write_text("\n".join(body))
    Path('/tmp/untranslated.txt').write_text(str(len(missing_all) + len(stale_all)))
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        f.write(f"count={len(missing_all)}\nstale={len(stale_all)}\n")
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
        f.write(f"## Untranslated strings: {len(missing_all)} / stale: {len(stale_all)} / hardcoded files: {len(hardcoded)}\n")
    print(f"Untranslated: {len(missing_all)}, stale: {len(stale_all)}, hardcoded files: {len(hardcoded)}")

def readd_hc(sha):
    files = subprocess.check_output(['git','ls-tree','-r','--name-only',sha], text=True).splitlines()
    for rel in files:
        if not rel.endswith('/res/values/strings.xml'):
            continue
        old = subprocess.check_output(['git','show',f'{sha}:{rel}'], text=True)
        hc = re.findall(r' *<string name="(hc_[^"]+)">.*?</string>\n', old)
        if not hc:
            continue
        cur = Path(rel)
        if not cur.exists():
            continue
        t = cur.read_text()
        add = ''.join(re.findall(r' *<string name="(?:' + '|'.join(hc) + r')">.*?</string>\n', old)
                      ) if False else ''
        for line in re.findall(r' *<string name="hc_[^"]+">.*?</string>\n', old):
            name = re.search(r'name="(hc_[^"]+)"', line).group(1)
            if f'name="{name}"' not in t:
                add += line
        if add:
            cur.write_text(t.replace('</resources>', add + '</resources>'))
            print(f"re-added hc entries to {rel}")

if __name__ == '__main__':
    if sys.argv[1] == 'report':
        report()
    elif sys.argv[1] == 'readd-hc':
        readd_hc(sys.argv[2])
