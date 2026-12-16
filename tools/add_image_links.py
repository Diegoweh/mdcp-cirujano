#!/usr/bin/env python3
import argparse
import copy
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ET.register_namespace("", MAIN_NS)
ET.register_namespace("r", REL_NS)


def col_letter(cell_ref: str) -> str:
    match = re.match(r"([A-Z]+)", cell_ref)
    return match.group(1) if match else ""


def row_number(cell_ref: str) -> int:
    match = re.search(r"(\d+)$", cell_ref)
    return int(match.group(1)) if match else 0


def get_cell_value(cell: ET.Element, shared_strings: list[str]) -> str:
    cell_type = cell.attrib.get("t")
    value = cell.find(f"{{{MAIN_NS}}}v")
    if value is None:
        inline = cell.find(f"{{{MAIN_NS}}}is")
        if inline is None:
            return ""
        return "".join(text.text or "" for text in inline.iter(f"{{{MAIN_NS}}}t"))

    raw = value.text or ""
    if cell_type == "s":
        return shared_strings[int(raw)]
    return raw


def build_formula(url: str) -> str:
    escaped = url.replace('"', '""')
    return f'HYPERLINK("{escaped}","IMAGE")'


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_path")
    parser.add_argument("output_path")
    args = parser.parse_args()

    with zipfile.ZipFile(args.input_path, "r") as zin:
        file_map = {name: zin.read(name) for name in zin.namelist()}

    shared_strings = []
    if "xl/sharedStrings.xml" in file_map:
        shared_root = ET.fromstring(file_map["xl/sharedStrings.xml"])
        for item in shared_root.iter(f"{{{MAIN_NS}}}si"):
            shared_strings.append("".join(text.text or "" for text in item.iter(f"{{{MAIN_NS}}}t")))

    sheet_root = ET.fromstring(file_map["xl/worksheets/sheet1.xml"])
    sheet_data = sheet_root.find(f"{{{MAIN_NS}}}sheetData")
    if sheet_data is None:
        raise RuntimeError("sheetData not found in sheet1.xml")

    for row in sheet_data.findall(f"{{{MAIN_NS}}}row"):
        current_row = int(row.attrib["r"])
        cells = {col_letter(cell.attrib["r"]): cell for cell in row.findall(f"{{{MAIN_NS}}}c")}

        if current_row == 3:
            header = copy.deepcopy(next(iter(cells.values())))
            header.attrib["r"] = f"G{current_row}"
            header.attrib["t"] = "inlineStr"
            for child in list(header):
                header.remove(child)
            inline = ET.SubElement(header, f"{{{MAIN_NS}}}is")
            text = ET.SubElement(inline, f"{{{MAIN_NS}}}t")
            text.text = "IMAGE LINK"
            row.append(header)
            continue

        if current_row < 4:
            continue

        brand = get_cell_value(cells.get("B", ET.Element("empty")), shared_strings).strip()
        product = get_cell_value(cells.get("C", ET.Element("empty")), shared_strings).strip()
        if not brand and not product:
            continue

        query = " ".join(part for part in [brand, product, "product image"] if part).strip()
        url = "https://www.google.com/search?tbm=isch&q=" + urllib.parse.quote_plus(query)

        new_cell = ET.Element(f"{{{MAIN_NS}}}c", {"r": f"G{current_row}"})
        formula = ET.SubElement(new_cell, f"{{{MAIN_NS}}}f")
        formula.text = build_formula(url)
        row.append(new_cell)

    file_map["xl/worksheets/sheet1.xml"] = ET.tostring(sheet_root, encoding="utf-8", xml_declaration=True)

    with zipfile.ZipFile(args.output_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, data in file_map.items():
            zout.writestr(name, data)


if __name__ == "__main__":
    main()
