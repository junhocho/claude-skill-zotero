#!/usr/bin/env python3
"""
Zotero CLI tool for searching, viewing, importing, and modifying papers.

Usage:
  # Search papers
  python3 zotero_tool.py search --author "Levine" --select-only
  python3 zotero_tool.py search --tag "robotics" --keyword "VLA"
  python3 zotero_tool.py search --after 2024-01-01 --select-only

  # View metadata
  python3 zotero_tool.py info -c citekey
  python3 zotero_tool.py info -c citekey --verbose

  # Import to Obsidian
  python3 zotero_tool.py import -c citekey
  python3 zotero_tool.py import --recent --select-only

  # Write operations (requires pyzotero)
  python3 zotero_tool.py add-tag -c citekey tag1 tag2 ...
  python3 zotero_tool.py remove-tag -c citekey tag
  python3 zotero_tool.py add-memo -c citekey "메모 내용"
  python3 zotero_tool.py add-note -c citekey "노트 내용"
  python3 zotero_tool.py mark-reviewed -c citekey --rating 4
"""

import subprocess
import json
import sqlite3
import sys
import os
import argparse
from pathlib import Path
from datetime import datetime

# Configuration - $OBSIDIAN_VAULT_ROOT 환경변수 필수
def get_vault_path() -> Path:
    """Vault 경로 반환 (OBSIDIAN_VAULT_ROOT 필수)"""
    if env_val := os.environ.get('OBSIDIAN_VAULT_ROOT'):
        return Path(env_val).expanduser()
    raise EnvironmentError("OBSIDIAN_VAULT_ROOT 환경변수 필요")

VAULT_PATH = get_vault_path()
VAULT_NAME = VAULT_PATH.name
ZOTERO_DB = Path.home() / "Zotero" / "zotero.sqlite"
ZOTERO_STORAGE = Path.home() / "Zotero" / "storage"
# 표준 경로 (심볼릭 링크) - username 독립적인 PDF 접근용
ZOTERO_STORAGE_STANDARD = Path("/opt/zotero/storage")
OUTPUT_DIR = VAULT_PATH / "zotero_annotations"
ASSETS_DIR = OUTPUT_DIR / "assets"
BBT_URL = "http://localhost:23119/better-bibtex/json-rpc"

# Zotero Web API 설정 (pyzotero용) - 환경변수에서 읽기
ZOTERO_LIBRARY_ID = os.environ.get('ZOTERO_LIBRARY_ID', '')
ZOTERO_API_KEY = os.environ.get('ZOTERO_API_KEY', '')

# pyzotero 클라이언트 (lazy initialization)
_zot_client = None

def get_zot_client():
    """Get or create pyzotero client."""
    global _zot_client
    if _zot_client is None:
        try:
            from pyzotero import zotero
            _zot_client = zotero.Zotero(ZOTERO_LIBRARY_ID, 'user', ZOTERO_API_KEY)
        except ImportError:
            print("pyzotero not installed. Run: pip install pyzotero")
            return None
    return _zot_client


def bbt_request(method: str, params: list) -> dict:
    """Make a request to Better BibTeX JSON-RPC API."""
    import urllib.request

    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": method,
        "params": params,
        "id": 1
    }).encode()

    req = urllib.request.Request(
        BBT_URL,
        data=payload,
        headers={"Content-Type": "application/json"}
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"BBT API error: {e}")
        return {}


def get_all_items() -> list:
    """Get all items from Zotero via BBT API for fzf selection."""
    result = bbt_request("item.search", [""])
    items = result.get("result", [])
    return [item for item in items if item.get("citekey")]


def get_citekeys_by_keys(item_keys: list) -> dict:
    """Get citekeys for item keys via BBT API."""
    if not item_keys:
        return {}
    result = bbt_request("item.citationkey", [item_keys])
    return result.get("result", {})


def get_recent_items(limit: int = 20) -> list:
    """Get recent items from Zotero SQLite, sorted by dateAdded."""
    conn = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True, timeout=10)

    # Get recent items with their titles and keys
    cursor = conn.execute("""
        SELECT i.itemID, i.key, i.dateAdded, idv.value as title
        FROM items i
        JOIN itemData id ON i.itemID = id.itemID
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        WHERE id.fieldID = (SELECT fieldID FROM fields WHERE fieldName = 'title')
        AND i.itemTypeID NOT IN (SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note'))
        ORDER BY i.dateAdded DESC
        LIMIT ?
    """, (limit * 2,))  # Get more to account for items without citekeys

    recent_items = []
    item_keys = []
    for row in cursor.fetchall():
        item_id, key, date_added, title = row
        recent_items.append({
            "itemID": item_id,
            "key": key,
            "dateAdded": date_added,
            "title": title
        })
        item_keys.append(key)

    conn.close()

    # Get citekeys for these specific items only (fast!)
    citekey_map = get_citekeys_by_keys(item_keys)

    result = []
    for item in recent_items:
        citekey = citekey_map.get(item["key"], "")
        if citekey:
            result.append({
                "citekey": citekey,
                "title": item["title"],
                "dateAdded": item["dateAdded"],
                "author": []  # Not needed for display
            })
        if len(result) >= limit:
            break

    return result


