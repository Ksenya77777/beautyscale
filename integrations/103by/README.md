# Выгрузка остатков beautyscale.by на 103.by (apteka.103.by)

Сделано 27.11.2026 (Claude, по просьбе Ksenya).

## Как устроено

1. Tilda: в проекте 7729007 включён YML-фид с постоянной ссылкой (Магазин → Синхронизации → YML):
   `https://beautyscale.by/tstore/yml/387dc8559a4b254f0e0c40dbfc18b4bd.yml`.
   В фиде только видимые товары в наличии: название, бренд, цена, остаток (`<count>`).
2. Сервер `ssh host` (kseniya-developer.ru), папка `/opt/beautyscale-103/`:
   `tilda_yml_to_103.py` каждый час (cron, 7-я минута, время сервера UTC) скачивает фид,
   собирает CSV по требованиям 103.by и загружает его на их FTP.
   Журнал: `/opt/beautyscale-103/run.log`, последний файл: `/opt/beautyscale-103/out/`.
3. Настройки и доступы: `/opt/beautyscale-103/.env` (права 600, в git не хранится),
   образец `config.example.env`. Производитель и страна по брендам: `brands.json`.

## Формат файла

`beautyscale_minsk.csv`, UTF-8, разделитель `;`, цена с запятой. Поля по требованиям 103.by:
`apteka` (Beautyscale, г. Минск, ул. Киселёва, 67), `drug` (название), `id` (UID товара в Tilda),
`producer`, `country`, `count`, `price`, `barcode`. Выгружаются только товары с брендом: услуги, обучение и подарочные сертификаты не попадают.
Пустой фид не отправляется (защита от обнуления ассортимента на 103.by).

## Что нужно, чтобы заработало

- FTP от 103.by: вписать `FTP_HOST`, `FTP_USER`, `FTP_PASS` (и `FTP_DIR`, если дадут папку) в
  `/opt/beautyscale-103/.env`. Следующий запуск по cron сам загрузит файл.
- Штрихкоды: в Tilda их нет. Добавить в карточки характеристику «Штрихкод»
  (скрипт читает `<barcode>` и параметр «Штрихкод» из фида) или положить на сервер `barcodes.csv` (колонки `id;barcode`, id = UID товара в Tilda, как в колонке `id` файла).
- Страна производства: заполнить в `brands.json` по каждому бренду (данные клиента).

## Проверка вручную

```bash
ssh host 'cd /opt/beautyscale-103 && python3 -I tilda_yml_to_103.py && tail -3 run.log'
```

Локально без загрузки: `python3 -I tilda_yml_to_103.py --no-upload` (на Mac с python.org
нужен `Install Certificates.command`, иначе ошибка SSL при скачивании фида).

## Отключить

`ssh host 'crontab -l | grep -v beautyscale-103 | crontab -'`; в Tilda выключить YML-синхронизацию.
