#!/usr/bin/env python3
import argparse
import csv
import html
import json
import os
import re
import shutil
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
}
SEARCH_ENDPOINT = "https://html.duckduckgo.com/html/?q={query}"


class MetaImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta_images = []
        self.links = []
        self.json_ld = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "meta":
            prop = (attrs_dict.get("property") or attrs_dict.get("name") or "").lower()
            content = attrs_dict.get("content")
            if content and prop in {"og:image", "og:image:url", "twitter:image", "twitter:image:src"}:
                self.meta_images.append(content.strip())
        elif tag == "link":
            rel = (attrs_dict.get("rel") or "").lower()
            href = attrs_dict.get("href")
            if href and rel in {"image_src", "preload"}:
                self.links.append(href.strip())
        elif tag == "script":
            script_type = (attrs_dict.get("type") or "").lower()
            if script_type == "application/ld+json":
                self._inside_json_ld = True
            else:
                self._inside_json_ld = False
        else:
            self._inside_json_ld = False

    def handle_data(self, data):
        if getattr(self, "_inside_json_ld", False):
            self.json_ld.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self._inside_json_ld = False


def fetch(url: str, timeout: int = 20) -> Tuple[bytes, Dict]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(), dict(response.headers)


def parse_xlsx_products(path: str) -> List[Tuple[str, str]]:
    with zipfile.ZipFile(path) as zf:
        shared_strings = []
        if "xl/sharedStrings.xml" in zf.namelist():
            shared_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for item in shared_root.iter(f"{{{MAIN_NS}}}si"):
                shared_strings.append("".join(text.text or "" for text in item.iter(f"{{{MAIN_NS}}}t")))

        def cell_value(cell: ET.Element) -> str:
            cell_type = cell.attrib.get("t")
            value = cell.find(f"{{{MAIN_NS}}}v")
            if value is None:
                inline = cell.find(f"{{{MAIN_NS}}}is")
                if inline is None:
                    return ""
                return "".join(text.text or "" for text in inline.iter(f"{{{MAIN_NS}}}t"))
            raw = value.text or ""
            return shared_strings[int(raw)] if cell_type == "s" else raw

        sheet_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        products = OrderedDict()
        for row in sheet_root.findall(f".//{{{MAIN_NS}}}sheetData/{{{MAIN_NS}}}row"):
            row_number = int(row.attrib["r"])
            if row_number < 4:
                continue
            row_data = {}
            for cell in row.findall(f"{{{MAIN_NS}}}c"):
                column = re.match(r"[A-Z]+", cell.attrib["r"]).group(0)
                row_data[column] = cell_value(cell).strip()
            brand = row_data.get("B", "")
            product = row_data.get("C", "")
            if brand or product:
                products.setdefault((brand, product), None)
        return list(products.keys())


def extract_search_results(html_text: str) -> List[str]:
    results = []
    for match in re.finditer(r'href="(?P<href>//duckduckgo\.com/l/\?uddg=[^"]+)"', html_text):
        href = html.unescape(match.group("href"))
        if href.startswith("//"):
            href = "https:" + href
        parsed = urllib.parse.urlparse(href)
        query = urllib.parse.parse_qs(parsed.query)
        target = query.get("uddg", [None])[0]
        if target:
            results.append(urllib.parse.unquote(target))
    return list(OrderedDict.fromkeys(results))


def normalize_url(base_url: str, candidate: str) -> str:
    return urllib.parse.urljoin(base_url, html.unescape(candidate))