def format_item_for_fzf_recent(item: dict) -> str:
    """Format item for fzf display with date."""
    citekey = item.get("citekey", "")
    title = item.get("title", "No title")[:70]
    date_added = item.get("dateAdded", "")[:10]  # YYYY-MM-DD
    authors = ", ".join([a.get("family", "") for a in item.get("author", [])])[:30]
    return f"{citekey}\t{date_added}\t{title}\t{authors}"


def format_item_for_fzf(item: dict) -> str:
    """Format item for fzf display."""
    citekey = item.get("citekey", "")
    title = item.get("title", "No title")[:80]
    authors = ", ".join([a.get("family", "") for a in item.get("author", [])])[:40]
    return f"{citekey}\t{title}\t{authors}"


def fzf_select(items: list, query: str = "") -> str:
    """Use fzf to select an item, returns citekey."""
    if not items:
        print("No items found in Zotero")
        return ""

    # Format items for fzf
    lines = [format_item_for_fzf(item) for item in items]
    input_text = "\n".join(lines)

    cmd = ["fzf", "--delimiter=\t", "--with-nth=2,3",
           "--preview-window=hidden", "--height=40%",
           "--prompt=Select paper: "]
    if query:
        cmd.extend(["--query", query])

    try:
        result = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().split("\t")[0]
    except Exception as e:
        print(f"fzf error: {e}")

    return ""


def get_item_metadata(citekey: str) -> dict:
    """Get item metadata from BBT API."""
    result = bbt_request("item.export", [[citekey], "json"])
    if "result" in result:
        items = json.loads(result["result"])
        if items:
            item = items[0]
            # Normalize field names (json format uses 'id' for citekey)
            if "citation-key" not in item and "id" in item:
                item["citation-key"] = item["id"]
            return item
    return {}


def get_item_info_by_title(conn: sqlite3.Connection, title: str) -> tuple:
    """Get itemID, key, and dateAdded from title."""
    cursor = conn.execute("""
        SELECT i.itemID, i.key, i.dateAdded
        FROM items i
        JOIN itemData id ON i.itemID = id.itemID
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        WHERE id.fieldID = (SELECT fieldID FROM fields WHERE fieldName = 'title')
        AND idv.value = ?
        LIMIT 1
    """, (title,))
    row = cursor.fetchone()
    return (row[0], row[1], row[2]) if row else (0, "", "")


def get_annotations(conn: sqlite3.Connection, parent_item_id: int) -> list:
    """Get annotations for a paper."""
    cursor = conn.execute("""
        SELECT
            ann.itemID,
            ann.type,
            ann.text,
            ann.comment,
            ann.color,
            ann.pageLabel,
            ann.sortIndex,
            ann.position,
            ia.itemID as attachmentID,
            ia.path,
            i.key as attachmentKey
        FROM itemAnnotations ann
        JOIN itemAttachments ia ON ann.parentItemID = ia.itemID
        JOIN items i ON ia.itemID = i.itemID
        WHERE ia.parentItemID = ?
        ORDER BY ann.sortIndex
    """, (parent_item_id,))

    annotations = []
    for row in cursor.fetchall():
        ann = {
            "id": row[0],
            "type": row[1],  # 1=highlight, 2=note, 3=image, 4=ink
            "annotatedText": row[2] or "",
            "comment": row[3] or "",
            "color": row[4] or "#ffd400",
            "page": row[5] or "1",
            "sortIndex": row[6],
            "position": json.loads(row[7]) if row[7] else {},
            "attachment": {
                "itemID": row[8],
                "path": row[9],
                "itemKey": row[10]
            }
        }
        annotations.append(ann)

    return annotations


def extract_image_annotation(pdf_path: str, position: dict, output_path: Path, dpi: int = 300) -> bool:
    """Extract image annotation from PDF and save to file."""
    try:
        import fitz  # pymupdf

        doc = fitz.open(pdf_path)
        page_index = position.get("pageIndex", 0)
        rects = position.get("rects", [])

        if not rects or page_index >= len(doc):
            doc.close()
            return False

        page = doc[page_index]
        rect = rects[0]  # [x0, y0, x1, y1]

        # Convert PDF coordinates to fitz.Rect
        # PDF coordinates: origin at bottom-left, y increases upward
        # fitz uses top-left origin, so we need to flip y
        page_height = page.rect.height
        x0, y0, x1, y1 = rect
        # Flip y coordinates
        fitz_rect = fitz.Rect(x0, page_height - y1, x1, page_height - y0)

        # Render the cropped region
        zoom = dpi / 72  # 72 is the default PDF DPI
        mat = fitz.Matrix(zoom, zoom)
        clip = fitz_rect

        pix = page.get_pixmap(matrix=mat, clip=clip)

        # Ensure output directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Save as PNG
        pix.save(str(output_path))
        doc.close()
        return True

    except Exception as e:
        print(f"Error extracting image: {e}")
        return False


