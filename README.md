# Zotero Skill for Claude Code

A Claude Code skill for searching, importing, and managing academic papers from Zotero.

## Features

- **Search**: Find papers by author, tag, collection, keyword, or date range
- **Import**: Export papers with annotations to Obsidian markdown
- **Metadata**: View paper details without importing
- **Write Operations**: Add tags, memos, notes, and mark papers as reviewed

## Prerequisites

- [Zotero](https://www.zotero.org/) (must be running)
- [Better BibTeX](https://retorque.re/zotero-better-bibtex/) plugin for Zotero
- Python 3.8+
- [pyzotero](https://github.com/urschrei/pyzotero) (optional, for write operations)
- [PyMuPDF](https://pymupdf.readthedocs.io/) (optional, for image annotation extraction)

## Installation

1. Copy the `zotero` folder to `.claude/skills/` in your project
2. Set environment variables for write operations (optional):
   ```bash
   export ZOTERO_LIBRARY_ID="your_library_id"
   export ZOTERO_API_KEY="your_api_key"
   ```

## Usage

### Search Papers

```bash
# By author
python3 scripts/zotero_tool.py search --author "Levine" --list

# By tag
python3 scripts/zotero_tool.py search --tag "robotics" --list

# By collection
python3 scripts/zotero_tool.py search --collection "MyResearch" --list

# By keyword in title
python3 scripts/zotero_tool.py search --keyword "VLA" --list

# Combined filters (AND logic)
python3 scripts/zotero_tool.py search --author "Levine" --tag "robotics" --list

# Recent papers
python3 scripts/zotero_tool.py search --recent 10 --list
```

### Import Papers

```bash
# By citekey
python3 scripts/zotero_tool.py import -c kimOpenVLA2024

# Most recent paper
python3 scripts/zotero_tool.py import --recent 1 --first

# Without opening in Obsidian
python3 scripts/zotero_tool.py import -c citekey --no-open
```

### View Metadata

```bash
python3 scripts/zotero_tool.py info -c citekey
python3 scripts/zotero_tool.py info -c citekey --verbose  # with annotation preview
```

### Write Operations (requires pyzotero)

```bash
# Add tags
python3 scripts/zotero_tool.py add-tag -c citekey tag1 tag2

# Remove tag
python3 scripts/zotero_tool.py remove-tag -c citekey tag_name

# Add memo to Extra field
python3 scripts/zotero_tool.py add-memo -c citekey "memo content"

# Create note item
python3 scripts/zotero_tool.py add-note -c citekey "detailed note"

# Mark as reviewed
python3 scripts/zotero_tool.py mark-reviewed -c citekey --rating 4
```

## File Structure

```
zotero/
├── SKILL.md                  # Main skill definition
├── references/
│   └── workflow_guide.md     # Detailed command reference
├── scripts/
│   └── zotero_tool.py        # CLI tool
└── README.md
```

## Output Format

Imported papers are saved to `zotero_annotations/{citekey}.md` with:

- YAML frontmatter (title, authors, year, DOI, tags, collections)
- All annotations (highlights, comments, images)
- Zotero URI links for quick navigation

## Environment Variables

| Variable | Required | Description |
| --- | --- | --- |
| `CLAUDE_PROJECT_DIR` | Yes | Set automatically by Claude Code |
| `ZOTERO_LIBRARY_ID` | For writes | Your Zotero user library ID |
| `ZOTERO_API_KEY` | For writes | Zotero API key from zotero.org/settings/keys |

## Non-Interactive Mode

For Claude Code (no terminal UI), always use non-interactive options:

- `--list`: Output results as tab-separated text
- `--first`: Auto-select first result
- `--json`: Output as JSON

## Integration

This skill integrates with the `paper-review` skill for seamless paper discovery and review workflows.

## License

MIT
