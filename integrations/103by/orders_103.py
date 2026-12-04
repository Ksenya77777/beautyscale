#!/usr/bin/env python3
"""Приём заказов beautyscale.by с 103.by по API (заготовка, 04.12.2026).

Раз в несколько минут (cron) скрипт обходит 7 точек 103.by, забирает их заказы и
присылает менеджеру каждый новый заказ (status = new) один раз. Менеджер подтверждает
или отклоняет заказ командой --set (позже кнопками в Telegram), статус уходит в 103.by,
и 103.by отправляет покупателю SMS.

Куда присылать заказы (Telegram или e-mail), решает клиент: пока заказы печатаются в
журнал (NOTIFY=stdout). Описание API: API.md.

Файлы рядом со скриптом:
  tokens.json   токены точек {"26838817": "<токен>", ...}, права 600, в git нет
  points.json   названия точек (тот же файл, что для выгрузки остатков)
  orders_state.json  какие заказы уже отправлены менеджеру

Запуск:
  python3 orders_103.py                         # забрать новые заказы и отправить менеджеру
  python3 orders_103.py --list                  # показать заказы всех точек за DAYS дней, ничего не отправляя
  python3 orders_103.py --set 180620-9872 accepted --note "Ждём вас завтра"
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://pharmacy-order.103.by/v1"
STATUSES = {"accepted": "подтверждён", "rejected": "отклонён",
            "purchased": "выкуплен", "not_purchased": "не выкуплен"}


def load_env(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def cfg(name, default=""):
    return os.environ.get(name, default)


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def api(method, path, token, params=None, body=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", "Content-Type": "application/json",
        "Cache-Control": "no-cache", "Authorization": f"Bearer {token}",
        "User-Agent": "beautyscale-103-orders/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"raw": raw[:500].decode("utf-8", "replace")}


def fetch_orders(token, since_ts):
    """Все заказы точки начиная с since_ts (unix), со всех страниц."""
    orders, page = [], 1
    while True:
        code, resp = api("GET", "/pharmacy/orders", token, {"timestamp": since_ts, "page": page})
        if code != 200:
            raise RuntimeError(f"HTTP {code}: {resp}")
        orders += resp.get("data", [])
        pg = resp.get("meta", {}).get("pagination", {})
        if page >= int(pg.get("total_pages") or 1):
            return orders
        page += 1


def fmt_order(o, point_name):
    u = o.get("user") or {}
    lines = [f"Заказ 103.by № {o.get('public_id')} ({point_name})",
             f"Создан: {o.get('date_create')}",
             f"Покупатель: {u.get('name') or '-'}, {u.get('phone') or '-'}"
             + (f", {u['email']}" if u.get("email") else "")]
    total = 0.0
    for it in (o.get("items") or {}).get("data", []):
        name = (it.get("feed") or {}).get("name") or it.get("name")
        qty, price = it.get("quantity") or 0, it.get("price") or 0
        total += float(qty) * float(price)
        lines.append(f"  - {str(name).strip(chr(34))}: {qty} шт. x {price} BYN")
    lines.append(f"Товары на сумму: {total:.2f} BYN")
    d = (o.get("delivery") or {}).get("data")
    if d:
        t = (d.get("type") or {}).get("data") or {}
        p = (d.get("paysystem") or {}).get("data") or {}
        a = (d.get("address") or {}).get("data") or {}
        addr = ", ".join(f"{k} {v}" for k, v in [("ул.", a.get("street")), ("д.", a.get("building")),
                         ("кв.", a.get("flat")), ("под.", a.get("porch")), ("эт.", a.get("floor"))] if v)
        lines.append(f"Доставка: {t.get('name') or '-'}"
                     + (f" ({t['price']} BYN)" if t.get("price") is not None else ""))
        if addr:
            lines.append(f"Адрес: {addr}")
        lines.append(f"Оплата: {p.get('name') or '-'}")
    if o.get("comment"):
        lines.append(f"Комментарий: {o['comment']}")
    lines.append(f"Подтвердить: --set {o.get('public_id')} accepted; отклонить: --set {o.get('public_id')} rejected")
    return "\n".join(lines)


def notify(text):
    """Куда отправлять, решает клиент. Пока только журнал."""
    mode = cfg("NOTIFY", "stdout")
    if mode == "stdout":
        print(text, flush=True)
        return
    raise SystemExit(f"NOTIFY={mode}: способ ещё не настроен")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="показать заказы, ничего не отправляя")
    ap.add_argument("--set", nargs=2, metavar=("PUBLIC_ID", "STATUS"), help="сменить статус заказа")
    ap.add_argument("--note", default="", help="комментарий к статусу (для --set)")
    args = ap.parse_args()

    load_env(Path(os.environ.get("BS103_ENV", HERE / ".env")))
    tokens = load_json(HERE / "tokens.json", {})
    if not tokens:
        sys.exit("Нет tokens.json с токенами точек 103.by")
    names = {p["id"]: p["apteka"] for p in load_json(HERE / "points.json", [])}
    state_path = HERE / "orders_state.json"
    state = load_json(state_path, {"sent": {}})
    days = int(cfg("ORDERS_DAYS", "7"))
    since = int(time.time()) - days * 86400
    now = f"{datetime.now():%Y-%m-%d %H:%M:%S}"

    if args.set:
        public_id, status = args.set
        if status not in STATUSES:
            sys.exit(f"Статус: один из {', '.join(STATUSES)}")
        point = state["sent"].get(public_id, {}).get("point")
        candidates = [point] if point in tokens else list(tokens)
        body = {"status": status}
        if args.note:
            body["status_note"] = args.note
        for pid in candidates:
            code, resp = api("PATCH", f"/pharmacy/orders/{public_id}", tokens[pid], body=body)
            if code in (200, 202):
                print(f"{now} заказ {public_id} ({names.get(pid, pid)}): {STATUSES[status]}, ответ {resp.get('data')}")
                state["sent"].setdefault(public_id, {"point": pid})["status"] = status
                save_json(state_path, state)
                return
        sys.exit(f"{now} заказ {public_id}: статус не изменён, последний ответ {code} {resp}")

    new_count, errors = 0, []
    for pid, token in tokens.items():
        try:
            orders = fetch_orders(token, since)
        except Exception as e:  # одна точка не должна ломать остальные
            errors.append(f"{pid}: {e}")
            continue
        for o in orders:
            oid = o.get("public_id")
            if args.list:
                print(f"{names.get(pid, pid)} | {oid} | {o.get('status')} | {o.get('date_create')}")
                continue
            if o.get("status") != "new" or oid in state["sent"]:
                continue
            notify(fmt_order(o, names.get(pid, pid)))
            state["sent"][oid] = {"point": pid, "at": now}
            new_count += 1
    if not args.list:
        save_json(state_path, state)
    print(f"{now} точек {len(tokens)}, новых заказов {new_count}"
          + (f", ошибки: {'; '.join(errors)}" if errors else ""), flush=True)


if __name__ == "__main__":
    main()