def get_pdf_path(conn: sqlite3.Connection, parent_item_id: int) -> str:
    """Get PDF file path."""
    cursor = conn.execute("""
        SELECT ia.path, i.key
        FROM itemAttachments ia
        JOIN items i ON ia.itemID = i.itemID
        WHERE ia.parentItemID = ? AND ia.contentType = 'application/pdf'
        LIMIT 1
    """, (parent_item_id,))
    row = cursor.fetchone()
    if row and row[0]:
        # path format: "storage:filename.pdf"
        if row[0].startswith("storage:"):
            filename = row[0][8:]
            return str(ZOTERO_STORAGE / row[1] / filename)
    return ""


def color_to_dark(color: str) -> str:
    """Convert annotation color to darker shade for display."""
    color_map = {
        "#ffd400": "#cca300",
        "#ff6666": "#cc5252",
        "#5fb236": "#4c8f2b",
        "#2ea8e5": "#247db3",
        "#a28ae5": "#806fb3",
        "#e56eee": "#b455bb",
        "#f19837": "#c17a2d",
        "#aaaaaa": "#888888",
    }
    return color_map.get(color.lower(), color)


def process_annotations_with_images(annotations: list, pdf_path: str, citekey: str) -> list:
    """Process annotations and extract images for type=3 annotations."""
    processed = []
    image_count = 0

    for ann in annotations:
        ann_copy = ann.copy()

        # Handle image annotations (type=3)
        if ann["type"] == 3 and ann.get("position"):
            position = ann["position"]
            page_index = position.get("pageIndex", 0)
            rects = position.get("rects", [[0, 0, 0, 0]])

            # Generate image filename matching Obsidian plugin format
            # Format: image-{page}-x{x0}-y{y0}.png
            if rects:
                x0 = int(rects[0][0])
                y0 = int(rects[0][1])
                image_filename = f"image-{page_index + 1}-x{x0}-y{y0}.png"

                # Output path
                image_dir = ASSETS_DIR / citekey
                image_path = image_dir / image_filename

                # Extract image from PDF
                if pdf_path and extract_image_annotation(pdf_path, position, image_path):
                    # Relative path from zotero_annotations folder
                    ann_copy["imageRelativePath"] = f"zotero_annotations/assets/{citekey}/{image_filename}"
                    image_count += 1

        processed.append(ann_copy)

    if image_count > 0:
        print(f"Extracted {image_count} images")

    return processed


def generate_markdown(metadata: dict, annotations: list, pdf_path: str, citekey: str, item_key: str, date_added: str = "") -> str:
    """Generate markdown from metadata and annotations."""
    lines = ["---"]

    # Frontmatter
    title = metadata.get("title", "").replace('"', "'")
    lines.append(f'title: "{title}"')

    authors = metadata.get("author", [])
    author_names = []
    for a in authors:
        if a.get('literal'):
            author_names.append(a['literal'])
        else:
            name = f"{a.get('given', '')} {a.get('family', '')}".strip()
            if name:
                author_names.append(name)
    lines.append(f"authors: [{', '.join(author_names)}]")

    if metadata.get("issued"):
        date_parts = metadata["issued"].get("date-parts", [[]])
        if date_parts and date_parts[0]:
            lines.append(f"year: {date_parts[0][0]}")

    # Import date (when added to Zotero)
    if date_added:
        # Format: "2025-01-15 10:30:00" -> "2025-01-15"
        import_date = date_added.split(" ")[0] if " " in date_added else date_added[:10]
        lines.append(f"importDate: {import_date}")

    lines.append(f"citekey: {citekey}")

    if metadata.get("URL"):
        lines.append(f"url: {metadata['URL']}")

    if pdf_path:
        # ~/Zotero/storage → /opt/zotero/storage로 변환 (username 독립적)
        standard_pdf_path = pdf_path.replace(str(ZOTERO_STORAGE), str(ZOTERO_STORAGE_STANDARD))
        lines.append(f'pdf-path: "file://{standard_pdf_path.replace(" ", "%20")}"')

    # Zotero desktop URI - use actual item key, not citekey
    if item_key:
        lines.append(f"zotero: zotero://select/library/items/{item_key}")

    lines.append("---")
    lines.append("")
    lines.append("# Notes")
    lines.append("")

    # Annotations
    for ann in annotations:
        page = ann["page"]
        key = ann["attachment"]["itemKey"]
        zotero_link = f"zotero://open-pdf/library/items/{key}?page={page}&annotation={ann['id']}"

        # Text highlight (type=1)
        if ann["type"] == 1 and ann["annotatedText"]:
            dark_color = color_to_dark(ann["color"])
            text = ann["annotatedText"].replace("\n", " ")
            lines.append(f'- <span style="color: {dark_color};">{text}</span> [Page {page}]({zotero_link})')

        # Image annotation (type=3)
        if ann.get("imageRelativePath"):
            lines.append(f'- ![[{ann["imageRelativePath"]}]] [Page {page}]({zotero_link})')

        if ann["comment"]:
            lines.append("")
            lines.append(ann["comment"])

        lines.append("")

    return "\n".join(lines)


