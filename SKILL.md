---
name: zotero
description: This skill should be used when searching, importing, reviewing, or highlighting academic papers from Zotero. Use this skill when the user asks to review a paper (e.g., "Levine이 쓴 VLA 논문 리뷰해줘", "방금 논문 리뷰해줘"), search for papers by author/tag/keyword, get paper metadata, or highlight passages in Zotero PDFs (e.g., "하이라이트 해줘", "핵심 레퍼런스 하이라이트"). The skill integrates with the paper-review skill for automatic paper analysis after import.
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
├─ "메모 추가" / "Add memo/note"
│  ├─ 간단한 메모 → add-memo -c citekey "내용"
│  └─ 상세 노트 → add-note -c citekey "내용"
│
├─ "하이라이트 해줘" / "Highlight passages"
│  ├─ 리뷰에서 호출 (paper-review → zotero) → quotes JSON 받아서 실행 → re-import
│  └─ 독립 사용 → PDF 읽고 핵심 문장 수집 → quotes JSON 생성 → zotero_highlight.py highlight → re-import
│
├─ "Figure/Table 영역 annotation 해줘" / "Area annotation"
│  └─ render-page로 페이지 렌더링 → Claude Vision으로 bounding box 좌표 판별 → area로 annotation 생성 → re-import
│
├─ "하이라이트 삭제해줘" / "Delete highlights"
│  └─ zotero_annotations에서 annotation key 추출 → zotero_highlight.py delete --keys KEY1 KEY2 → re-import
│
├─ "중복 하이라이트 제거해줘" / "Remove duplicate highlights"
│  ├─ 먼저 dry-run → zotero_highlight.py dedup --dry-run → 중복 목록 확인
│  └─ 확인 후 실행 → zotero_highlight.py dedup → re-import
│
└─ "겹침 하이라이트 병합해줘" / "Merge overlapping highlights"
   ├─ dry-run → merge-overlaps --dry-run → 겹침 클러스터 확인
   └─ 확인 후 실행 → merge-overlaps → re-import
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
- 기본적으로 Obsidian에서 열지 않음 (`--open` 지정 시 열기)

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

## Highlight Workflow

### When to Use

PDF 원문에서 특정 문장들을 Zotero annotation으로 하이라이트할 때 사용. 두 가지 진입점:

1. **paper-review에서 위임**: 리뷰 과정에서 인용한 문장을 하이라이트
2. **독립 사용**: 리뷰 없이 PDF에서 직접 핵심 문장 하이라이트

### Highlight 실행 절차

**1단계: citekey로 PDF 경로 및 item-key 확인**

`zotero_annotations/{citekey}.md` frontmatter에서:
- `pdf-path`: PDF 경로 (`file:///` prefix 제거, `~/Zotero/storage/` 기준)
- item-key: pdf-path URL의 `/storage/{ITEMKEY}/` 부분

**2단계: quotes JSON 생성**

PDF를 읽고 하이라이트할 문장을 수집하여 JSON 생성:

```json
[
  {"text": "PDF에서 검색 가능한 정확한 원문 텍스트", "page": 3, "color": "#ffd400", "comment": "메모"},
  ...
]
```

**색상 팔레트:**

| 색상 | hex | 용도 |
|------|-----|------|
| Yellow | `#ffd400` | 핵심 정의/개념 |
| Green | `#5fb236` | 방법론/아키텍처 |
| Blue | `#2ea8e5` | 데이터셋/스펙 |
| Red | `#ff6666` | 한계/비판적 포인트 |
| Purple | `#a28ae5` | 기타 주목할 사항 |

**3단계: 실행**

```bash
# quotes JSON 저장
cat > /tmp/zotero_quotes_{citekey}.json << 'EOF'
[quotes 내용]
EOF

# 자동 실행 (토큰은 Zotero prefs.js에서 자동 탐색)
python3 .claude/skills/zotero/scripts/zotero_highlight.py highlight \
  --pdf-path "{pdf_path}" \
  --item-key "{item_key}" \
  --quotes-json /tmp/zotero_quotes_{citekey}.json
```

**동작 순서**: prefs.js에서 토큰 자동 탐색 → JS Bridge 자동 실행 → 실패 시 clipboard fallback

**4단계: re-import로 Obsidian 동기화**

