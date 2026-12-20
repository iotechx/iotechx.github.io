# IOTechX

Static A4 journal reader for independent research articles.

## Article files

All article manuscripts and image assets are stored directly in `articles/`; article subfolders are not used. Manuscripts use `thesis_<article-id>.json` names, and images use `image_<article-id>_<figure-name>.png` names.

The article list is generated from `articles/catalog.json`. Add JSON manuscripts there using paths relative to the repository root.

All active JSON theses use the same top-level structure: `metadata`, `content`, and `footer`. Metadata contains the article details and abstract; content is an ordered list of typed blocks such as sections, figures, tables, frameworks, and bibliography entries.