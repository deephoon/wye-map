"""map.json + check.json → 사람이 보는 결과물. AI를 쓰지 않음.

- 결과는 작업 폴더의 보이는 폴더 Wye/에 씀(재료 .wye/와 나눔)
- Wye/맵.html: 오프라인 한 장. 문제(고리와 근거 원문·분석 글)·물어볼 것·어긋난 값(검사 결과)·전체 지도·찾기
- 정합성: check.json(맵 검사)·map.json conflicts(자료 간 불일치)·verify(결과 문서 인용·판정 규칙)를 함께 보임
- Wye/위키/: 개요 1쪽 + 계층 7쪽. 항목마다 절 하나
- Wye/요약.md: 보낼 수 있는 한 장 — 결론·막힌 곳(분석 한 장 판정·조건)·자료 간 불일치·담당별 확인. 새 문장 없이 맵·분석에서 조립
- Wye/질문지.xlsx: 확인 질문(맵 빈 자리)·불일치 물을 것·분석 한 장 다음 확인을 물을 곳별로. 답·담당·기한 칸
- check.py를 먼저 돌려야 함(보류·질문을 check.json에서 읽음)
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analyze import assemble_chain  # noqa: E402
from check import load_segments, real_evidence  # noqa: E402
from profiles import load as load_profile  # noqa: E402
from verify import FOLDERS, verify_file  # noqa: E402
import xlsx  # noqa: E402

ONTOLOGY = HERE.parent / "data" / "ontology.json"
TEMPLATE = HERE.parent / "viewer" / "map.html"


def load(wye: Path) -> dict:
    """화면·위키에 쓸 자료를 한 묶음으로 모음."""
    onto = json.loads(ONTOLOGY.read_text(encoding="utf-8"))
    data = json.loads((wye / "map.json").read_text(encoding="utf-8"))
    checked = json.loads((wye / "check.json").read_text(encoding="utf-8"))
    sources = json.loads((wye / "sources.json").read_text(encoding="utf-8"))["files"]
    doc_path = {f["doc"]: rel for rel, f in sources.items()}
    pages, rows = {}, []
    seg_file = wye / "segments.jsonl"
    for line in seg_file.read_text(encoding="utf-8").splitlines() if seg_file.exists() else []:
        row = json.loads(line)
        pages[row["id"]] = row.get("page")
        rows.append(row)
    segments = load_segments(wye)
    lost = 0

    def located(items: list) -> list:
        """인용에 파일 이름 · 쪽 · 원문에 있는지(found) 붙이기.

        found는 check.json을 믿지 않고 다시 대조함. 검사 뒤에 맵을 고쳤거나 못 고친 오류가 남아 있을 수 있음.
        """
        nonlocal lost
        out = []
        for item in items or []:
            found = not real_evidence([item], segments)[1]
            lost += not found
            seg = item.get("segmentId") or ""
            out.append({**item, "doc": (seg or str(item.get("doc") or "")).split("-")[0], "page": pages.get(seg), "found": found})
            out[-1]["file"] = doc_path.get(out[-1]["doc"], "")
        return out

    held = checked.get("held", {})
    asked: dict[str, int] = {}
    for q in checked.get("questions", []):
        asked[q["entityId"]] = asked.get(q["entityId"], 0) + 1
    layers = [{"id": l["id"], "ko": l["ko"], "definition": l["definition"], "color": l["color"],
               "colorLight": l["color_light"]} for l in onto["layers"]]
    entities = []
    for e in data.get("entities", []):
        type_def = onto["entity_types"].get(e["type"], {})
        entities.append({**e, "evidence": located(e.get("evidence")), "typeKo": type_def.get("ko", e["type"]),
                         "layer": type_def.get("layer", "SCOPE"), "held": held.get(e["id"], []),
                         "questions": asked.get(e["id"], 0)})
    relations = []
    for r in data.get("relations", []):
        rule = onto["relation_types"].get(r["type"], {})
        relations.append({**r, "evidence": located(r.get("evidence")), "ko": rule.get("ko", r["type"]),
                          "inverseKo": rule.get("inverse_ko", r["type"]), "verbKo": rule.get("verb_ko", "")})
    profile = load_profile(wye)
    by_id = {e["id"]: e for e in data.get("entities", [])}
    chains = [c for c in (assemble_chain(by_id, data.get("relations", []), onto["problem_chain"], i) for i in by_id) if c]
    conflicts = [{**c, "claims": located(c.get("claims"))} for c in data.get("conflicts", [])]
    # 결과 문서 검사는 화면을 만들 때마다 새로 함(verify.json이 낡았을 수 있음)
    out = wye.parent / "Wye"
    documents = []
    for folder in FOLDERS:
        for path in sorted((out / folder).glob("*.md")):
            result = verify_file(path, segments, data, onto["problem_chain"])
            documents.append({**result, "path": f"{folder}/{path.name}", "name": path.stem, "text": path.read_text(encoding="utf-8")})
    quoted = {item.get("segmentId") for owner in (*entities, *relations) for item in owner["evidence"]}
    quoted |= {item.get("segmentId") for c in conflicts for item in c["claims"]}
    errors = checked.get("errors", [])
    if lost and not errors:
        errors = [f"맵을 고친 뒤 검사를 다시 하지 않음 — 원문에 없는 인용 {lost}개. check.py부터 다시 돌리기"]
    return {"brief": data.get("brief", ""), "title": data.get("title") or wye.parent.name,
            "verdictTitle": profile["analysis"]["verdictTitle"],
            "language": profile.get("language") if profile.get("language") in TEXT else "ko",
            "chains": chains, "conflicts": conflicts, "documents": documents,
            "segments": around(rows, quoted), "docs": doc_names(doc_path),
            "propNames": {name: {p["id"]: p["ko"] for p in kind.get("properties", [])} for name, kind in onto["entity_types"].items()},
            "checkErrors": errors, "warnings": checked.get("warnings", []),
            "layers": layers, "entities": entities, "relations": relations,
            "questions": checked.get("questions", []), "ok": checked.get("ok", False) and not errors,
            "errors": len(errors)}


def doc_names(doc_path: dict[str, str]) -> dict[str, str]:
    """문서 번호 → 화면에 쓸 이름. 확장자를 빼고, 그래서 이름이 겹치면 폴더와 확장자까지 붙임."""
    same = Counter(Path(rel).stem for rel in doc_path.values())
    return {doc: Path(rel).stem if same[Path(rel).stem] == 1 else "/".join(Path(rel).parts[-2:]) for doc, rel in doc_path.items()}


def around(rows: list[dict], wanted: set) -> dict[str, list[str]]:
    """인용이 든 조각마다 [앞 조각, 그 조각, 뒤 조각] 글. 화면에서 인용 앞뒤를 함께 읽으려는 것.

    앞뒤는 160자까지. 다른 문서이거나 뒤 조각이 다음 절 제목이면 빈칸.
    """
    clean = lambda text: re.sub(r"^#+\s*", "", text.strip())
    found = {}
    for i, row in enumerate(rows):
        if row["id"] not in wanted:
            continue
        near = lambda j: rows[j]["text"] if 0 <= j < len(rows) and rows[j]["doc"] == row["doc"] else ""
        before, after = clean(near(i - 1)), "" if near(i + 1).startswith("#") else clean(near(i + 1))
        found[row["id"]] = ["…" + before[-160:] if len(before) > 160 else before, clean(row["text"]),
                            after[:160] + "…" if len(after) > 160 else after]
    return found


def cite(item: dict) -> str:
    """근거 한 줄: 인용 — 파일 p.N."""
    where = item.get("file", "") + (f" p.{item['page']}" if item.get("page") else "")
    lost = "" if item.get("found", True) else " (원문에서 찾지 못한 인용)"
    return f"> {str(item.get('quote') or '').strip()}  \n> — `{where or item.get('segmentId') or item.get('doc') or ''}`{lost}"


def wiki(bundle: dict, out: Path) -> int:
    """위키 Markdown 쓰기. 쓴 쪽 수를 돌려줌."""
    out.mkdir(exist_ok=True)
    # 지난번에 만든 쪽만 지움. 사람이 넣은 문서는 그대로 둠
    page_name = lambda no, layer: f"{no}-{layer['id'].lower()}.md"
    for name in ("index.md", *(page_name(no, layer) for no, layer in enumerate(bundle["layers"], start=1))):
        (out / name).unlink(missing_ok=True)
    by_id = {e["id"]: e for e in bundle["entities"]}
    index = [f"# {bundle['title']}", "", bundle["brief"], "",
             f"항목 {len(bundle['entities'])} · 관계 {len(bundle['relations'])} · "
             f"보류 {sum(1 for e in bundle['entities'] if e['held'])} · 확인 질문 {len(bundle['questions'])}", "",
             "## 계층", ""]
    written = 1
    for no, layer in enumerate(bundle["layers"], start=1):
        members = [e for e in bundle["entities"] if e["layer"] == layer["id"]]
        name = page_name(no, layer)
        if not members:
            index.append(f"- {layer['ko']} — 아직 없음 · {layer['definition']}")
            continue
        index.append(f"- [{layer['ko']}]({name}) — {len(members)}개 · {layer['definition']}")
        lines = [f"# {layer['ko']}", "", layer["definition"], ""]
        for e in sorted(members, key=lambda x: -x.get("importance", 0)):
            lines += [f"## {e['title']}", "", f"*{e['typeKo']}*" + (" · **보류: " + ", ".join(e["held"]) + "**" if e["held"] else ""), ""]
            for key, label in (("definition", "무엇"), ("summary", "이 프로젝트에서"), ("whyItMatters", "왜 중요한가"),
                               ("whatWeKnow", "아는 것"), ("whatIsMissing", "모르는 것"), ("nextAction", "다음 행동")):
                if e.get(key):
                    lines.append(f"- **{label}**: {e[key]}")
            for key, value in (e.get("properties") or {}).items():
                lines.append(f"- `{key}`: {value}")
            links = [f"- {r['ko']} → {by_id[r['toId']]['title']}" for r in bundle["relations"] if r["fromId"] == e["id"] and r["toId"] in by_id]
            links += [f"- {r['inverseKo']} ← {by_id[r['fromId']]['title']}" for r in bundle["relations"] if r["toId"] == e["id"] and r["fromId"] in by_id]
            if links:
                lines += ["", "연결", *links]
            if e["evidence"]:
                lines += ["", "근거", *[cite(item) for item in e["evidence"]]]
            lines.append("")
        (out / name).write_text("\n".join(lines), encoding="utf-8")
        written += 1
    index += ["", "요약과 담당별 확인은 [../요약.md](<../요약.md>), 질문지는 `../질문지.xlsx`."]
    (out / "index.md").write_text("\n".join(index), encoding="utf-8")
    return written


# 결과 언어별 낱말. 분석 한 장 표시어(조건·다음 확인)는 두 언어 다 읽음
TEXT = {
    "ko": {"summary": "요약.md", "sheet": "질문지.xlsx", "title": "진단 요약", "blocked": "막힌 곳", "conflicts": "자료 간 불일치",
           "byOwner": "담당별 확인", "none": "기록된 불일치가 없습니다.", "more": "자세히", "noVerdict": "판정 없음", "gaps": "빈 자리",
           "tableHead": "| 무엇 | 문서마다 다른 값 | 물을 것 |", "sheetNote": "질문지 엑셀: `{sheet}` (답·담당·기한 칸을 채워 자료 폴더에 넣으면 다음 분석에서 근거로 읽힘)",
           "internalNote": "맵을 다듬을 내부 점검 {n}개는 질문지 두 번째 시트에 있습니다.", "srcGap": "맵 빈 자리", "srcConflict": "자료 간 불일치",
           "srcAnalysis": "분석", "tbd": "미정", "sheetAsk": "질문지", "sheetInternal": "내부 점검",
           "header": ["번호", "물을 곳", "질문", "출처", "관련 항목", "답(작성해 주십시오)", "담당", "기한", "wye-id"]},
    "en": {"summary": "Summary.md", "sheet": "Questions.xlsx", "title": "Diagnosis summary", "blocked": "Where it is blocked", "conflicts": "Conflicts between sources",
           "byOwner": "Checks by owner", "none": "No conflicts recorded.", "more": "Details", "noVerdict": "no verdict", "gaps": "Empty slots",
           "tableHead": "| What | Values by document | Ask |", "sheetNote": "Question sheet: `{sheet}` (fill answer, owner and due date and put it in the source folder — the next run reads it as evidence)",
           "internalNote": "{n} internal map checks are on the second sheet.", "srcGap": "map gap", "srcConflict": "conflict",
           "srcAnalysis": "analysis", "tbd": "TBD", "sheetAsk": "Questions", "sheetInternal": "Internal checks",
           "header": ["No", "Ask", "Question", "Source", "Related item", "Answer (please fill)", "Owner", "Due", "wye-id"]},
}
WHO_EN = {"고객 IT": "Client IT", "고객 현장": "Client site"}
VERDICT_EN = {"가능": "Feasible", "조건부 가능": "Conditionally feasible", "지금은 불가": "Not feasible now"}
LABELS = {"다음 확인": ("다음 확인", "Next checks", "Next check"), "조건": ("조건", "Conditions", "Condition")}


def section_lines(text: str, label: str) -> list[str]:
    """분석 한 장에서 '- **<label>**:' 줄과 그 아래 들여쓴 줄들(다음 '- **'까지). 영어 표시어도 읽음."""
    lines, on = [], False
    names = LABELS.get(label, (label,))
    for line in text.splitlines():
        if any(line.startswith(f"- **{name}**") for name in names):
            on = True
            rest = line.split(":", 1)[1].strip() if ":" in line else ""
            if rest:
                lines.append(rest)
            continue
        if on and (line.startswith("- **") or line.startswith("#")):
            break
        if on and line.strip():
            lines.append(line.strip().lstrip("-").strip())
    return lines


# 맵 구조 빈 자리 중 컨설턴트가 맵을 고쳐 닫을 것(고객에게 묻지 않음)
INTERNAL = "컨설턴트"


def who_of(text: str) -> tuple[str, str]:
    """'누구: 질문' 또는 '누구는/은 …' → (물을 곳, 질문). 못 가르면 ('미정', 원문)."""
    if ":" in text and len(text.split(":", 1)[0]) <= 30:
        head, rest = text.split(":", 1)
        return head.strip(), rest.strip()
    m = re.match(r"^(.{2,25}?)(?:에게는|에게|는|은) (.+)$", text)
    if m:
        return m.group(1).strip(), text
    # 영어: "Client IT: …"는 위에서, "Client IT should …"·"Client IT to …"는 여기서
    m = re.match(r"^([A-Z][\w &/.-]{1,30}?) (?:should|to|must|will|needs to) ", text)
    return (m.group(1).strip(), text) if m else ("미정", text)


def question_rows(bundle: dict, out: Path) -> list[dict]:
    """질문지 행: 맵 빈 자리 질문 + 불일치 물을 것 + 분석 한 장 다음 확인. 물을 곳 순으로."""
    t = TEXT[bundle["language"]]
    by_id = {e["id"]: e for e in bundle["entities"]}
    rows = []
    for q in bundle["questions"]:
        title = by_id.get(q["entityId"], {}).get("title", "")
        who = WHO_EN.get(q["askWho"], q["askWho"]) if bundle["language"] == "en" else q["askWho"]
        # body는 제목을 뗀 질문. 화면에서 같은 질문끼리 묶을 때 씀. 제목에 줄표가 있어도 되게 앞에서부터 뗌
        rows.append({"who": who or "미정", "question": q["text"], "body": q["text"].removeprefix(f"{title} — "),
                     "source": t["srcGap"], "about": title, "id": q["entityId"], "kind": "gap"})
    for c in bundle["conflicts"]:
        if c.get("ask"):
            who, question = who_of(c["ask"])
            rows.append({"who": who, "question": question, "source": f"{t['srcConflict']} · {c.get('topic', '')}",
                         "about": ", ".join(by_id[i]["title"] for i in c.get("entityIds", []) if i in by_id), "id": c.get("id", ""), "kind": "conflict"})
    for d in bundle["documents"]:
        if not d.get("problemId"):
            continue
        text = (out / d["path"]).read_text(encoding="utf-8")
        for line in section_lines(text, "다음 확인"):
            who, question = who_of(line)
            rows.append({"who": who, "question": question, "source": f"{t['srcAnalysis']} · {d['name']}", "about": d["name"], "id": d["problemId"], "kind": "analysis"})
    for r in rows:
        if r["who"] == "미정":
            r["who"] = t["tbd"]
    return sorted(rows, key=lambda r: (r["who"] == t["tbd"], r["who"]))


def summary(bundle: dict, out: Path, rows: list[dict]) -> None:
    """요약(요약.md / Summary.md): 보낼 수 있는 한 장. 문장은 맵·분석·불일치에서 가져옴."""
    t = TEXT[bundle["language"]]
    lines = [f"# {bundle['title']} — {t['title']}", "", bundle["brief"], ""]
    docs = [d for d in bundle["documents"] if d.get("problemId")]
    lines += [f"## {t['blocked']}", ""]
    if docs:
        for d in docs:
            text = (out / d["path"]).read_text(encoding="utf-8")
            head = next((l.strip() for l in text.splitlines() if l.startswith("**판정") or l.lower().startswith("**verdict")), "")
            verdict = d.get("verdict") or t["noVerdict"]
            lines.append(f"### {d['name']} — {VERDICT_EN.get(verdict, verdict) if bundle['language'] == 'en' else verdict}")
            if head:
                lines.append(head)
            for cond in section_lines(text, "조건"):
                lines.append(f"- {cond}")
            lines += [f"- {t['more']}: [{d['path']}](<{d['path']}>)", ""]
    else:
        for c in sorted(bundle["chains"], key=lambda c: -len(c["missing"]))[:3]:
            lines.append(f"- **{c['problem']['title']}** — {t['gaps']}: {', '.join(c['missing']) or '-'}")
        lines.append("")
    lines += [f"## {t['conflicts']}", ""]
    if bundle["conflicts"]:
        lines += [t["tableHead"], "|---|---|---|"]
        for c in bundle["conflicts"]:
            values = " / ".join(f"{x['value']} [{x['doc'] or '?'}]" for x in c["claims"])
            lines.append(f"| {c['topic']} | {values} | {c.get('ask', '')} |")
    else:
        lines.append(t["none"])
    lines += ["", f"## {t['byOwner']}", ""]
    current = None
    internal = [r for r in rows if r["who"] == INTERNAL]
    for r in [r for r in rows if r["who"] != INTERNAL]:
        if r["who"] != current:
            current = r["who"]
            lines += ["", f"**{current}**"]
        lines.append(f"- {r['question']} _({r['source']})_")
    lines += ["", t["sheetNote"].format(sheet=t["sheet"]), t["internalNote"].format(n=len(internal)) if internal else ""]
    (out / t["summary"]).write_text("\n".join(lines), encoding="utf-8")


def answered(path: Path) -> bool:
    """질문지에 사람이 답 · 담당 · 기한(F~H열)을 하나라도 적었는지. 읽지 못하는 파일은 적은 것으로 봄(지우지 않으려고)."""
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if not name.startswith("xl/worksheets/sheet"):
                    continue
                for cell in ElementTree.fromstring(z.read(name)).iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
                    if re.fullmatch(r"[FGH](?!1$)\d+", cell.get("r", "")) and "".join(cell.itertext()).strip():
                        return True
    except (zipfile.BadZipFile, ElementTree.ParseError):
        return True
    return False


def question_sheet(rows: list[dict], out: Path, language: str = "ko") -> Path | None:
    """질문지(질문지.xlsx / Questions.xlsx): 첫 시트는 고객·담당에게 물을 것(출처별 색, 숨은 id 열), 둘째 시트는 내부 점검.

    답을 적은 질문지가 이미 있으면 덮지 않고 이름을 바꿔 남김. 남긴 파일 경로를 돌려줌.
    """
    t = TEXT[language]
    fill = lambda src: "warn" if src.startswith(t["srcConflict"]) else "info" if src.startswith(t["srcAnalysis"]) else None
    ask = [r for r in rows if r["who"] != INTERNAL]
    internal = [r for r in rows if r["who"] == INTERNAL]
    sheet = lambda name, items: {"name": name, "header": t["header"], "fills": [fill(r["source"]) for r in items],
                                 "rows": [[i + 1, r["who"], r["question"], r["source"], r["about"], "", "", "", r["id"]] for i, r in enumerate(items)],
                                 "widths": [6, 18, 60, 26, 22, 44, 12, 12, 8], "hidden": [8]}
    target, kept = out / t["sheet"], None
    if target.exists() and answered(target):
        kept = target.with_name(f"{target.stem} {datetime.fromtimestamp(target.stat().st_mtime):%Y%m%d-%H%M%S}{target.suffix}")
        target.replace(kept)
    xlsx.write(target, [sheet(t["sheetAsk"], ask)] + ([sheet(t["sheetInternal"], internal)] if internal else []))
    return kept


def main() -> int:
    """맵·요약·질문지·위키를 쓰고 열 경로를 출력."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wye", nargs="?", default=".wye")
    args = parser.parse_args()
    wye = Path(args.wye).resolve()
    if not (wye / "check.json").exists():
        print("check.json 없음 — 먼저 check.py를 돌리십시오")
        return 1
    bundle = load(wye)
    out = wye.parent / "Wye"
    out.mkdir(exist_ok=True)
    rows = question_rows(bundle, out)
    bundle.update(asks=rows, nobody=TEXT[bundle["language"]]["tbd"], internal=INTERNAL)
    bundle["files"] = {"summary": TEXT[bundle["language"]]["summary"], "sheet": TEXT[bundle["language"]]["sheet"]}
    # 원문에 <script>나 <!-- 가 있어도 화면이 깨지지 않게 꺾쇠를 모두 바꿈
    payload = json.dumps(bundle, ensure_ascii=False).replace("<", "\\u003c")
    page = TEMPLATE.read_text(encoding="utf-8")
    page = page.replace("__TITLE__", html.escape(bundle["title"])).replace("__DATA__", payload)
    (out / "맵.html").write_text(page, encoding="utf-8")
    pages = wiki(bundle, out / "위키")
    summary(bundle, out, rows)
    kept = question_sheet(rows, out, bundle["language"])
    if kept:
        print(f"알림 답을 적은 질문지를 {kept.name}(으)로 남김 — 분석에 쓰려면 자료 폴더로 옮기기")
    state = "" if bundle["ok"] else f" (검사 오류 {bundle['errors']}건 남음)"
    print(f"맵 {out / '맵.html'} · 요약 {out / bundle['files']['summary']} · 질문지 {out / bundle['files']['sheet']}({len(rows)}개) · 위키 {pages}쪽{state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
