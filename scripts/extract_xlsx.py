#!/usr/bin/env python3
"""Extract cell text from an .xlsx workbook using only the Python standard library.

Usage: python extract_xlsx.py <file.xlsx>

Exit codes: 0 成功; 1 用法错误或无法读取工作簿.
"""

import posixpath
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"main": MAIN_NS}


def column_index(cell_ref):
    match = re.match(r"([A-Z]+)", cell_ref or "")
    if not match:
        return 0
    index = 0
    for char in match.group(1):
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index


def read_shared_strings(archive):
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    strings = []
    for item in root.findall("main:si", NS):
        parts = [node.text or "" for node in item.iter(f"{{{MAIN_NS}}}t")]
        strings.append("".join(parts))
    return strings


def read_sheets(archive):
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    relations = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {rel.get("Id"): rel.get("Target", "") for rel in relations}

    sheets = []
    sheet_nodes = workbook.find("main:sheets", NS)
    if sheet_nodes is None:
        return sheets
    for sheet in sheet_nodes:
        name = sheet.get("name", "未命名")
        rel_id = sheet.get(f"{{{REL_NS}}}id")
        target = targets.get(rel_id, "")
        if target.startswith("/"):
            target = target.lstrip("/")
        elif target.startswith("xl/"):
            target = posixpath.normpath(target)
        else:
            target = posixpath.normpath(posixpath.join("xl", target))
        sheets.append((name, target))
    return sheets


def cell_text(cell, shared_strings):
    cell_type = cell.get("t")
    if cell_type == "inlineStr":
        parts = [node.text or "" for node in cell.iter(f"{{{MAIN_NS}}}t")]
        return "".join(parts)

    value = cell.find("main:v", NS)
    if value is None or value.text is None:
        return ""
    if cell_type == "s":
        try:
            return shared_strings[int(value.text)]
        except (ValueError, IndexError):
            return ""
    return value.text


def extract(path):
    with zipfile.ZipFile(path) as archive:
        shared_strings = read_shared_strings(archive)
        for name, target in read_sheets(archive):
            print(f"## 工作表：{name}")
            try:
                root = ET.fromstring(archive.read(target))
            except KeyError:
                print("(无法读取该工作表)")
                print()
                continue

            for row in root.iter(f"{{{MAIN_NS}}}row"):
                cells = {}
                for cell in row:
                    if cell.tag != f"{{{MAIN_NS}}}c":
                        continue
                    index = column_index(cell.get("r"))
                    text = cell_text(cell, shared_strings).strip()
                    if text:
                        cells[index] = text
                if not cells:
                    continue
                last = max(cells)
                line = "\t".join(cells.get(i, "") for i in range(1, last + 1))
                print(line.rstrip())
            print()


def main():
    if len(sys.argv) != 2:
        print("用法: python extract_xlsx.py <文件.xlsx>", file=sys.stderr)
        return 1
    path = sys.argv[1]
    try:
        extract(path)
    except FileNotFoundError:
        print(f"错误: 文件不存在: {path}", file=sys.stderr)
        return 1
    except zipfile.BadZipFile:
        print(f"错误: 不是有效的 .xlsx 文件: {path}", file=sys.stderr)
        return 1
    except (KeyError, ET.ParseError) as exc:
        print(f"错误: 无法解析工作簿 {path}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())