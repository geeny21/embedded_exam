"""data/ 폴더의 자료를 index.html에 넣는다. index.html의 자료 부분만 바꾸고 화면은 그대로 둔다."""
import base64
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
src = (ROOT / "index.html").read_text(encoding="utf-8")


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


index = load(DATA / "index.json")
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
    raise SystemExit("index.html에서 data 블록을 찾지 못함")
(ROOT / "index.html").write_text(out, encoding="utf-8")
print(f"index.html: 회차 {len(index['exams'])}개, 문제 {sum(len(e['questions']) for e in bundle['exams'].values())}개")
