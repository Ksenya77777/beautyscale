#!/usr/bin/env python3
"""Выгрузка остатков beautyscale.by (Tilda) в формат 103.by и загрузка на их FTP.

Источник: постоянная ссылка на YML-фид магазина Tilda (Магазин -> Синхронизации -> YML).
Результат: CSV по требованиям 103.by (поля apteka, drug, id, producer, country, count,
price, barcode; цена с запятой) и, если заданы доступы, загрузка на FTP 103.by.
Точки продаж 103.by (id и название) берутся из points.json: на каждую точку свой файл,
id точки в имени файла (FILE_NAME с {id}), остатки одинаковые (один склад в Tilda).

Только стандартная библиотека Python 3. Настройки берутся из переменных окружения
(файл .env рядом со скриптом или путь в BS103_ENV), см. config.example.env.

Запуск:
  python3 tilda_yml_to_103.py                 # скачать фид, собрать CSV, загрузить на FTP
  python3 tilda_yml_to_103.py --no-upload     # только собрать CSV
  python3 tilda_yml_to_103.py --yml file.yml  # взять фид из файла (для проверки)
"""
import argparse
import csv
import ftplib
import io
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = ["apteka", "drug", "id", "producer", "country", "count", "price", "barcode"]


def load_env(path):
    """Простой загрузчик KEY=VALUE, не перезаписывает уже заданные переменные."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def cfg(name, default=""):
    return os.environ.get(name, default)


def fetch_yml(url):
    req = urllib.request.Request(url, headers={"User-Agent": "beautyscale-103-export/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def load_brands(path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def load_points(path):
    """Точки продаж 103.by: [{"id": "...", "apteka": "..."}]. Нет файла: одна точка из APTEKA."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return [{"id": "", "apteka": cfg("APTEKA", "Beautyscale, г. Минск, ул. Киселёва, 67")}]


def load_barcodes(path):
    """Необязательная таблица штрихкодов: CSV с колонками id;barcode (id = UID товара в Tilda)."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["id"].strip(): r["barcode"].strip()
                for r in csv.DictReader(f, delimiter=";") if r.get("id") and r.get("barcode")}


def load_volumes(path):
    """Необязательная таблица объёмов: CSV id;volume (например «250 мл»). Объём дописывается к названию,
    если в названии его ещё нет (103.by просит объём в выгрузке, 04.12.2026)."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["id"].strip(): r["volume"].strip()
                for r in csv.DictReader(f, delimiter=";") if r.get("id") and r.get("volume")}


def load_excluded_ids(path):
    """Необязательный список UID товаров, которые не выгружаем в 103.by (по одному в строке, # комментарий)."""
    if not path.exists():
        return set()
    return {l.split("#")[0].strip() for l in path.read_text(encoding="utf-8-sig").splitlines() if l.split("#")[0].strip()}


def text(el, tag):
    node = el.find(tag)
    return (node.text or "").strip() if node is not None and node.text else ""


def param(el, names):
    for p in el.findall("param"):
        if (p.get("name") or "").strip().lower() in names and p.text:
            return p.text.strip()
    return ""