def fzf_select_recent(items: list) -> str:
    """Use fzf to select from recent items, returns citekey."""
    if not items:
        print("No recent items found")
        return ""

    # Format items with date
    lines = [format_item_for_fzf_recent(item) for item in items]
    input_text = "\n".join(lines)

    cmd = ["fzf", "--delimiter=\t", "--with-nth=2,3,4",
           "--preview-window=hidden", "--height=40%",
           "--prompt=Select paper: ", "--no-sort"]  # Keep order (most recent first)

    try:
        result = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().split("\t")[0]
    except Exception as e:
        print(f"fzf error: {e}")

    return ""


def get_tags(conn: sqlite3.Connection, item_id: int) -> list:
    """Get tags for an item."""
    cursor = conn.execute("""
        SELECT t.name
        FROM tags t
        JOIN itemTags it ON t.tagID = it.tagID
        WHERE it.itemID = ?
        ORDER BY t.name
    """, (item_id,))
    return [row[0] for row in cursor.fetchall()]


def get_collections(conn: sqlite3.Connection, item_id: int) -> list:
    """Get collections for an item."""
    cursor = conn.execute("""
        SELECT c.collectionName
        FROM collections c
        JOIN collectionItems ci ON c.collectionID = ci.collectionID
        WHERE ci.itemID = ?
        ORDER BY c.collectionName
    """, (item_id,))
    return [row[0] for row in cursor.fetchall()]


def search_by_author(author: str) -> list:
    """Search papers by author name. Uses BBT API.

    Supports formats:
    - "Levine" - family name only
    - "Sergey" - given name only
    - "Last, First" or "First Last" - full name
    """
    all_items = get_all_items()
    author_lower = author.lower().strip()

    # "Last, First" 형식 처리
    if "," in author_lower:
        parts = [p.strip() for p in author_lower.split(",")]
        search_family = parts[0]
        search_given = parts[1] if len(parts) > 1 else ""
    # "First Last" 형식 처리 (2단어)
    elif " " in author_lower:
        parts = author_lower.split()
        # 마지막 단어를 family로 추정
        search_given = " ".join(parts[:-1])
        search_family = parts[-1]
    else:
        # 단일 단어 - 기존 방식
        search_family = author_lower
        search_given = author_lower

    results = []
    for item in all_items:
        authors = item.get("author", [])
        for a in authors:
            family = a.get("family", "").lower()
            given = a.get("given", "").lower()

            # 풀네임 검색 (둘 다 지정된 경우)
            if "," in author.lower() or " " in author.lower():
                if search_family in family and search_given in given:
                    results.append(item)
                    break
            # 단일 단어 검색
            elif search_family in family or search_given in given:
                results.append(item)
                break

    return results


def search_by_tag(tag: str) -> list:
    """Search papers by tag. Uses SQLite."""
    conn = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True, timeout=10)

    cursor = conn.execute("""
        SELECT DISTINCT i.itemID, i.key, idv.value as title
        FROM items i
        JOIN itemTags it ON i.itemID = it.itemID
        JOIN tags t ON it.tagID = t.tagID
        JOIN itemData id ON i.itemID = id.itemID
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        WHERE t.name LIKE ?
        AND id.fieldID = (SELECT fieldID FROM fields WHERE fieldName = 'title')
        AND i.itemTypeID NOT IN (SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note'))
    """, (f"%{tag}%",))

    items = []
    item_keys = []
    for row in cursor.fetchall():
        item_id, key, title = row
        items.append({"itemID": item_id, "key": key, "title": title})
        item_keys.append(key)

    conn.close()

    # Get citekeys
    citekey_map = get_citekeys_by_keys(item_keys)

    results = []
    for item in items:
        citekey = citekey_map.get(item["key"], "")
        if citekey:
            results.append({
                "citekey": citekey,
                "title": item["title"],
                "author": []
            })

    return results


def search_by_collection(collection_name: str) -> list:
    """Search papers by collection name (supports subcollections)."""
    conn = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True, timeout=10)

    # Find collection ID(s) matching the name (partial match, case-insensitive)
    cursor = conn.execute("""
        SELECT collectionID, collectionName
        FROM collections
        WHERE collectionName LIKE ?
    """, (f"%{collection_name}%",))

    collection_ids = [row[0] for row in cursor.fetchall()]

    if not collection_ids:
        conn.close()
        return []

    # Get items in these collections
    placeholders = ",".join("?" * len(collection_ids))
    cursor = conn.execute(f"""
        SELECT DISTINCT i.itemID, i.key, idv.value as title
        FROM items i
        JOIN collectionItems ci ON i.itemID = ci.itemID
        JOIN itemData id ON i.itemID = id.itemID
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        WHERE ci.collectionID IN ({placeholders})
        AND id.fieldID = (SELECT fieldID FROM fields WHERE fieldName = 'title')
        AND i.itemTypeID NOT IN (SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note'))
    """, collection_ids)

    items = []
    item_keys = []
    for row in cursor.fetchall():
        item_id, key, title = row
        items.append({"itemID": item_id, "key": key, "title": title})
        item_keys.append(key)

    conn.close()

    # Get citekeys
    citekey_map = get_citekeys_by_keys(item_keys)

    results = []
    for item in items:
        citekey = citekey_map.get(item["key"], "")
        if citekey:
            results.append({
                "citekey": citekey,
                "title": item["title"],
                "author": []
            })

    return results


