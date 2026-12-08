#!/usr/bin/env python3
"""Idempotently enable Jellyfin fallback fonts in encoding.xml without clobbering UI settings."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from xml.dom import minidom

DEFAULT_ENCODING_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<EncodingOptions xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'xmlns:xsd="http://www.w3.org/2001/XMLSchema">\n'
    "  <EnableFallbackFont>true</EnableFallbackFont>\n"
    "  <FallbackFontPath>{fallback_dir}</FallbackFontPath>\n"
    "</EncodingOptions>\n"
)


def _get_direct_child(root: minidom.Element, tag: str) -> minidom.Element | None:
    for node in root.childNodes:
        if node.nodeType == node.ELEMENT_NODE and node.tagName == tag:
            return node
    return None


def _get_element_text(elem: minidom.Element | None) -> str:
    if elem is None:
        return ""
    return "".join(
        child.data for child in elem.childNodes if child.nodeType == child.TEXT_NODE
    ).strip()


def _set_element_text(doc: minidom.Document, elem: minidom.Element, value: str) -> None:
    for child in list(elem.childNodes):
        elem.removeChild(child)
    elem.appendChild(doc.createTextNode(value))


def _insert_element(
    doc: minidom.Document,
    root: minidom.Element,
    tag: str,
    value: str,
    after_elem: minidom.Element | None = None,
) -> minidom.Element:
    elem = doc.createElement(tag)
    elem.appendChild(doc.createTextNode(value))
    indent = doc.createTextNode("\n  ")

    if after_elem is not None and after_elem.nextSibling is not None:
        ref = after_elem.nextSibling
        root.insertBefore(elem, ref)
        root.insertBefore(indent, elem)
    else:
        if root.lastChild is not None and root.lastChild.nodeType == root.TEXT_NODE:
            root.insertBefore(indent, root.lastChild)
            root.insertBefore(elem, root.lastChild)
        else:
            root.appendChild(doc.createTextNode("  "))
            root.appendChild(elem)
            root.appendChild(doc.createTextNode("\n"))
    return elem


def _atomic_write_jellyfin_file(path: str, content: str) -> None:
    parent = os.path.dirname(path)
    fd, tmp_path = tempfile.mkstemp(prefix=".encoding.", suffix=".xml", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.chmod(tmp_path, 0o644)
        shutil.chown(tmp_path, user="jellyfin", group="jellyfin")
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: configure_fallback_fonts.py <encoding_xml_path> <fallback_dir>", file=sys.stderr)
        return 2

    encoding_path, fallback_dir = sys.argv[1], sys.argv[2]

    if not os.path.exists(encoding_path):
        _atomic_write_jellyfin_file(
            encoding_path, DEFAULT_ENCODING_XML.format(fallback_dir=fallback_dir)
        )
        print("CHANGED: created encoding.xml with fallback fonts enabled")
        return 0

    with open(encoding_path, "r", encoding="utf-8") as handle:
        raw_xml = handle.read()

    doc = minidom.parseString(raw_xml)
    root = doc.documentElement

    enable_elem = _get_direct_child(root, "EnableFallbackFont")
    path_elem = _get_direct_child(root, "FallbackFontPath")

    current_enable = _get_element_text(enable_elem).lower()
    current_path = _get_element_text(path_elem)

    if current_enable == "true" and current_path == fallback_dir:
        print("UNCHANGED")
        return 0

    if enable_elem is None:
        enable_elem = _insert_element(doc, root, "EnableFallbackFont", "true")
    elif current_enable != "true":
        _set_element_text(doc, enable_elem, "true")

    if path_elem is None:
        _insert_element(doc, root, "FallbackFontPath", fallback_dir, after_elem=enable_elem)
    elif current_path != fallback_dir:
        _set_element_text(doc, path_elem, fallback_dir)

    updated_xml = doc.toxml(encoding="utf-8").decode("utf-8")
    updated_xml = updated_xml.replace("?><", "?>\n<", 1)
    if not updated_xml.endswith("\n"):
        updated_xml += "\n"

    _atomic_write_jellyfin_file(encoding_path, updated_xml)
    print("CHANGED: updated EnableFallbackFont and FallbackFontPath")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