def load_extra_items(path):
    """Товары без остатка, которых нет в YML-фиде Tilda: CSV id;brand;name;price;barcode (выгружаются с количеством 0)."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f, delimiter=";") if r.get("id") and r.get("barcode")]


def build_rows(yml_bytes, brands, apteka, exclude_re, only_in_stock=True, only_with_brand=True,
               barcodes=None, volumes=None, excluded_ids=None, extra_items=None):
    barcodes = barcodes or {}
    volumes = volumes or {}
    excluded_ids = excluded_ids or set()
    root = ET.fromstring(yml_bytes)
    feed_date = root.get("date", "")
    rows, skipped = [], {"no_stock": 0, "excluded": 0, "no_price": 0, "no_brand": 0}
    seen = set()
    for offer in root.iter("offer"):
        name = re.sub(r"\s+", " ", text(offer, "name").lstrip("#& ")).strip()
        oid = offer.get("id", "").strip()
        if not oid or oid in seen:
            continue
        seen.add(oid)
        if oid in excluded_ids:
            skipped["excluded"] += 1
            continue
        vol = volumes.get(oid)
        if vol and not re.search(r"\d\s*(мл|ml|г|гр|g|л|l)\b", name, re.I):
            name = f"{name} {vol}"
        if exclude_re and re.search(exclude_re, name, re.I):
            skipped["excluded"] += 1
            continue
        count_raw = text(offer, "count")
        try:
            count = int(float(count_raw)) if count_raw else 0
        except ValueError:
            count = 0
        if only_in_stock and count <= 0:
            skipped["no_stock"] += 1
            continue
        price_raw = text(offer, "price")
        if not price_raw:
            skipped["no_price"] += 1
            continue
        price = f"{float(price_raw):.2f}".replace(".", ",")
        vendor = text(offer, "vendor")
        if only_with_brand and not vendor:
            skipped["no_brand"] += 1
            continue
        brand = brands.get(vendor, {})
        barcode = barcodes.get(oid) or text(offer, "barcode") or param(offer, {"штрихкод", "штрих-код", "barcode", "ean"})
        rows.append({
            "apteka": apteka,
            "drug": name,
            "id": oid,
            "producer": brand.get("producer") or vendor,
            "country": brand.get("country", ""),
            "count": str(count),
            "price": price,
            "barcode": barcode,
        })
    for it in extra_items or []:
        oid = it["id"].strip()
        if oid in seen or oid in excluded_ids:
            continue
        seen.add(oid)
        vendor = it.get("brand", "").strip()
        brand = brands.get(vendor, {})
        rows.append({
            "apteka": apteka,
            "drug": re.sub(r"\s+", " ", it["name"].lstrip("#& ")).strip(),
            "id": oid,
            "producer": brand.get("producer") or vendor,
            "country": brand.get("country", ""),
            "count": "0",
            "price": f"{float(it['price']):.2f}".replace(".", ","),
            "barcode": it["barcode"].strip(),
        })
    rows.sort(key=lambda r: r["drug"].lower())
    return rows, skipped, feed_date


def to_csv_bytes(rows, encoding, delimiter):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDS, delimiter=delimiter,
                            quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode(encoding, errors="replace")


def upload_ftp(files):
    """files: список (имя на FTP, байты). Одно подключение на все файлы."""
    host, user, password = cfg("FTP_HOST"), cfg("FTP_USER"), cfg("FTP_PASS")
    if not (host and user and password):
        return "пропущено: не заданы FTP_HOST / FTP_USER / FTP_PASS"
    port = int(cfg("FTP_PORT", "21"))
    use_tls = cfg("FTP_TLS", "0") == "1"
    ftp = ftplib.FTP_TLS() if use_tls else ftplib.FTP()
    ftp.connect(host, port, timeout=60)
    ftp.login(user, password)
    if use_tls:
        ftp.prot_p()
    ftp.set_pasv(cfg("FTP_PASSIVE", "1") == "1")
    ftp_dir = cfg("FTP_DIR").strip("/")
    if ftp_dir:
        try:
            ftp.cwd(ftp_dir)
        except ftplib.error_perm:
            # Логин может сразу попадать в нужную папку
            if not ftp.pwd().rstrip("/").endswith("/" + ftp_dir):
                raise
    done = []
    for remote_name, data in files:
        # Файл перезаписывается сразу под своим именем: на FTP 103.by не остаётся лишних файлов.
        ftp.storbinary(f"STOR {remote_name}", io.BytesIO(data))
        try:
            size = ftp.size(remote_name)
        except ftplib.error_perm:
            size = "?"
        done.append(f"{remote_name} ({size} байт)")
    where = f"{host}/{cfg('FTP_DIR')}".rstrip("/")
    ftp.quit()
    return f"загружено на {where}: " + ", ".join(done)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yml", help="взять фид из локального файла вместо ссылки")
    ap.add_argument("--no-upload", action="store_true", help="не загружать на FTP")
    ap.add_argument("--out", help="папка для файлов (по умолчанию out/)")
    args = ap.parse_args()

    load_env(Path(os.environ.get("BS103_ENV", HERE / ".env")))

    points = load_points(Path(cfg("POINTS_FILE", str(HERE / "points.json"))))
    name_tpl = cfg("FILE_NAME", "beautyscale_{id}.csv")
    if len(points) > 1 and "{id}" not in name_tpl:
        sys.exit("FILE_NAME должен содержать {id}: точек несколько, у каждой свой файл")
    for pt in points:
        fn = name_tpl.format(id=pt["id"])
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,45}", fn):
            sys.exit(f"{fn}: только латиница, цифры, _ . -, не длиннее 45 символов (требование 103.by)")

    yml = Path(args.yml).read_bytes() if args.yml else fetch_yml(cfg("YML_URL"))
    brands = load_brands(Path(cfg("BRANDS_FILE", str(HERE / "brands.json"))))
    rows, skipped, feed_date = build_rows(
        yml, brands,
        apteka="",
        exclude_re=cfg("EXCLUDE_REGEX", r"^\s*сертификат"),
        only_in_stock=cfg("ONLY_IN_STOCK", "1") == "1",
        only_with_brand=cfg("ONLY_WITH_BRAND", "1") == "1",
        barcodes={**{r["id"].strip(): r["barcode"].strip() for r in load_extra_items(Path(cfg("EXTRA_ITEMS_FILE", str(HERE / "oos_items.csv"))))},
                  **load_barcodes(Path(cfg("BARCODES_FILE", str(HERE / "barcodes.csv"))))},
        volumes=load_volumes(Path(cfg("VOLUMES_FILE", str(HERE / "volumes.csv")))),
        excluded_ids=load_excluded_ids(Path(cfg("EXCLUDED_IDS_FILE", str(HERE / "excluded_ids.txt")))),
        extra_items=load_extra_items(Path(cfg("EXTRA_ITEMS_FILE", str(HERE / "oos_items.csv")))),
    )
    if not rows:
        sys.exit("В фиде нет товаров для выгрузки, файл не отправлен (защита от пустой выгрузки)")

    out_dir = Path(args.out) if args.out else HERE / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for pt in points:
        file_name = name_tpl.format(id=pt["id"])
        pt_rows = [dict(r, apteka=pt["apteka"]) for r in rows]
        data = to_csv_bytes(pt_rows, cfg("ENCODING", "utf-8-sig"), cfg("DELIMITER", ";"))
        remote_name = file_name
        if cfg("ZIP", "0") == "1":
            zbuf = io.BytesIO()
            with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(file_name, data)
            data, remote_name = zbuf.getvalue(), Path(file_name).with_suffix(".zip").name
        (out_dir / remote_name).write_bytes(data)
        files.append((remote_name, data))

    no_barcode = sum(1 for r in rows if not r["barcode"])
    no_country = sum(1 for r in rows if not r["country"])
    result = "пропущено: --no-upload" if args.no_upload else upload_ftp(files)
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} фид от {feed_date}: строк {len(rows)} "
          f"x точек {len(points)}, пропущено {skipped}, без штрихкода {no_barcode}, "
          f"без страны {no_country}; папка {out_dir}; FTP: {result}")


if __name__ == "__main__":
    main()