```bash
python3 .claude/skills/zotero/scripts/zotero_tool.py import -c {citekey}
```

**5단계: 겹침 하이라이트 자동 검사 (하이라이트 생성 후)**

기존 하이라이트와 새 하이라이트가 겹칠 수 있으므로, 생성 후 자동으로 겹침 검사:

```bash
# dry-run으로 겹침 확인
python3 .claude/skills/zotero/scripts/zotero_highlight.py merge-overlaps \
  --pdf-path "{pdf_path}" --item-key "{item_key}" --dry-run

# 겹침이 있으면 사용자에게 보여주고 승인 후 실행
python3 .claude/skills/zotero/scripts/zotero_highlight.py merge-overlaps \
  --pdf-path "{pdf_path}" --item-key "{item_key}"

# 병합 후 re-import
python3 .claude/skills/zotero/scripts/zotero_tool.py import -c {citekey}
```

> **IMPORTANT:** Zotero annotation을 변경하는 모든 작업(highlight, area, delete, dedup, merge-overlaps) 후에는 반드시 re-import하여 `zotero_annotations/{citekey}.md` 파일을 최신 상태로 갱신할 것. 이 원칙은 아래 모든 워크플로우에 동일하게 적용된다.

## Area Annotation Workflow (Figure/Table 영역 선택)

### When to Use

PDF의 Figure, Table, Diagram 등 **비텍스트 영역**을 Zotero에 image(area) annotation으로 추가할 때 사용. 텍스트 하이라이트와 달리 bounding box rect를 지정하여 해당 영역 전체를 선택한다.

### 전체 흐름 (3단계)

```
[Step 1] render-page로 해당 페이지를 PNG 렌더링
    → Claude가 Read tool로 이미지를 보고 대상 영역의 bounding box 좌표를 시각적으로 판별
    → --blocks 옵션으로 텍스트 블록 좌표도 참고 가능

[Step 2] 좌표 확정
    → 텍스트 블록 좌표 + 시각적 판단을 종합하여 PyMuPDF 좌표(origin=top-left, pt 단위) 결정
    → 좌표는 x1, y1 (좌상단), x2, y2 (우하단) 형태

[Step 3] area 서브커맨드로 annotation 생성
    → 좌표 변환(y축 반전)과 JS 생성/실행을 자동 처리
```

### Step 1: 페이지 렌더링

```bash
python3 .claude/skills/zotero/scripts/zotero_highlight.py render-page \
  --pdf-path "{pdf_path}" \
  --page 10 \
  --blocks
```

출력:
- `/tmp/zotero_render_p{page}.png` — 2x 해상도 PNG (Claude Read tool로 열어볼 것)
- stdout: JSON `{"page": 10, "page_index": 9, "width_pt": 595.28, "height_pt": 841.89, ...}`
- stderr (`--blocks`): 텍스트 블록의 PyMuPDF 좌표 목록

### Step 2: 좌표 판별

Claude가 렌더링된 PNG를 Read tool로 보고:
1. 대상 figure/table의 경계를 시각적으로 파악
2. `--blocks` 출력의 텍스트 블록 좌표를 참고하여 정밀도 향상
3. PyMuPDF 좌표 체계(origin=top-left, pt 단위)로 x1, y1, x2, y2 결정

### Step 3: annotation 생성

```bash
python3 .claude/skills/zotero/scripts/zotero_highlight.py area \
  --pdf-path "{pdf_path}" \
  --item-key "{item_key}" \
  --page 10 \
  --rect 62 82 535 213 \
  --padding 5 \
  --color yellow \
  --comment "Table 2: Latent action vs GT action ablation"
```

**파라미터:**
- `--rect X1 Y1 X2 Y2`: PyMuPDF 좌표 (origin=top-left, pt 단위). 스크립트가 자동으로 Zotero 좌표(origin=bottom-left)로 변환
- `--padding`: 상하좌우 여백 (pt, 기본값 5)
- `--color`: hex 또는 이름 (yellow/green/blue/red/purple)
- `--comment`: annotation에 붙을 코멘트

**색상 가이드:**

| 색상 | 용도 |
|------|------|
| yellow | 핵심 결과 테이블 |
| green | 아키텍처 다이어그램 |
| blue | 데이터셋/스펙 테이블 |
| red | 비판적 포인트가 있는 figure |
| purple | 기타 주목할 figure |

