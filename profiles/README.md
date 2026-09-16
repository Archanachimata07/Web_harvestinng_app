# Extraction profiles (metadata-driven)

Drop a `.json` file here and it appears automatically in the CLI / Streamlit **Extract profile** dropdown.

## Profile shape

```json
{
  "name": "my_site",
  "description": "What this profile extracts",
  "fields": [
    {
      "key": "provider_name",
      "type": "text",
      "sources": [
        { "kind": "css", "selector": ".company-name", "attr": "text" },
        { "kind": "jsonld", "type": "Organization", "path": "name" }
      ]
    },
    {
      "key": "encoded_tags",
      "type": "tags",
      "sources": [
        { "kind": "css", "selector": "[data-code]", "attr": "data-code", "many": true },
        { "kind": "meta", "name": "keywords", "split": "," }
      ]
    }
  ]
}
```

## Field types

| type | Result |
|------|--------|
| `text` | single string |
| `list` / `tags` | list of strings |
| `number` | float |

## Source kinds

| kind | Purpose |
|------|---------|
| `css` | CSS selector (`attr`: `text` / `href` / any HTML attribute). Use `many: true` for lists. |
| `meta` | `<meta name>` or `property` |
| `jsonld` | JSON-LD block (`type` + dotted `path`) |
| `regex_page` | Regex over visible page text |
| `url` | From the page URL (`part`: full/domain/path/origin) |
| `const` | Hard-coded value |

Sources are tried **in order**; first non-empty wins.

Copy `custom_example.json` or use the Streamlit **Profiles** tab to edit fields visually,
then **Save as** a new name for each site.

## Streamlit Profiles tab

1. Open **Profiles**
2. Edit the fields table (add/remove rows, change selectors)
3. Save / Save as / Download / Upload
4. Select that profile in the sidebar before scraping