def extract_jsonld_images(raw_json: str) -> List[str]:
    images = []
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return images

    def walk(node):
        if isinstance(node, dict):
            if "image" in node:
                image_value = node["image"]
                if isinstance(image_value, str):
                    images.append(image_value)
                elif isinstance(image_value, list):
                    for item in image_value:
                        if isinstance(item, str):
                            images.append(item)
                        elif isinstance(item, dict) and isinstance(item.get("url"), str):
                            images.append(item["url"])
                elif isinstance(image_value, dict) and isinstance(image_value.get("url"), str):
                    images.append(image_value["url"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(parsed)
    return images


def choose_image_candidate(page_url: str, html_bytes: bytes, headers: Dict) -> List[str]:
    content_type = headers.get("Content-Type", "")
    charset_match = re.search(r"charset=([\\w-]+)", content_type, flags=re.I)
    encoding = charset_match.group(1) if charset_match else "utf-8"
    try:
        html_text = html_bytes.decode(encoding, errors="ignore")
    except LookupError:
        html_text = html_bytes.decode("utf-8", errors="ignore")

    parser = MetaImageParser()
    parser.feed(html_text)
    candidates = []
    for candidate in parser.meta_images + parser.links:
        if candidate:
            candidates.append(normalize_url(page_url, candidate))
    for raw_json in parser.json_ld:
        for candidate in extract_jsonld_images(raw_json):
            candidates.append(normalize_url(page_url, candidate))

    filtered = []
    seen = set()
    for candidate in candidates:
        lower = candidate.lower()
        if not lower.startswith(("http://", "https://")):
            continue
        if any(block in lower for block in [".svg", "sprite", "logo", "icon", "avatar"]):
            continue
        if candidate not in seen:
            filtered.append(candidate)
            seen.add(candidate)
    return filtered


def download_image(url: str, destination_base: str) -> Optional[str]:
    try:
        image_bytes, headers = fetch(url, timeout=30)
    except Exception:
        return None

    content_type = (headers.get("Content-Type") or "").split(";")[0].strip().lower()
    extension = IMAGE_EXTENSIONS.get(content_type)
    if not extension:
        parsed_path = urllib.parse.urlparse(url).path.lower()
        for suffix in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"]:
            if parsed_path.endswith(suffix):
                extension = ".jpg" if suffix == ".jpeg" else suffix
                break
    if not extension or len(image_bytes) < 2048:
        return None

    output_path = destination_base + extension
    with open(output_path, "wb") as handle:
        handle.write(image_bytes)
    return output_path


def sanitize_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "", value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:120] or "image"


def search_and_download(brand: str, product: str, out_dir: str) -> Dict:
    query = " ".join(part for part in [brand, product, "makeup"] if part).strip()
    search_url = SEARCH_ENDPOINT.format(query=urllib.parse.quote_plus(query))
    result = {
        "brand": brand,
        "product": product,
        "query": query,
        "search_url": search_url,
        "source_page": "",
        "image_url": "",
        "file_name": "",
        "status": "not_found",
        "error": "",
    }

    try:
        search_bytes, search_headers = fetch(search_url, timeout=25)
        search_text = search_bytes.decode("utf-8", errors="ignore")
        search_results = extract_search_results(search_text)
    except Exception as exc:
        result["status"] = "search_failed"
        result["error"] = str(exc)
        return result

    base_name = sanitize_filename(f"{brand} - {product}".strip(" -"))
    destination_base = os.path.join(out_dir, base_name)

    for candidate_page in search_results[:6]:
        try:
            page_bytes, page_headers = fetch(candidate_page, timeout=25)
            candidates = choose_image_candidate(candidate_page, page_bytes, page_headers)
        except Exception:
            continue

        for image_url in candidates[:5]:
            downloaded_path = download_image(image_url, destination_base)
            if downloaded_path:
                result["source_page"] = candidate_page
                result["image_url"] = image_url
                result["file_name"] = os.path.basename(downloaded_path)
                result["status"] = "downloaded"
                return result

    result["status"] = "not_found"
    return result


def write_manifest(manifest_path: str, rows: List[Dict]) -> None:
    with open(manifest_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["brand", "product", "query", "status", "file_name", "source_page", "image_url", "search_url", "error"],
        )
        writer.writeheader()
        writer.writerows(rows)


def make_zip(source_dir: str, zip_path: str) -> None:
    archive_base, _ = os.path.splitext(zip_path)
    shutil.make_archive(archive_base, "zip", source_dir)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("xlsx_path")
    parser.add_argument("output_dir")
    parser.add_argument("zip_path")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    products = parse_xlsx_products(args.xlsx_path)
    results = []

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(search_and_download, brand, product, args.output_dir): (brand, product)
            for brand, product in products
        }
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            time.sleep(0.2)

    results.sort(key=lambda row: (row["brand"], row["product"]))
    manifest_path = os.path.join(args.output_dir, "manifest.csv")
    write_manifest(manifest_path, results)
    make_zip(args.output_dir, args.zip_path)

    downloaded = sum(1 for row in results if row["status"] == "downloaded")
    print(f"downloaded={downloaded}")
    print(f"total={len(results)}")
    print(f"manifest={manifest_path}")
    print(f"zip={args.zip_path}")


if __name__ == "__main__":
    main()
