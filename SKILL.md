---
name: zotero
description: This skill should be used when searching, importing, or reviewing academic papers from Zotero. Use this skill when the user asks to review a paper (e.g., "Levine이 쓴 VLA 논문 리뷰해줘", "방금 논문 리뷰해줘"), search for papers by author/tag/keyword, or get paper metadata. The skill integrates with the paper-review skill for automatic paper analysis after import.
---

# Zotero Paper Management

## Overview

This skill enables searching, importing, and reviewing academic papers from Zotero. It provides three main operations via `scripts/zotero_tool.py`: search papers with filters, view metadata without importing, and import papers to Obsidian vault. The skill integrates with the paper-review skill to provide seamless paper discovery and analysis workflows.

## Workflow Decision Tree

Follow this decision tree to determine the appropriate command:

```
User request type?
│
├─ "논문 리뷰해줘" / "Review this paper"
│  │
│  ├─ Context contains @filename.md in zotero_annotations/?
│  │  └─ YES → Use paper-review skill directly (no zotero skill needed)
│  │  └─ NO → Continue below
│  │
│  ├─ User specified paper name/topic?
│  │  └─ YES → search --list → (1개면 바로, 여러 개면 사용자에게 선택 요청) → import -c → paper-review
│  │  └─ NO (e.g., "방금 논문") → import --recent 1 --first → paper-review
│
├─ "논문 찾아줘" / "Search papers"
│  └─ search --list → 목록 출력 → 사용자 선택 후 import -c
│
├─ "논문 정보 확인" / "Show paper info"
│  └─ info -c citekey
│
├─ "논문 가져와줘" / "Import paper"
│  └─ import -c citekey
│
├─ "태그 달아줘" / "Add tags"
│  └─ add-tag -c citekey tag1 tag2
│
├─ "리뷰 완료 표시" / "Mark reviewed"
│  └─ mark-reviewed -c citekey --rating N
│
└─ "메모 추가" / "Add memo/note"
   ├─ 간단한 메모 → add-memo -c citekey "내용"
   └─ 상세 노트 → add-note -c citekey "내용"
```

**IMPORTANT:** Claude Code 환경에서는 대화형 fzf 선택이 불가능합니다. 항상 `--list`, `--first`, `--json` 같은 비대화형 옵션을 사용하세요.

## Search Workflow

### When to Use

Search when the user requests papers by author, tag, keyword, or date range, OR when a paper needs to be found before review.

### Basic Search (Non-interactive)

Run the search command with appropriate filters. **IMPORTANT: Always use non-interactive options (`--list`, `--first`, or `--json`) in Claude Code environment.**

```bash
# 검색 결과 목록 출력 (citekey, title, authors)
python3 scripts/zotero_tool.py search [OPTIONS] --list

# 첫 번째 결과 자동 선택
python3 scripts/zotero_tool.py search [OPTIONS] --first

# JSON 형식으로 출력 (프로그래밍용)
python3 scripts/zotero_tool.py search [OPTIONS] --json
```

**Available filters:**
- `--author "NAME"` - Search by author (partial match, case-insensitive)
- `--tag "TAG"` - Search by Zotero tag (partial match)
- `--collection "NAME"` - Search by collection/subcollection name (partial match)
- `--keyword "KEYWORD"` - Search in paper title (partial match)
- `--after YYYY-MM-DD` - Papers added after date
- `--before YYYY-MM-DD` - Papers added before date
- `--recent N` - Limit to N most recent papers

**Multiple filters use AND logic:**

```bash
# Example: Find Levine papers tagged "robotics" containing "VLA"
python3 scripts/zotero_tool.py search --author "Levine" --tag "robotics" --keyword "VLA" --list

# Example: Find papers in MyResearch collection
python3 scripts/zotero_tool.py search --collection "MyResearch" --list
```

### Output Processing

**Non-interactive modes (recommended for Claude Code):**

```bash
# 검색 결과가 1개일 때: --first로 자동 선택
citekey=$(python3 scripts/zotero_tool.py search --keyword "VLA" --first 2>/dev/null | grep -v "Selected:" | head -1)

# 검색 결과가 여러 개일 때: --list로 목록 확인 후 사용자에게 선택 요청
python3 scripts/zotero_tool.py search --author "Levine" --list
# → 사용자에게 목록 보여주고 어떤 논문을 원하는지 질문
```

**Note:** `--select-only` 옵션은 대화형 fzf 선택이 필요하므로 Claude Code에서 사용하지 않습니다.

## Import Workflow

### When to Use

Import when a paper needs to be added to the Obsidian vault, either after search or by direct citekey.

### Import by Citekey (Direct)

```bash
python3 scripts/zotero_tool.py import -c CITEKEY
```

**Output:**
- Creates `zotero_annotations/{citekey}.md` with:
  - YAML frontmatter (title, authors, year, DOI, tags, collections)
  - All annotations (highlights, comments, images)
  - Zotero URI links for quick access