def search_by_keyword(keyword: str) -> list:
    """Search papers by keyword in title."""
    all_items = get_all_items()
    keyword_lower = keyword.lower()
    return [item for item in all_items if keyword_lower in item.get("title", "").lower()]


def search_by_date_range(after: str = None, before: str = None) -> list:
    """Search papers by date range (YYYY-MM-DD)."""
    conn = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True, timeout=10)

    query = """
        SELECT i.itemID, i.key, i.dateAdded, idv.value as title
        FROM items i
        JOIN itemData id ON i.itemID = id.itemID
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        WHERE id.fieldID = (SELECT fieldID FROM fields WHERE fieldName = 'title')
        AND i.itemTypeID NOT IN (SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note'))
    """

    params = []
    if after:
        query += " AND i.dateAdded >= ?"
        params.append(after)
    if before:
        query += " AND i.dateAdded <= ?"
        params.append(before + " 23:59:59")  # Include full day

    query += " ORDER BY i.dateAdded DESC"

    cursor = conn.execute(query, params)

    items = []
    item_keys = []
    for row in cursor.fetchall():
        item_id, key, date_added, title = row
        items.append({
            "itemID": item_id,
            "key": key,
            "dateAdded": date_added,
            "title": title
        })
        item_keys.append(key)

    conn.close()

    # Get citekeys
    citekey_map = get_citekeys_by_keys(item_keys)

    results = []
    for item in items:
        citekey = citekey_map.get(item["key"], "")
        if citekey:
            results.append({
                "citekey": citekey,
                "title": item["title"],
                "dateAdded": item["dateAdded"],
                "author": []
            })

    return results


def search_combined(**kwargs) -> list:
    """Combine multiple search criteria (AND logic)."""
    # Start with all items or subset based on first filter
    results = None

    if kwargs.get("author"):
        results = search_by_author(kwargs["author"])

    if kwargs.get("tag"):
        tag_results = search_by_tag(kwargs["tag"])
        if results is None:
            results = tag_results
        else:
            # Intersection by citekey
            result_citekeys = {item["citekey"] for item in results}
            results = [item for item in tag_results if item["citekey"] in result_citekeys]

    if kwargs.get("collection"):
        collection_results = search_by_collection(kwargs["collection"])
        if results is None:
            results = collection_results
        else:
            result_citekeys = {item["citekey"] for item in results}
            results = [item for item in collection_results if item["citekey"] in result_citekeys]

    if kwargs.get("keyword"):
        keyword_results = search_by_keyword(kwargs["keyword"])
        if results is None:
            results = keyword_results
        else:
            result_citekeys = {item["citekey"] for item in results}
            results = [item for item in keyword_results if item["citekey"] in result_citekeys]

    if kwargs.get("after") or kwargs.get("before"):
        date_results = search_by_date_range(kwargs.get("after"), kwargs.get("before"))
        if results is None:
            results = date_results
        else:
            result_citekeys = {item["citekey"] for item in results}
            results = [item for item in date_results if item["citekey"] in result_citekeys]

    # If no filters applied (only --recent specified), get recent items
    if results is None and kwargs.get("recent"):
        results = get_recent_items(kwargs["recent"])

    # Apply --recent limit if specified and results exist
    elif kwargs.get("recent") and results:
        results = results[:kwargs["recent"]]

    return results if results else []


def cmd_search(args):
    """Handle search command."""
    # Combine search filters
    search_params = {}
    if args.author:
        search_params["author"] = args.author
    if args.tag:
        search_params["tag"] = args.tag
    if args.collection:
        search_params["collection"] = args.collection
    if args.keyword:
        search_params["keyword"] = args.keyword
    if args.after:
        search_params["after"] = args.after
    if args.before:
        search_params["before"] = args.before
    if args.recent:
        search_params["recent"] = args.recent

    # Perform search
    if search_params:
        print("Searching...")
        items = search_combined(**search_params)
    else:
        print("Loading all items...")
        items = get_all_items()

    if not items:
        print("No items found.")
        return 1

    print(f"Found {len(items)} items", file=sys.stderr)

    # 비대화형 모드: --json
    if args.json:
        output = []
        for item in items:
            output.append({
                "citekey": item.get("citekey", ""),
                "title": item.get("title", ""),
                "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip()
                           for a in item.get("author", [])]
            })
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0

    # 비대화형 모드: --list
    if args.list:
        for item in items:
            citekey = item.get("citekey", "")
            title = item.get("title", "")[:60]
            authors = ", ".join([a.get("family", "") for a in item.get("author", [])])[:30]
            print(f"{citekey}\t{title}\t{authors}")
        return 0

    # 비대화형 모드: --first (첫 번째 결과 자동 선택)
    if args.first:
        citekey = items[0].get("citekey", "")
        if args.select_only:
            print(citekey)
        else:
            print(f"Selected: {citekey}")
        return 0

    # 대화형 모드: fzf로 선택
    citekey = fzf_select(items)

    if not citekey:
        print("No paper selected.")
        return 1

    # If --select-only, just output citekey
    if args.select_only:
        print(citekey)
        return 0

    # Otherwise show info
    print(f"Selected: {citekey}")
    return 0


