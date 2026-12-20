#!/usr/bin/env python3

import json
import re
import subprocess
from pathlib import Path

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "articles" / "catalog.json"


def normalize_lines(text):
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    return lines


def normalized(value):
    return re.sub(r"\W+", " ", value.lower(), flags=re.UNICODE).strip()


def extract_abstract(lines, summary):
    joined = "\n".join(lines)
    match = re.search(
        r"\b(?:ABSTRACT|Abstract)\s*(?:—|--|-)?\s*(.+?)"
        r"(?=\n\s*(?:\d+(?:\.\d*)*[\s.)]|I{1,3}\.?\s|IV\.?\s|V(?:I{0,3})\.?\s)"
        r"|Keywords?\b|Introduction\b)",
        joined,
        re.IGNORECASE | re.DOTALL,
    )
    if match:
        abstract = re.sub(r"\s+", " ", match.group(1)).strip()
        abstract = re.sub(r"^(?:abstract\s*(?:—|--|-)?\s*)", "", abstract, flags=re.I)
        if 40 <= len(abstract) <= 5000:
            return abstract

    for i, line in enumerate(lines):
        if re.match(r"^abstract\b", line, re.I):
            parts = [re.sub(r"^abstract\b\s*(?:—|--|-)?\s*", "", line, flags=re.I)]
            for following in lines[i + 1:i + 12]:
                if re.match(r"^(?:\d+(?:\.\d*)*[\s.)]|I{1,3}\.?\s|IV\.?\s|V(?:I{0,3})\.?\s|Keywords?\b|Introduction\b)", following, re.I):
                    break
                parts.append(following)
            abstract = re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()
            if len(abstract) >= 40:
                return abstract
    return summary


def classify_heading(line):
    line = line.strip()
    if len(line) < 3 or len(line) > 180:
        return None
    if re.match(r"^Abstract\b", line, re.I):
        return ("subheader", "Abstract")
    match = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s+(.+)$", line)
    if match:
        number = match.group(1)
        heading = match.group(2).strip(" :-")
        return ("section", number, heading)
    match = re.match(r"^([IVX]{1,10})[.)]\s+(.+)$", line)
    if match:
        return ("section", match.group(1), match.group(2).strip(" :-"))
    if line.isupper() and 2 <= len(line.split()) <= 20:
        return ("section", None, line)
    if re.match(r"^(?:Introduction|Conclusion|References|Bibliography|Executive Overview|Summary)\b", line, re.I):
        return ("section", None, line)
    match = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s+(.+)$", line)
    if match:
        return ("subheader", f"{match.group(1)} {match.group(2)}")
    return None


def build_content(lines, article):
    title_words = set(normalized(article["title"]).split())
    cleaned = []
    for line in lines:
        value = normalized(line)
        if not value:
            continue
        if re.match(r"^page\s+\d+", value):
            continue
        if re.match(r"^\d+$", line):
            continue
        if value in {"manuscript for publishing consideration"}:
            continue
        if value == normalized(article["title"]) or value == normalized(article["summary"]):
            continue
        if re.search(r"©\s*\d{4}", line):
            continue
        cleaned.append(line)

    # Remove the title-page and abstract block so it is not repeated in content.
    start = 0
    for i, line in enumerate(cleaned):
        if re.match(r"^abstract\b", line, re.I):
            start = i
            break
    if start:
        next_heading = len(cleaned)
        for i in range(start + 1, len(cleaned)):
            heading = classify_heading(cleaned[i])
            if heading and heading[0] == "section":
                next_heading = i
                break
        cleaned = cleaned[:start] + cleaned[next_heading:]

    # Do not retain the title/subtitle as a separate "MAIN TEXT" section.
    first_heading = None
    for i, line in enumerate(cleaned):
        heading = classify_heading(line)
        if heading and heading[0] == "section":
            first_heading = i
            break
    if first_heading:
        cleaned = cleaned[first_heading:]

    # Remove repeated exact lines and title fragments after pages are combined.
    counts = {}
    for line in cleaned:
        key = normalized(line)
        counts[key] = counts.get(key, 0) + 1
    cleaned = [line for line in cleaned if counts[normalized(line)] < 3]

    sections = []
    current = None
    paragraph_lines = []

    def flush_paragraph():
        nonlocal paragraph_lines
        if not paragraph_lines:
            return
        text = re.sub(r"\s+", " ", " ".join(paragraph_lines)).strip()
        if text and len(text) > 2:
            current["content"].append({"type": "paragraph", "text": text})
        paragraph_lines = []

    for line in cleaned:
        heading = classify_heading(line)
        if heading:
            flush_paragraph()
            if heading[0] == "section":
                if current is not None:
                    if current["content"]:
                        sections.append(current)
                number = heading[1]
                current = {"type": "section", "heading": heading[2], "content": []}
                if number:
                    current = {"type": "section", "number": number, "heading": heading[2], "content": []}
            elif heading[0] == "subheader" and current is not None:
                current["content"].append({"type": "subheader", "text": heading[1]})
            continue

        if current is None:
            current = {"type": "section", "heading": "MAIN TEXT", "content": []}
        paragraph_lines.append(line)

    flush_paragraph()
    if current is not None and current["content"]:
        sections.append(current)
    if not sections:
        sections = [{"type": "section", "heading": "MAIN TEXT", "content": [{"type": "paragraph", "text": " ".join(cleaned)}]}]
    return sections


def convert_article(article, pdf_path, destination):
    reader = PdfReader(str(pdf_path))
    lines = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        lines.extend(normalize_lines(page_text))

    categories = [item.strip() for item in article["category"].split("/") if item.strip()]
    fields = [{"name": item, "url": ""} for item in categories]
    abstract = extract_abstract(lines, article["summary"])

    thesis = {
        "metadata": {
            "journal": "Independent Research Journal",
            "articleType": "Research Thesis",
            "title": article["title"].upper(),
            "subtitle": "",
            "date": article["year"],
            "authors": [
                {
                    "name": "Abraham Pollayil Alexander",
                    "url": "https://iotechx.github.io/abraham",
                }
            ],
            "affiliation": "Independent Researcher, Kozhikode, Kerala, India",
            "fields": fields,
            "abstract": abstract,
            "keywords": [],
        },
        "content": build_content(lines, article),
        "footer": {
            "year": article["year"],
            "license": "",
        },
    }

    destination.write_text(json.dumps(thesis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destination


def main():
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    original_catalog = json.loads(subprocess.check_output(
        ["git", "show", "HEAD:articles/catalog.json"],
        cwd=ROOT,
        text=True,
    ))
    original_by_id = {article["id"]: article for article in original_catalog}
    converted = []

    for article in catalog:
        if article.get("type") != "json":
            continue
        original = original_by_id.get(article["id"])
        if not original or original.get("type") != "pdf":
            continue
        pdf_path = (ROOT / original["file"]).resolve()
        destination = (ROOT / article["file"]).resolve()
        convert_article(article, pdf_path, destination)
        converted.append(destination.relative_to(ROOT).as_posix())
    for path in converted:
        print(path)


if __name__ == "__main__":
    main()