- Automatically opens in Obsidian (unless `--no-open` specified)

### Import Recent Papers (Non-interactive)

```bash
# 가장 최근 논문 자동 선택하여 import
python3 scripts/zotero_tool.py import --recent 1 --first

# 최근 20개 중 첫 번째 import
python3 scripts/zotero_tool.py import --recent --first
```

**Note:** `--first` 옵션 없이 `--recent`만 사용하면 대화형 fzf가 필요합니다. Claude Code에서는 반드시 `--first`와 함께 사용하세요.

### Integration with Search

Typical workflow combining search and import:

```bash
# Search → Get citekey → Import
# 방법 1: 검색 결과가 1개일 때
python3 scripts/zotero_tool.py search --keyword "VLASH" --first
# → "Selected: tangVLASHRealTimeVLAs2025" 출력
python3 scripts/zotero_tool.py import -c tangVLASHRealTimeVLAs2025

# 방법 2: 검색 결과가 여러 개일 때
python3 scripts/zotero_tool.py search --author "Levine" --list
# → 목록 출력, 사용자에게 선택 요청 후 citekey로 import
```

## Info Workflow

### When to Use

Use info to quickly view paper metadata without creating files in the vault.

### Basic Usage

```bash
python3 scripts/zotero_tool.py info -c CITEKEY
```

**Output:**
- Title, authors, year
- DOI, URL
- Tags, collections
- Annotation statistics (count of highlights/comments/images)
- PDF path, Zotero URI

### Verbose Mode

Add `--verbose` to preview first 5 annotations:

```bash
python3 scripts/zotero_tool.py info -c CITEKEY --verbose
```

Useful for deciding whether to import and review the full paper.

## Integration with paper-review Skill

### ⚠️ 중요: 리뷰 파일 작성 위치

> **`zotero_annotations/` 폴더의 파일은 절대 수정하지 마세요!**
>
> - zotero_annotations 파일은 Zotero Integration이 자동 생성
> - 리뷰는 반드시 **별도 노트 파일**에 작성
> - 기본 위치: vault root `./{논문명}.md`

### Automatic Review After Import

When the user requests a review, follow this pattern:

1. **Search & Import**:
   - `search --keyword/--author ... --list` → `import -c {citekey}`
   - 또는 `import --recent --first`

2. **Create Review Note File** (zotero_annotations 파일 아님!):
   ```markdown
   # {논문 제목}

   ![[{citekey}]]

   ---

   ## 논문 리뷰

   (여기에 리뷰 작성)
   ```

3. **Invoke paper-review skill**: PDF 읽고 리뷰 작성

**Example workflow:**

```
User: "Levine이 쓴 VLA 논문 리뷰해줘"

1. python3 scripts/zotero_tool.py search --author "Levine" --keyword "VLA" --list
   → 검색 결과가 여러 개면 사용자에게 선택 요청
   → 검색 결과가 1개면 바로 진행
2. python3 scripts/zotero_tool.py import -c {citekey}
   → zotero_annotations/{citekey}.md 생성됨 (읽기 전용으로 취급!)
3. 새 노트 파일 생성: ./{논문명}.md (vault root)
4. **반드시 Skill tool로 paper-review 스킬을 invoke할 것. 직접 PDF를 읽거나 리뷰를 작성하지 말 것.**
```

### ❌ 잘못된 예시
```
# 이렇게 하면 안됨!
zotero_annotations/{citekey}.md 파일에 직접 리뷰 추가
→ Zotero 동기화 시 리뷰 내용 사라짐
```

### Import-Only Requests

When the user only wants to import without review:

```
User: "Levine 논문들 가져와줘"

1. python3 scripts/zotero_tool.py search --author "Levine" --list
   → 목록 보여주고 사용자에게 어떤 논문인지 질문
2. python3 scripts/zotero_tool.py import -c {citekey}
3. Confirm import complete (no review needed)
```

## Common Use Cases

### Use Case 1: Author + Topic Review

```
User: "Levine이 쓴 temporal action 관련 논문 리뷰해줘"

python3 scripts/zotero_tool.py search --author "Levine" --keyword "temporal action" --list
→ 검색 결과가 1개면 바로 import, 여러 개면 사용자에게 선택 요청
→ import -c {citekey}
→ paper-review
```

### Use Case 2: Recent Paper Review

```
User: "방금 추가한 논문 리뷰해줘"

python3 scripts/zotero_tool.py import --recent 1 --first
→ 가장 최근 논문 자동 선택 및 import
→ paper-review
```

### Use Case 3: Tagged Papers

```
User: "robotics 태그 논문 중에서 선택해서 리뷰해줘"

python3 scripts/zotero_tool.py search --tag "robotics" --recent 20 --list
→ 목록 출력, 사용자에게 선택 요청
→ import -c {선택된 citekey}
→ paper-review
```

### Use Case 4: Collection/Subcollection Papers