def cmd_info(args):
    """Handle info command."""
    citekey = args.citekey

    # Get metadata
    metadata = get_item_metadata(citekey)
    if not metadata:
        print(f"Could not get metadata for {citekey}")
        return 1

    title = metadata.get("title", "No title")
    authors = metadata.get("author", [])
    author_names = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in authors]

    # Get item details from SQLite
    conn = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True, timeout=10)
    item_id, item_key, _ = get_item_info_by_title(conn, title)

    if item_id:
        tags = get_tags(conn, item_id)
        collections = get_collections(conn, item_id)
        annotations = get_annotations(conn, item_id)
        pdf_path = get_pdf_path(conn, item_id)
    else:
        tags = []
        collections = []
        annotations = []
        pdf_path = ""
        item_key = ""

    conn.close()

    # Print info
    print(f"Title: {title}")
    print(f"Authors: {', '.join(author_names)}")

    if metadata.get("issued"):
        date_parts = metadata["issued"].get("date-parts", [[]])
        if date_parts and date_parts[0]:
            print(f"Year: {date_parts[0][0]}")

    if metadata.get("DOI"):
        print(f"DOI: {metadata['DOI']}")

    if metadata.get("URL"):
        print(f"URL: {metadata['URL']}")

    if tags:
        print(f"Tags: {tags}")

    if collections:
        print(f"Collections: {collections}")

    # Annotation stats
    highlight_count = len([a for a in annotations if a["type"] == 1])
    comment_count = len([a for a in annotations if a["comment"]])
    image_count = len([a for a in annotations if a["type"] == 3])
    print(f"Annotations: {highlight_count} highlights, {comment_count} comments, {image_count} images")

    if pdf_path:
        print(f"PDF: {pdf_path}")

    if item_key:
        print(f"Zotero URI: zotero://select/library/items/{item_key}")

    # Verbose mode: show annotations
    if args.verbose and annotations:
        print("\n--- Annotations ---")
        for i, ann in enumerate(annotations[:5], 1):  # Show first 5
            if ann["type"] == 1 and ann["annotatedText"]:
                text = ann["annotatedText"][:100]
                print(f"{i}. [Page {ann['page']}] {text}...")
                if ann["comment"]:
                    print(f"   Comment: {ann['comment']}")

        if len(annotations) > 5:
            print(f"... and {len(annotations) - 5} more annotations")

    return 0


def cmd_import(args):
    """Handle import command."""
    citekey = None

    if args.citekey:
        # Direct citekey mode
        citekey = args.citekey
    elif args.recent:
        # Recent items mode
        print(f"Loading {args.recent} most recent items...", file=sys.stderr)
        items = get_recent_items(args.recent)

        if not items:
            print("No recent items found. Make sure Zotero and Better BibTeX are running.")
            return 1

        # 비대화형 모드: --first
        if args.first:
            citekey = items[0].get("citekey", "")
        else:
            citekey = fzf_select_recent(items)
    else:
        # fzf selection mode
        print("Loading Zotero library...", file=sys.stderr)
        items = get_all_items()

        if not items:
            print("No items with citekeys found. Make sure Zotero and Better BibTeX are running.")
            return 1

        # 비대화형 모드: --first
        if args.first:
            citekey = items[0].get("citekey", "")
        else:
            citekey = fzf_select(items)

    if not citekey:
        print("No paper selected.")
        return 1

    # If --select-only, just output citekey
    if args.select_only:
        print(citekey)
        return 0

    print(f"Selected: {citekey}")

    # Get metadata
    metadata = get_item_metadata(citekey)
    if not metadata:
        print(f"Could not get metadata for {citekey}")
        return 1

    title = metadata.get("title", "")
    print(f"Title: {title}")

    # Connect to Zotero DB and get annotations
    conn = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True, timeout=10)

    item_id, item_key, date_added = get_item_info_by_title(conn, title)
    if not item_id:
        print(f"Could not find item in database: {title}")
        conn.close()
        return 1

    annotations = get_annotations(conn, item_id)
    pdf_path = get_pdf_path(conn, item_id)
    conn.close()

    print(f"Found {len(annotations)} annotations")

    # Process annotations and extract images
    annotations = process_annotations_with_images(annotations, pdf_path, citekey)

    # Generate markdown
    md_content = generate_markdown(metadata, annotations, pdf_path, citekey, item_key, date_added)

    # Write file
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_file = OUTPUT_DIR / f"{citekey}.md"
    output_file.write_text(md_content)

    print(f"Created: {output_file}")

    # Open in Obsidian
    if args.open and sys.platform == "darwin":
        # Use Obsidian URI to open file in the vault
        relative_path = output_file.relative_to(VAULT_PATH)
        obsidian_uri = f"obsidian://open?vault={VAULT_NAME}&file={relative_path}"
        subprocess.run(["open", obsidian_uri])

    return 0


# =============================================================================
# Write Operations (pyzotero)
# =============================================================================

