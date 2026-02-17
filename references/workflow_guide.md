# Zotero Tool Workflow Guide

## Command Reference

### search - 논문 검색

```bash
python3 scripts/zotero_tool.py search [OPTIONS]
```

**Options:**
- `--author "NAME"` - 저자명으로 검색 (부분 일치)
- `--tag "TAG"` - 태그로 검색 (부분 일치)
- `--keyword "KEYWORD"` - 제목에서 키워드 검색 (부분 일치)
- `--after YYYY-MM-DD` - 이 날짜 이후 추가된 논문
- `--before YYYY-MM-DD` - 이 날짜 이전 추가된 논문
- `--recent N` - 최근 N개로 제한
- `--select-only` - fzf 선택 후 citekey만 출력 (파일 생성 안함)

**복합 검색 (AND 로직):**
```bash
python3 scripts/zotero_tool.py search --author "Levine" --tag "robotics" --select-only
```

**Output:**
- `--select-only` 사용시: citekey만 stdout으로 출력
- 미사용시: 선택한 논문 정보 표시

### info - 메타데이터 조회

```bash
python3 scripts/zotero_tool.py info -c CITEKEY [OPTIONS]
```

**Options:**
- `-c, --citekey CITEKEY` - 논문 citekey (필수)
- `--verbose` - 주석 미리보기 포함 (처음 5개)

**Output:**
- 제목, 저자, 연도, DOI, URL
- 태그, 컬렉션
- 주석 통계 (하이라이트/코멘트/이미지 개수)
- PDF 경로, Zotero URI

### import - Obsidian으로 가져오기

```bash
python3 scripts/zotero_tool.py import [OPTIONS]
```

**Options:**
- `-c, --citekey CITEKEY` - citekey로 직접 가져오기 (자동 실행)
- `--recent [N]` - 최근 N개 논문 표시 (기본값: 20, fzf 선택 필요)
- `--select-only` - citekey만 출력, 파일 생성 안함
- `--no-open` - Obsidian에서 자동으로 열지 않기

**Output:**
- `zotero_annotations/{citekey}.md` 파일 생성
- 메타데이터 (YAML frontmatter)
- 주석 (하이라이트, 이미지, 코멘트)
- Zotero URI 링크

## Workflow Patterns

### Pattern 1: 저자/키워드로 검색 후 리뷰

```
User: "Levine이 쓴 VLA 논문 리뷰해줘"

1. python3 scripts/zotero_tool.py search --author "Levine" --keyword "VLA" --select-only
2. (사용자가 fzf에서 선택)
3. citekey 받음 (예: kimOpenVLAOpenSourceVisionLanguageAction2024)
4. python3 scripts/zotero_tool.py import -c kimOpenVLAOpenSourceVisionLanguageAction2024
5. paper-review skill 호출: @zotero_annotations/kimOpenVLAOpenSourceVisionLanguageAction2024.md
```

### Pattern 2: 최근 논문 리뷰

```
User: "방금 논문 리뷰해줘"

1. python3 scripts/zotero_tool.py import --recent 1 --select-only
2. (최근 1개면 fzf에서 빠르게 선택)
3. citekey 받음
4. python3 scripts/zotero_tool.py import -c {citekey}
5. paper-review skill 호출
```

### Pattern 3: 이미 import된 논문 리뷰

```
User: "Attention 리뷰해줘"

1. Check: zotero_annotations/Attention.md 또는 유사 파일 존재 확인
2. 존재하면 바로 paper-review skill 호출
3. 없으면:
   - python3 scripts/zotero_tool.py search --keyword "Attention" --select-only
   - import 후 리뷰
```

### Pattern 4: 메타데이터만 확인

```
User: "이 논문 정보 확인해줘"

python3 scripts/zotero_tool.py info -c {citekey}
```

### Pattern 5: 태그로 탐색

```
User: "robotics 태그 논문들 중에서 선택해서 리뷰해줘"

1. python3 scripts/zotero_tool.py search --tag "robotics" --recent 20 --select-only
2. fzf 선택
3. import → review
```

## Error Handling

### Better BibTeX API 에러

```
BBT API error: [Errno 61] Connection refused
```

**Solution**: Zotero가 실행 중인지 확인. Better BibTeX 플러그인이 설치되어 있는지 확인.

### No items found

검색 결과가 없을 때:
1. 검색어 확인 (오타, 대소문자는 상관없음)
2. Zotero 라이브러리에 실제로 해당 논문이 있는지 확인
3. 더 넓은 검색어 시도 (예: "Levine" 대신 "Lev")

### 이미지 추출 실패

```
Error extracting image: No module named 'fitz'
```

**Solution**: PyMuPDF 설치 필요하지만, 이미지 주석 없으면 무시 가능. 텍스트 하이라이트와 코멘트는 정상 작동.

## Tips

1. **복합 검색 활용**: `--author`, `--tag`, `--keyword`를 조합하여 정확한 논문 찾기
2. **--select-only로 확인 먼저**: import 전에 올바른 논문인지 확인
3. **info로 빠른 확인**: 전체 import 없이 메타데이터만 보기
4. **이미 import된 파일 재활용**: Obsidian vault의 zotero_annotations/ 폴더 확인
