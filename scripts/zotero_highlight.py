#!/usr/bin/env python3
"""
Zotero PDF annotation 관리 도구 (하이라이트/영역선택/삭제/중복제거).

사용법:
  # 하이라이트 추가
  python3 zotero_highlight.py highlight --pdf-path paper.pdf --item-key ABC123 --quotes-json quotes.json

  # PDF 페이지 렌더링 (Claude Vision용)
  python3 zotero_highlight.py render-page --pdf-path paper.pdf --page 10

  # 영역(figure/table) annotation 추가
  python3 zotero_highlight.py area --pdf-path paper.pdf --item-key ABC123 --page 10 --rect 62 82 535 213 --comment "Table 2"

  # 특정 annotation 삭제 (annotation key 지정)
  python3 zotero_highlight.py delete --item-key ABC123 --keys 39MAREDM YSWR726M

  # 중복 annotation 탐지 (dry-run)
  python3 zotero_highlight.py dedup --item-key ABC123 --dry-run

  # 중복 annotation 제거 (실제 삭제)
  python3 zotero_highlight.py dedup --item-key ABC123

quotes JSON 포맷:
  [{"text": "검색 문장", "page": 3, "color": "#ffd400", "comment": "메모"}, ...]
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import urllib.request
import urllib.error

try:
    import fitz  # PyMuPDF
    HAS_FITZ = True
except ImportError:
    HAS_FITZ = False

# Zotero 기본 색상 팔레트
COLORS = {
    "yellow": "#ffd400",
    "green": "#5fb236",
    "blue": "#2ea8e5",
    "red": "#ff6666",
    "purple": "#a28ae5",
}

ZOTERO_URL = "http://127.0.0.1:23119"


def discover_token():
    """Zotero prefs.js에서 JS Bridge 토큰을 자동 탐색."""
    # macOS
    pattern = os.path.expanduser(
        "~/Library/Application Support/Zotero/Profiles/*/prefs.js"
    )
    # Linux fallback
    if not glob.glob(pattern):
        pattern = os.path.expanduser("~/.zotero/zotero/*/prefs.js")

    for prefs_path in glob.glob(pattern):
        try:
            with open(prefs_path, "r", encoding="utf-8") as f:
                for line in f:
                    m = re.search(
                        r'extensions\.zotero\.js-bridge\.token"?\s*,\s*"([^"]+)"',
                        line,
                    )
                    if m:
                        return m.group(1)
        except OSError:
            continue
    return None


def make_sort_index(page_index, y_pos):
    """Zotero sortIndex 생성: PPPPP|YYYYYY|NNNNN"""
    return f"{page_index:05d}|{int(y_pos):06d}|00000"


def escape_js(s):
    """JS 문자열 이스케이프"""
    return s.replace('\\', '\\\\').replace('"', '\\"').replace("'", "\\'").replace('\n', ' ')


def find_quote_rects(doc, text, page_num):
    """PDF에서 텍스트 좌표를 찾아 Zotero annotation용 rect 리스트 반환."""
    page = doc[page_num - 1]
    page_height = page.rect.height

    instances = page.search_for(text)

    # 전체 텍스트로 못 찾으면 앞부분 50자로 재시도
    if not instances and len(text) > 50:
        instances = page.search_for(text[:50])

    if not instances:
        return None, None

    # PyMuPDF 좌표 → PDF 좌표 (y축 반전)
    rects = []
    min_y_pdf = float('inf')
    for r in instances:
        pdf_rect = [
            round(r.x0, 2),
            round(page_height - r.y1, 2),
            round(r.x1, 2),
            round(page_height - r.y0, 2),
        ]
        rects.append(pdf_rect)
        min_y_pdf = min(min_y_pdf, pdf_rect[1])

    return rects, min_y_pdf


def generate_highlight_js(item_key, annotations):
    """하이라이트 생성 JS 코드."""
    parts = []
    parts.append(f"var item = await Zotero.Items.getByLibraryAndKeyAsync(Zotero.Libraries.userLibraryID, '{item_key}');")
    parts.append("if (!item) { return 'ERROR: item not found'; }")
    parts.append("var count = 0;")
    parts.append("")

    for ann in annotations:
        position = json.dumps({"pageIndex": ann["page_index"], "rects": ann["rects"]})
        sort_index = make_sort_index(ann["page_index"], ann["min_y"])

        parts.append(f"// Page {ann['page']}: {ann['comment']}")
        parts.append("{")
        parts.append(f'  var a = new Zotero.Item("annotation");')
        parts.append(f"  a.libraryID = item.libraryID;")
        parts.append(f"  a.parentID = item.id;")
        parts.append(f'  a.annotationType = "highlight";')
        parts.append(f'  a.annotationText = "{escape_js(ann["text"])}";')
        parts.append(f'  a.annotationColor = "{ann["color"]}";')
        parts.append(f'  a.annotationComment = "{escape_js(ann["comment"])}";')
        parts.append(f'  a.annotationPageLabel = "{ann["page"]}";')
        parts.append(f'  a.annotationSortIndex = "{sort_index}";')
        parts.append(f"  a.annotationPosition = JSON.stringify({position});")
        parts.append(f"  await a.saveTx();")
        parts.append(f"  count++;")
        parts.append("}")
        parts.append("")

    parts.append('return count + " annotations created!";')
    return "\n".join(parts)


def generate_delete_js(item_key, annotation_keys):
    """특정 annotation key로 삭제하는 JS 코드."""
    parts = []
    parts.append(f"var item = await Zotero.Items.getByLibraryAndKeyAsync(Zotero.Libraries.userLibraryID, '{item_key}');")
    parts.append("if (!item) { return 'ERROR: item not found'; }")
    parts.append("var deleted = 0;")
    parts.append("var errors = [];")
    parts.append("")

    for key in annotation_keys:
        parts.append("{")
        parts.append(f"  var ann = await Zotero.Items.getByLibraryAndKeyAsync(Zotero.Libraries.userLibraryID, '{key}');")
        parts.append(f"  if (ann && ann.parentID === item.id) {{")
        parts.append(f"    await ann.eraseTx();")
        parts.append(f"    deleted++;")
        parts.append(f"  }} else {{")
        parts.append(f"    errors.push('{key}');")
        parts.append(f"  }}")
        parts.append("}")
        parts.append("")

    parts.append('var msg = deleted + " annotations deleted";')
    parts.append('if (errors.length > 0) { msg += ", not found: " + errors.join(", "); }')
    parts.append("return msg;")
    return "\n".join(parts)


def generate_dedup_js(item_key, dry_run=False):
    """중복 annotation 탐지/제거 JS 코드."""
    parts = []
    parts.append(f"var item = await Zotero.Items.getByLibraryAndKeyAsync(Zotero.Libraries.userLibraryID, '{item_key}');")
    parts.append("if (!item) { return 'ERROR: item not found'; }")
    parts.append("")
    parts.append("var annotations = item.getAnnotations();")
    parts.append("var highlights = [];")
    parts.append("for (var ann of annotations) {")
    parts.append('  if (ann.annotationType === "highlight") {')
    parts.append("    highlights.push({")
    parts.append("      id: ann.id,")
    parts.append("      key: ann.key,")
    parts.append("      text: ann.annotationText,")
    parts.append("      page: ann.annotationPageLabel,")
    parts.append("      color: ann.annotationColor,")
    parts.append("      dateAdded: ann.dateAdded")
    parts.append("    });")
    parts.append("  }")
    parts.append("}")
    parts.append("")
    parts.append("// 텍스트+페이지+색상으로 그룹핑")
    parts.append("var groups = {};")
    parts.append("for (var h of highlights) {")
    parts.append("  var gkey = h.text + '||' + h.page + '||' + h.color;")
    parts.append("  if (!groups[gkey]) groups[gkey] = [];")
    parts.append("  groups[gkey].push(h);")
    parts.append("}")
    parts.append("")

    if dry_run:
        parts.append("var duplicates = [];")
        parts.append("for (var gkey in groups) {")
        parts.append("  if (groups[gkey].length > 1) {")
        parts.append("    var g = groups[gkey];")
        parts.append("    duplicates.push({")
        parts.append("      text: g[0].text.substring(0, 80),")
        parts.append("      page: g[0].page,")
        parts.append("      count: g.length,")
        parts.append("      keys: g.map(function(h) { return h.key; })")
        parts.append("    });")
        parts.append("  }")
        parts.append("}")
        parts.append('return JSON.stringify({duplicates: duplicates, total_groups: duplicates.length, total_to_delete: duplicates.reduce(function(s, d) { return s + d.count - 1; }, 0)});')
    else:
        parts.append("var deleted = 0;")
        parts.append("for (var gkey in groups) {")
        parts.append("  if (groups[gkey].length > 1) {")
        parts.append("    groups[gkey].sort(function(a, b) { return a.dateAdded.localeCompare(b.dateAdded); });")
        parts.append("    for (var i = 1; i < groups[gkey].length; i++) {")
        parts.append("      var ann = Zotero.Items.get(groups[gkey][i].id);")
        parts.append("      if (ann) { await ann.eraseTx(); deleted++; }")
        parts.append("    }")
        parts.append("  }")
        parts.append("}")
        parts.append('return deleted + " duplicate annotations deleted (oldest kept)";')

    return "\n".join(parts)


def generate_area_js(item_key, annotations):
    """영역(image) annotation 생성 JS 코드."""
    parts = []
    parts.append(f"var item = await Zotero.Items.getByLibraryAndKeyAsync(Zotero.Libraries.userLibraryID, '{item_key}');")
    parts.append("if (!item) { return 'ERROR: item not found'; }")
    parts.append("var count = 0;")
    parts.append("")

    for ann in annotations:
        position = json.dumps({"pageIndex": ann["page_index"], "rects": [ann["rect"]]})
        sort_index = make_sort_index(ann["page_index"], ann["rect"][1])

        parts.append(f"// Page {ann['page']}: {ann['comment']}")
        parts.append("{")
        parts.append(f'  var a = new Zotero.Item("annotation");')
        parts.append(f"  a.libraryID = item.libraryID;")
        parts.append(f"  a.parentID = item.id;")
        parts.append(f'  a.annotationType = "image";')
        parts.append(f'  a.annotationColor = "{ann["color"]}";')
        parts.append(f'  a.annotationComment = "{escape_js(ann["comment"])}";')
        parts.append(f'  a.annotationPageLabel = "{ann["page"]}";')
        parts.append(f'  a.annotationSortIndex = "{sort_index}";')
        parts.append(f"  a.annotationPosition = JSON.stringify({position});")
        parts.append(f"  await a.saveTx();")
        parts.append(f"  count++;")
        parts.append("}")
        parts.append("")

    parts.append('return count + " area annotation(s) created!";')
    return "\n".join(parts)


def execute_via_bridge(js_code, token):
    """Zotero JS Bridge 플러그인을 통해 JS 코드 실행."""
    url = f"{ZOTERO_URL}/js-bridge/execute"
    req = urllib.request.Request(
        url,
        data=js_code.encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "text/plain",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            return True, result
    except urllib.error.URLError as e:
        return False, str(e)
    except Exception as e:
        return False, str(e)


def ping_bridge():
    """JS Bridge 플러그인 상태 확인."""
    try:
        req = urllib.request.Request(f"{ZOTERO_URL}/js-bridge/ping", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _run_js(js_code, token=None, clipboard=False, output=None):
    """JS 코드를 실행하는 공통 로직."""
    if not token and not clipboard and not output:
        token = discover_token()
        if token:
            print("토큰 자동 탐색 성공 (Zotero prefs.js)", file=sys.stderr)

    if token:
        ping = ping_bridge()
        if not ping:
            print("WARNING: JS Bridge에 연결할 수 없습니다. 클립보드 모드로 fallback.", file=sys.stderr)
            _copy_to_clipboard(js_code)
            return

        ok, result = execute_via_bridge(js_code, token)
        if ok:
            result_text = result.get('result', 'done') if isinstance(result, dict) else str(result)
            print(f"SUCCESS: {result_text}", file=sys.stderr)
            # stdout으로도 결과 출력 (프로그래밍용)
            print(result_text)
        else:
            print(f"ERROR: 실행 실패 - {result}. 클립보드 모드로 fallback.", file=sys.stderr)
            _copy_to_clipboard(js_code)
    elif clipboard:
        _copy_to_clipboard(js_code)
    elif output:
        with open(output, "w", encoding="utf-8") as f:
            f.write(js_code)
        print(f"JS 코드 저장: {output}", file=sys.stderr)
    else:
        print("WARNING: 토큰을 찾을 수 없습니다. 클립보드 모드로 fallback.", file=sys.stderr)
        _copy_to_clipboard(js_code)


def cmd_render_page(args):
    """PDF 페이지를 PNG로 렌더링 + 텍스트 블록 좌표 출력."""
    if not HAS_FITZ:
        print("ERROR: PyMuPDF가 필요합니다. 설치: pip install PyMuPDF", file=sys.stderr)
        sys.exit(1)

    doc = fitz.open(args.pdf_path)
    page_index = args.page - 1
    if page_index < 0 or page_index >= len(doc):
        print(f"ERROR: 페이지 {args.page}가 범위를 벗어남 (총 {len(doc)}페이지)", file=sys.stderr)
        sys.exit(1)

    page = doc[page_index]
    zoom = 2.0
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat)

    out_path = f"/tmp/zotero_render_p{args.page}.png"
    pix.save(out_path)

    # 페이지 정보 출력
    info = {
        "page": args.page,
        "page_index": page_index,
        "width_pt": round(page.rect.width, 2),
        "height_pt": round(page.rect.height, 2),
        "image_path": out_path,
        "zoom": zoom,
    }
    print(json.dumps(info), file=sys.stdout)
    print(f"Rendered page {args.page} → {out_path} ({pix.width}x{pix.height}px, {zoom}x zoom)", file=sys.stderr)

    # 텍스트 블록 좌표 출력 (--blocks 옵션)
    if args.blocks:
        blocks = page.get_text('dict')['blocks']
        print("\n=== Text blocks (PyMuPDF coords, origin=top-left) ===", file=sys.stderr)
        for b in blocks:
            if 'lines' not in b:
                continue
            text_preview = ""
            for line in b['lines']:
                text_preview += "".join(s['text'] for s in line['spans'])
            text_preview = text_preview.strip()[:80]
            if text_preview:
                bbox = [round(x, 1) for x in b['bbox']]
                print(f"  {bbox}: {text_preview}", file=sys.stderr)

    doc.close()


def cmd_area(args):
    """영역(image) annotation 추가 서브커맨드."""
    if not HAS_FITZ:
        print("ERROR: PyMuPDF가 필요합니다. 설치: pip install PyMuPDF", file=sys.stderr)
        sys.exit(1)

    doc = fitz.open(args.pdf_path)
    page_index = args.page - 1
    if page_index < 0 or page_index >= len(doc):
        print(f"ERROR: 페이지 {args.page}가 범위를 벗어남 (총 {len(doc)}페이지)", file=sys.stderr)
        sys.exit(1)

    page = doc[page_index]
    page_height = page.rect.height

    # PyMuPDF 좌표 (top-left origin) + padding
    padding = args.padding or 0
    x1 = args.rect[0] - padding
    y1 = args.rect[1] - padding
    x2 = args.rect[2] + padding
    y2 = args.rect[3] + padding

    # Zotero 좌표 변환 (bottom-left origin)
    z_rect = [
        round(x1, 2),
        round(page_height - y2, 2),
        round(x2, 2),
        round(page_height - y1, 2),
    ]

    color = args.color or "#ffd400"
    if color in COLORS:
        color = COLORS[color]

    comment = args.comment or ""

    annotations = [{
        "page": args.page,
        "page_index": page_index,
        "rect": z_rect,
        "color": color,
        "comment": comment,
    }]

    doc.close()

    print(f"Area annotation: page={args.page}, rect={z_rect}, padding={padding}pt", file=sys.stderr)

    js_code = generate_area_js(args.item_key, annotations)
    _run_js(js_code, token=args.token, clipboard=args.clipboard, output=args.output)


def cmd_highlight(args):
    """하이라이트 추가 서브커맨드."""
    if not HAS_FITZ:
        print("ERROR: PyMuPDF가 필요합니다. 설치: pip install PyMuPDF", file=sys.stderr)
        sys.exit(1)

    with open(args.quotes_json, "r", encoding="utf-8") as f:
        quotes = json.load(f)

    if not quotes:
        print("ERROR: quotes JSON이 비어있습니다.", file=sys.stderr)
        sys.exit(1)

    doc = fitz.open(args.pdf_path)
    annotations = []
    not_found = []

    for q in quotes:
        text = q["text"]
        page = q["page"]
        color = q.get("color", "#ffd400")
        comment = q.get("comment", "")

        if color in COLORS:
            color = COLORS[color]

        rects, min_y = find_quote_rects(doc, text, page)
        if rects is None:
            not_found.append(f"  Page {page}: {text[:60]}...")
            continue

        annotations.append({
            "text": text,
            "page": page,
            "page_index": page - 1,
            "color": color,
            "comment": comment,
            "rects": rects,
            "min_y": min_y,
        })

    doc.close()

    if not_found:
        print(f"WARNING: {len(not_found)}개 문장을 PDF에서 찾지 못했습니다:", file=sys.stderr)
        for msg in not_found:
            print(msg, file=sys.stderr)

    if not annotations:
        print("ERROR: 하이라이트할 문장이 없습니다.", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(annotations)}/{len(quotes)} quotes in PDF", file=sys.stderr)

    js_code = generate_highlight_js(args.item_key, annotations)
    _run_js(js_code, token=args.token, clipboard=args.clipboard, output=args.output)


def cmd_delete(args):
    """특정 annotation 삭제 서브커맨드."""
    if not args.keys:
        print("ERROR: 삭제할 annotation key를 지정하세요.", file=sys.stderr)
        sys.exit(1)

    print(f"Deleting {len(args.keys)} annotation(s)...", file=sys.stderr)
    js_code = generate_delete_js(args.item_key, args.keys)
    _run_js(js_code, token=args.token, clipboard=args.clipboard, output=args.output)


def cmd_dedup(args):
    """중복 annotation 탐지/제거 서브커맨드."""
    if args.dry_run:
        print("Dry-run: 중복 annotation 탐지 중...", file=sys.stderr)
    else:
        print("중복 annotation 제거 중...", file=sys.stderr)

    js_code = generate_dedup_js(args.item_key, dry_run=args.dry_run)
    _run_js(js_code, token=args.token, clipboard=args.clipboard, output=args.output)


def main():
    parser = argparse.ArgumentParser(description="Zotero PDF 하이라이트 annotation 관리 도구")
    subparsers = parser.add_subparsers(dest="command")

    # 공통 인자 정의
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--item-key", required=True, help="Zotero item key (PDF attachment key)")
    common.add_argument("--token", help="JS Bridge 인증 토큰")
    common.add_argument("--clipboard", action="store_true", help="JS 코드를 클립보드에 복사")
    common.add_argument("--output", help="JS 코드를 파일로 저장")

    # render-page 서브커맨드 (공통 인자 불필요)
    p_render = subparsers.add_parser("render-page", help="PDF 페이지를 PNG로 렌더링 (Claude Vision용)")
    p_render.add_argument("--pdf-path", required=True, help="PDF 파일 경로")
    p_render.add_argument("--page", type=int, required=True, help="페이지 번호 (1-indexed)")
    p_render.add_argument("--blocks", action="store_true", help="텍스트 블록 좌표도 출력")

    # highlight 서브커맨드
    p_highlight = subparsers.add_parser("highlight", parents=[common], help="PDF에 하이라이트 annotation 추가")
    p_highlight.add_argument("--pdf-path", required=True, help="PDF 파일 경로")
    p_highlight.add_argument("--quotes-json", required=True, help="인용 문장 JSON 파일 경로")

    # area 서브커맨드
    p_area = subparsers.add_parser("area", parents=[common], help="영역(figure/table) annotation 추가")
    p_area.add_argument("--pdf-path", required=True, help="PDF 파일 경로")
    p_area.add_argument("--page", type=int, required=True, help="페이지 번호 (1-indexed)")
    p_area.add_argument("--rect", type=float, nargs=4, required=True, metavar=("X1", "Y1", "X2", "Y2"),
                        help="Bounding box (PyMuPDF 좌표, origin=top-left, 단위=pt)")
    p_area.add_argument("--padding", type=float, default=5.0, help="Padding (pt, 기본값 5)")
    p_area.add_argument("--color", default="#ffd400", help="색상 (hex 또는 이름: yellow/green/blue/red/purple)")
    p_area.add_argument("--comment", default="", help="Annotation 코멘트")

    # delete 서브커맨드
    p_delete = subparsers.add_parser("delete", parents=[common], help="특정 annotation 삭제")
    p_delete.add_argument("--keys", nargs="+", required=True, help="삭제할 annotation key 목록")

    # dedup 서브커맨드
    p_dedup = subparsers.add_parser("dedup", parents=[common], help="중복 annotation 탐지/제거")
    p_dedup.add_argument("--dry-run", action="store_true", help="삭제하지 않고 중복 목록만 출력")

    args = parser.parse_args()

    if args.command == "render-page":
        cmd_render_page(args)
    elif args.command == "highlight":
        cmd_highlight(args)
    elif args.command == "area":
        cmd_area(args)
    elif args.command == "delete":
        cmd_delete(args)
    elif args.command == "dedup":
        cmd_dedup(args)
    else:
        parser.print_help()
        sys.exit(1)


def _copy_to_clipboard(js_code):
    """pbcopy로 클립보드에 복사 (macOS)."""
    try:
        proc = subprocess.run(["pbcopy"], input=js_code.encode("utf-8"), check=True)
        print("JS 코드가 클립보드에 복사되었습니다.", file=sys.stderr)
        print("Zotero > Tools > Developer > Run JavaScript에 붙여넣고 실행하세요.", file=sys.stderr)
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("ERROR: 클립보드 복사 실패. --output 옵션을 사용하세요.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