def find_item_by_citekey(citekey: str) -> dict:
    """Find Zotero item by citekey using BBT + pyzotero."""
    zot = get_zot_client()
    if not zot:
        return {}

    # 1. BBT에서 title 가져오기
    result = bbt_request("item.search", [citekey])
    items = result.get("result", [])

    target_title = None
    for item in items:
        if item.get("citekey") == citekey:
            target_title = item.get("title")
            break

    if not target_title:
        print(f"citekey '{citekey}'를 BBT에서 찾을 수 없습니다.")
        return {}

    # 2. Web API에서 title로 검색
    zot.add_parameters(q=target_title[:50], qmode='titleCreatorYear')
    results = zot.items()

    for item in results:
        if item['data'].get('title') == target_title:
            return item

    # 정확한 매칭이 안 되면 첫 번째 결과 반환
    if results:
        return results[0]

    return {}


def cmd_add_tag(args):
    """Handle add-tag command."""
    zot = get_zot_client()
    if not zot:
        return 1

    item = find_item_by_citekey(args.citekey)
    if not item:
        print(f"아이템을 찾을 수 없습니다: {args.citekey}")
        return 1

    # 기존 태그 가져오기
    existing_tags = item['data'].get('tags', [])
    existing_tag_names = {t['tag'] for t in existing_tags}

    # 새 태그 추가 (중복 제거)
    added = []
    for tag in args.tags:
        if tag not in existing_tag_names:
            existing_tags.append({'tag': tag})
            added.append(tag)
            print(f"  + 태그 추가: {tag}")
        else:
            print(f"  = 이미 존재: {tag}")

    if not added:
        print("추가할 태그가 없습니다.")
        return 0

    # 업데이트
    item['data']['tags'] = existing_tags
    try:
        zot.update_item(item)
        print(f"✓ 태그 업데이트 완료: {', '.join(added)}")
        return 0
    except Exception as e:
        print(f"✗ 태그 업데이트 실패: {e}")
        return 1


def cmd_remove_tag(args):
    """Handle remove-tag command."""
    zot = get_zot_client()
    if not zot:
        return 1

    item = find_item_by_citekey(args.citekey)
    if not item:
        print(f"아이템을 찾을 수 없습니다: {args.citekey}")
        return 1

    existing_tags = item['data'].get('tags', [])
    new_tags = [t for t in existing_tags if t['tag'] != args.tag]

    if len(new_tags) == len(existing_tags):
        print(f"태그 '{args.tag}'가 존재하지 않습니다.")
        return 1

    item['data']['tags'] = new_tags
    try:
        zot.update_item(item)
        print(f"✓ 태그 '{args.tag}' 제거 완료")
        return 0
    except Exception as e:
        print(f"✗ 태그 제거 실패: {e}")
        return 1


def cmd_add_memo(args):
    """Handle add-memo command."""
    zot = get_zot_client()
    if not zot:
        return 1

    item = find_item_by_citekey(args.citekey)
    if not item:
        print(f"아이템을 찾을 수 없습니다: {args.citekey}")
        return 1

    existing_extra = item['data'].get('extra', '')
    timestamp = datetime.now().strftime('%Y-%m-%d')

    # 기존 extra에 추가
    new_line = f"[{timestamp}] {args.memo}"
    if existing_extra:
        new_extra = f"{existing_extra}\n{new_line}"
    else:
        new_extra = new_line

    item['data']['extra'] = new_extra
    try:
        zot.update_item(item)
        print(f"✓ Extra 필드 업데이트 완료")
        print(f"  추가된 내용: {new_line}")
        return 0
    except Exception as e:
        print(f"✗ Extra 업데이트 실패: {e}")
        return 1


def cmd_add_note(args):
    """Handle add-note command."""
    zot = get_zot_client()
    if not zot:
        return 1

    item = find_item_by_citekey(args.citekey)
    if not item:
        print(f"아이템을 찾을 수 없습니다: {args.citekey}")
        return 1

    parent_key = item['data']['key']
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')

    # 노트 템플릿 가져오기
    note_template = zot.item_template('note')
    note_template['parentItem'] = parent_key
    note_template['note'] = f"""<h2>Claude Review Note</h2>
<p><em>Created: {timestamp}</em></p>
<hr/>
<p>{args.content}</p>
"""

    try:
        result = zot.create_items([note_template])
        if result.get('successful'):
            print(f"✓ 노트 생성 완료")
            return 0
        else:
            print(f"✗ 노트 생성 실패: {result}")
            return 1
    except Exception as e:
        print(f"✗ 노트 생성 실패: {e}")
        return 1