**Step 4: re-import로 Obsidian 동기화**

```bash
python3 .claude/skills/zotero/scripts/zotero_tool.py import -c {citekey}
```

## Highlight 삭제 Workflow

### 특정 Annotation 삭제

`zotero_annotations/{citekey}.md`에서 삭제할 annotation의 key를 추출하여 삭제.

**annotation key 추출**: `annotation=YSWR726M` 형태에서 `YSWR726M` 부분이 key.

```bash
python3 .claude/skills/zotero/scripts/zotero_highlight.py delete \
  --item-key "{item_key}" \
  --keys YSWR726M YJ3SFNI2 CMAJSFLB

# 삭제 후 re-import
python3 .claude/skills/zotero/scripts/zotero_tool.py import -c {citekey}
```

### 중복 Annotation 자동 제거

같은 텍스트+페이지+색상의 중복 annotation을 탐지하여 제거. 가장 먼저 추가된(dateAdded 기준) annotation을 유지하고 나머지 삭제.

```bash
# 1단계: dry-run으로 중복 확인
python3 .claude/skills/zotero/scripts/zotero_highlight.py dedup \
  --item-key "{item_key}" \
  --dry-run

# 2단계: 확인 후 실제 삭제
python3 .claude/skills/zotero/scripts/zotero_highlight.py dedup \
  --item-key "{item_key}"

# 3단계: re-import
python3 .claude/skills/zotero/scripts/zotero_tool.py import -c {citekey}
```

**IMPORTANT:** dedup은 반드시 `--dry-run`으로 먼저 확인한 후 사용자에게 결과를 보여주고, 승인 받은 후 실제 삭제를 실행할 것.

### Use Case 8: 리뷰 후 하이라이트 (paper-review → zotero)

```
User: "이 논문 리뷰에서 핵심 부분 하이라이트 해줘"

1. paper-review가 리뷰/PDF에서 핵심 인용문 수집 → quotes JSON 생성
2. zotero_highlight.py 실행 → Zotero PDF에 자동 annotation 생성
3. re-import: python3 zotero_tool.py import -c {citekey}
```

### Use Case 9: 독립 하이라이트

```
User: "이 논문에서 methodology 부분 하이라이트 해줘"

1. citekey로 PDF 경로 확인
2. PDF 읽기 → 해당 부분 핵심 문장 수집 → quotes JSON 생성
3. zotero_highlight.py 실행
4. re-import: python3 zotero_tool.py import -c {citekey}
```

### Use Case 10: 핵심 레퍼런스 하이라이트

```
User: "이 논문 리뷰에서 핵심 레퍼런스들 하이라이트 해줘"

1. 리뷰 노트에서 핵심 레퍼런스 식별
2. PDF 원문에서 해당 레퍼런스 인용 부분 텍스트 수집 → quotes JSON
3. zotero_highlight.py highlight 실행
4. re-import: python3 zotero_tool.py import -c {citekey}
```

### Use Case 11: 특정 하이라이트 삭제

```
User: "이 annotation 삭제해줘" (annotation key 제공)

1. zotero_annotations/{citekey}.md에서 annotation key 확인
   (예: annotation=YSWR726M → key는 YSWR726M)
2. frontmatter의 pdf-path에서 item-key 추출
3. zotero_highlight.py delete --item-key {item_key} --keys YSWR726M
4. re-import: python3 zotero_tool.py import -c {citekey}
```

### Use Case 12: 중복 하이라이트 제거

```
User: "중복 하이라이트 제거해줘" / "중복 annotation 정리해줘"

1. zotero_annotations/{citekey}.md frontmatter에서 item-key 추출
2. dry-run으로 중복 확인:
   python3 zotero_highlight.py dedup --item-key {item_key} --dry-run
3. 결과를 사용자에게 보여주고 승인 요청
4. 승인 후 실제 삭제:
   python3 zotero_highlight.py dedup --item-key {item_key}
5. Zotero에서 re-import하여 annotation 파일 갱신:
   python3 zotero_tool.py import -c {citekey}
```

### Use Case 13: Figure/Table 영역 annotation

