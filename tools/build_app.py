"""tools/template.html(화면)에 data/ 폴더의 자료를 넣어 index.html을 만든다.

화면이나 동작은 template.html에서 고친다. index.html은 실행할 때마다 새로 만들어진다.
"""
import base64
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
src = (ROOT / "tools" / "template.html").read_text(encoding="utf-8")


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


index = load(DATA / "index.json")
if not index.get("title"):
    raise SystemExit('data/index.json에 "title"(화면 제목)을 적어 주세요')
bundle = {
    "index": index,
    "exams": {k: load(DATA / "exams" / f"{k}.json") for k in index["exams"]},
    "figures": {p.relative_to(DATA / "figures").as_posix():
                "data:image/svg+xml;base64," + base64.b64encode(p.read_bytes()).decode()
                for p in sorted((DATA / "figures").rglob("*.svg"))},
}
text = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
out, count = re.subn(r'(<script id="data" type="application/json">).*?(</script>)',
                     lambda m: m[1] + text + m[2], src, count=1, flags=re.S)
if count != 1:
    raise SystemExit("template.html에서 data 블록을 찾지 못함")
(ROOT / "index.html").write_text(out, encoding="utf-8")
print(f"index.html: 회차 {len(index['exams'])}개, 문제 {sum(len(e['questions']) for e in bundle['exams'].values())}개")