def cmd_mark_reviewed(args):
    """Handle mark-reviewed command."""
    zot = get_zot_client()
    if not zot:
        return 1

    item = find_item_by_citekey(args.citekey)
    if not item:
        print(f"아이템을 찾을 수 없습니다: {args.citekey}")
        return 1

    timestamp = datetime.now().strftime('%Y-%m-%d')

    # 1. 태그 업데이트
    existing_tags = item['data'].get('tags', [])
    existing_tag_names = {t['tag'] for t in existing_tags}

    # to-read 제거, completed 추가
    new_tags = [t for t in existing_tags if t['tag'] != 'to-read']
    if 'completed' not in existing_tag_names:
        new_tags.append({'tag': 'completed'})

    item['data']['tags'] = new_tags

    # 2. Extra 필드 업데이트
    existing_extra = item['data'].get('extra', '')

    # 기존 Reviewed 라인 제거
    lines = existing_extra.split('\n') if existing_extra else []
    lines = [l for l in lines if not l.startswith('Reviewed:')]

    # 새 Reviewed 라인 추가
    review_line = f"Reviewed: {timestamp}"
    if args.rating:
        review_line += f" | Rating: {'★' * args.rating}{'☆' * (5 - args.rating)}"

    lines.insert(0, review_line)  # 맨 앞에 추가
    item['data']['extra'] = '\n'.join(lines)

    try:
        zot.update_item(item)
        print(f"✓ 리뷰 완료 마킹")
        print(f"  - 태그: completed 추가, to-read 제거")
        print(f"  - Extra: {review_line}")
        return 0
    except Exception as e:
        print(f"✗ 업데이트 실패: {e}")
        return 1


def main():
    parser = argparse.ArgumentParser(
        description="Zotero CLI tool for searching, viewing, importing, and modifying papers"
    )
    subparsers = parser.add_subparsers(dest='command', help='Commands')

    # search command
    search_parser = subparsers.add_parser('search', help='Search papers')
    search_parser.add_argument('--author', help='Search by author name')
    search_parser.add_argument('--tag', help='Search by tag')
    search_parser.add_argument('--collection', help='Search by collection/subcollection name')
    search_parser.add_argument('--keyword', help='Search by keyword in title')
    search_parser.add_argument('--after', help='Papers added after date (YYYY-MM-DD)')
    search_parser.add_argument('--before', help='Papers added before date (YYYY-MM-DD)')
    search_parser.add_argument('--recent', type=int, help='Limit to N recent papers')
    search_parser.add_argument('--select-only', action='store_true',
                                help='Only return citekey (no import)')
    # 비대화형 모드 옵션들
    search_parser.add_argument('--list', action='store_true',
                                help='List results without fzf (non-interactive)')
    search_parser.add_argument('--first', action='store_true',
                                help='Auto-select first result (non-interactive)')
    search_parser.add_argument('--json', action='store_true',
                                help='Output results as JSON (non-interactive)')

    # info command
    info_parser = subparsers.add_parser('info', help='Show paper metadata')
    info_parser.add_argument('-c', '--citekey', required=True, help='Paper citekey')
    info_parser.add_argument('--verbose', action='store_true',
                             help='Show annotations preview')

    # import command
    import_parser = subparsers.add_parser('import', help='Import paper to Obsidian')
    import_parser.add_argument('-c', '--citekey', help='Import by citekey directly')
    import_parser.add_argument('--recent', nargs='?', const=20, type=int,
                                help='Show N most recent items (default: 20)')
    import_parser.add_argument('--select-only', action='store_true',
                                help='Only return citekey (no import)')
    import_parser.add_argument('--open', action='store_true',
                                help="Open file in Obsidian after creation")
    import_parser.add_argument('--first', action='store_true',
                                help='Auto-select first result (non-interactive)')

    # add-tag command
    addtag_parser = subparsers.add_parser('add-tag', help='Add tags to paper')
    addtag_parser.add_argument('-c', '--citekey', required=True, help='Paper citekey')
    addtag_parser.add_argument('tags', nargs='+', help='Tags to add')

    # remove-tag command
    rmtag_parser = subparsers.add_parser('remove-tag', help='Remove tag from paper')
    rmtag_parser.add_argument('-c', '--citekey', required=True, help='Paper citekey')
    rmtag_parser.add_argument('tag', help='Tag to remove')

    # add-memo command
    memo_parser = subparsers.add_parser('add-memo', help='Add memo to Extra field')
    memo_parser.add_argument('-c', '--citekey', required=True, help='Paper citekey')
    memo_parser.add_argument('memo', help='Memo content')

    # add-note command
    note_parser = subparsers.add_parser('add-note', help='Create note item')
    note_parser.add_argument('-c', '--citekey', required=True, help='Paper citekey')
    note_parser.add_argument('content', help='Note content')

    # mark-reviewed command
    review_parser = subparsers.add_parser('mark-reviewed', help='Mark paper as reviewed')
    review_parser.add_argument('-c', '--citekey', required=True, help='Paper citekey')
    review_parser.add_argument('--rating', type=int, choices=[1,2,3,4,5], help='Rating (1-5)')

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    # Dispatch to command handler
    if args.command == 'search':
        return cmd_search(args)
    elif args.command == 'info':
        return cmd_info(args)
    elif args.command == 'import':
        return cmd_import(args)
    elif args.command == 'add-tag':
        return cmd_add_tag(args)
    elif args.command == 'remove-tag':
        return cmd_remove_tag(args)
    elif args.command == 'add-memo':
        return cmd_add_memo(args)
    elif args.command == 'add-note':
        return cmd_add_note(args)
    elif args.command == 'mark-reviewed':
        return cmd_mark_reviewed(args)

    return 1


if __name__ == "__main__":
    sys.exit(main())