```
User: "MyResearch 컬렉션에 있는 논문들 보여줘"

python3 scripts/zotero_tool.py search --collection "MyResearch" --list
→ 컬렉션 내 모든 논문 목록 출력

User: "MyResearch에서 transformer 관련 논문 찾아줘"

python3 scripts/zotero_tool.py search --collection "MyResearch" --keyword "transformer" --list
→ 컬렉션 + 키워드 필터 조합
```

### Use Case 5: Quick Metadata Check

```
User: "이 논문 정보만 확인해줘"

python3 scripts/zotero_tool.py info -c {citekey}
→ Display metadata without importing
```

## Error Handling

### Better BibTeX Connection Error

```
BBT API error: [Errno 61] Connection refused
```

**Action:** Inform user that Zotero must be running with Better BibTeX plugin installed.

### No Search Results

When search returns empty:
1. Confirm search criteria with user
2. Suggest broader search terms
3. Check if paper exists in Zotero library

### Image Extraction Failures

```
Error extracting image: No module named 'fitz'
```

**Action:** PyMuPDF가 설치되어 있지 않습니다. 이미지 annotation이 필요하면 직접 설치 후 다시 import하세요:

```bash
pip3 install --break-system-packages pymupdf
python3 scripts/zotero_tool.py import -c {citekey}
```

**Note:** PyMuPDF 없이도 텍스트 하이라이트와 코멘트는 정상 작동합니다. 이미지만 스킵됩니다.

## Write Operations (pyzotero)

새로 추가된 쓰기 기능들입니다. Zotero Web API를 통해 논문 메타데이터를 수정할 수 있습니다.

### Add Tags

논문에 태그 추가:

```bash
python3 scripts/zotero_tool.py add-tag -c CITEKEY tag1 tag2 tag3
```

**Example:**
```bash
python3 scripts/zotero_tool.py add-tag -c levineVLA2024 robotics VLA important
```

### Remove Tag

논문에서 태그 제거:

```bash
python3 scripts/zotero_tool.py remove-tag -c CITEKEY tag_name
```

### Add Memo

Extra 필드에 메모 추가 (날짜 자동 포함):

```bash
python3 scripts/zotero_tool.py add-memo -c CITEKEY "메모 내용"
```

**Output in Zotero:**
```
[2025-12-20] 메모 내용
```

### Add Note

별도의 노트 아이템 생성 (child item):

```bash
python3 scripts/zotero_tool.py add-note -c CITEKEY "상세 노트 내용"
```

Zotero에서 논문 아래에 "Claude Review Note" 노트가 생성됩니다.

### Mark Reviewed

리뷰 완료 마킹 (태그 + Extra 한번에 업데이트):

```bash
python3 scripts/zotero_tool.py mark-reviewed -c CITEKEY --rating 4
```

**Effects:**
- `to-read` 태그 제거
- `completed` 태그 추가
- Extra 필드에 `Reviewed: 2025-12-20 | Rating: ★★★★☆` 추가

## Integration: Review + Mark Workflow

논문 리뷰 완료 후 Zotero에 마킹하는 워크플로우:

```
User: "이 논문 리뷰하고 Zotero에 완료 표시해줘"

1. import -c citekey → zotero_annotations 생성
2. paper-review skill → 리뷰 작성
3. mark-reviewed -c citekey --rating 4 → Zotero에 완료 마킹
4. add-tag -c citekey my-project → 프로젝트 태그 추가 (선택)
```

### Use Case 6: Review and Mark Complete

```
User: "방금 논문 리뷰하고 완료 처리해줘"

python3 scripts/zotero_tool.py import --recent 1 --first
→ paper-review skill
→ python3 scripts/zotero_tool.py mark-reviewed -c {citekey} --rating 4
```

### Use Case 7: Batch Tag Management

```
User: "my-project 관련 논문들에 태그 달아줘"

# 검색 후 각 논문에 태그 추가
python3 scripts/zotero_tool.py add-tag -c paper1 my-project
python3 scripts/zotero_tool.py add-tag -c paper2 my-project
```

## Resources

### scripts/zotero_tool.py

Main executable providing subcommands:

**Read operations (BBT + SQLite):**
- `search` - Search papers with filters
- `info` - View metadata
- `import` - Import to Obsidian vault

**Write operations (pyzotero):**
- `add-tag` - Add tags to paper
- `remove-tag` - Remove tag from paper
- `add-memo` - Add memo to Extra field
- `add-note` - Create note item
- `mark-reviewed` - Mark paper as reviewed

The script requires Zotero running with Better BibTeX plugin (port 23119).
Write operations additionally require pyzotero (`pip install pyzotero`).

### references/workflow_guide.md

Detailed reference documentation including:
- Complete command-line option reference
- Workflow patterns with examples
- Error handling solutions
- Tips for effective paper management

Load this reference when encountering issues or needing detailed command syntax.