```
User: "이 논문에서 Table 2 영역 annotation 해줘"

1. citekey로 PDF 경로 및 item-key 확인 (zotero_annotations frontmatter)
2. render-page로 해당 페이지 렌더링:
   python3 zotero_highlight.py render-page --pdf-path {pdf_path} --page 10 --blocks
3. Claude가 렌더링 이미지를 Read tool로 보고 Table 2의 bounding box 좌표 판별
4. area 서브커맨드로 annotation 생성:
   python3 zotero_highlight.py area --pdf-path {pdf_path} --item-key {item_key} \
     --page 10 --rect 62 82 535 213 --padding 5 --color yellow --comment "Table 2: ..."
5. re-import: python3 zotero_tool.py import -c {citekey}
```

### Use Case 14: 논문의 주요 Figure들 일괄 annotation

```
User: "Figure 1, 3, 5 영역 annotation 해줘"

1. 각 Figure가 있는 페이지를 찾기 (PDF 텍스트 검색으로 "Figure N" 위치)
2. 각 페이지를 render-page로 렌더링
3. Claude Vision으로 각 figure의 bounding box 판별
4. area 서브커맨드를 반복 실행하여 각 figure에 annotation 생성
5. re-import: python3 zotero_tool.py import -c {citekey}
```

### Use Case 15: 겹침 하이라이트 병합

```
User: "겹침 하이라이트 병합해줘" / "overlapping highlight 정리해줘"

1. zotero_annotations/{citekey}.md frontmatter에서 pdf-path, item-key 추출
2. dry-run으로 겹침 확인:
   python3 zotero_highlight.py merge-overlaps \
     --pdf-path {pdf_path} --item-key {item_key} --dry-run
3. 겹침 클러스터를 사용자에게 보여주고 승인 요청
4. 승인 후 실제 병합:
   python3 zotero_highlight.py merge-overlaps \
     --pdf-path {pdf_path} --item-key {item_key}
5. re-import: python3 zotero_tool.py import -c {citekey}
```

**겹침 유형:**
- **Near-exact**: 구두점/공백 차이 ("...robot data." vs "...robot data")
- **Containment**: 한 텍스트가 다른 텍스트를 포함 ("This dataset comprises 344..." vs "344...")
- **Suffix-prefix**: 20자 이상 겹침, 같은 색상일 때만 (다른 색상의 인접 하이라이트는 의도적)

**Cross-color 병합:** exact/containment 겹침은 색상이 달라도 병합. 최신 dateAdded의 색상을 채택 (사용자의 마지막 판단이 더 정확). dry-run 시 `[MIXED COLORS]` 태그로 표시.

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

### scripts/zotero_highlight.py

Zotero PDF annotation 관리 도구. 6개의 서브커맨드:

- **`render-page`**: PDF 페이지를 PNG로 렌더링. Claude Vision이 figure/table 위치를 판별하는 데 사용. `--blocks`로 텍스트 블록 좌표도 출력. PyMuPDF 필요.
- **`highlight`**: PDF에서 인용 문장 좌표를 찾아 하이라이트 annotation 생성. PyMuPDF 필요.
- **`area`**: Figure/Table 등 비텍스트 영역에 image(area) annotation 생성. `--rect`로 bounding box 지정, `--padding`으로 여백 추가. PyMuPDF 필요.
- **`delete`**: annotation key를 지정하여 특정 annotation 삭제. PyMuPDF 불필요.
- **`dedup`**: 중복 annotation 자동 탐지/제거. `--dry-run`으로 미리보기 가능. PyMuPDF 불필요.
- **`merge-overlaps`**: 겹침 하이라이트 자동 탐지/병합. near-exact, containment, suffix-prefix 겹침을 감지하여 하나로 병합. `--dry-run`으로 미리보기 가능. PyMuPDF 필요.

공통 옵션:
- `--item-key`: PDF attachment의 Zotero item key (필수)
- `--token`: JS Bridge 인증 토큰 (없으면 prefs.js에서 자동 탐색)
- `--clipboard`: JS 코드를 클립보드에 복사
- `--output`: JS 코드를 파일로 저장

### references/workflow_guide.md

Detailed reference documentation including:
- Complete command-line option reference
- Workflow patterns with examples
- Error handling solutions
- Tips for effective paper management

Load this reference when encountering issues or needing detailed command syntax.
