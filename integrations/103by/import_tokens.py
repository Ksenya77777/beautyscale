#!/usr/bin/env python3
"""Превращает файл токенов от 103.by (xlsx: ID, Адрес, Токен) в tokens.json для orders_103.py.

Токены в git не хранятся. Запуск на Mac:
  python3 -I import_tokens.py "~/Downloads/Beauty Scale(tokens).xlsx" tokens.json
затем tokens.json копируется на сервер и удаляется локально (команда в README.md).
Только стандартная библиотека.
"""
import json
import os
import re
import sys
import zipfile
from pathlib import Path


def cells(xlsx):
    z = zipfile.ZipFile(xlsx)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        x = z.read("xl/sharedStrings.xml").decode()
        shared = ["".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S))
                  for si in re.findall(r"<si>(.*?)</si>", x, re.S)]
    x = z.read("xl/worksheets/sheet1.xml").decode()
    for row in re.findall(r"<row[^>]*>(.*?)</row>", x, re.S):
        out = []
        for attrs, inner in re.findall(r"<c ([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
            v = re.search(r"<v>(.*?)</v>", inner or "")
            t = re.search(r"<t[^>]*>(.*?)</t>", inner or "")
            val = v.group(1) if v else (t.group(1) if t else "")
            if 't="s"' in attrs and v:
                val = shared[int(val)]
            out.append(val.strip())
        yield out


def main():
    src, dst = Path(os.path.expanduser(sys.argv[1])), Path(sys.argv[2])
    tokens = {r[0]: r[2] for r in cells(src) if len(r) >= 3 and r[0].isdigit() and r[2]}
    if len(tokens) != 7:
        sys.exit(f"Ожидалось 7 точек, найдено {len(tokens)}")
    dst.write_text(json.dumps(tokens, indent=1), encoding="utf-8")
    os.chmod(dst, 0o600)
    print(f"{dst}: точки {', '.join(tokens)}")


if __name__ == "__main__":
    main()
