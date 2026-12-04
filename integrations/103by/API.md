# API заказов 103.by: выжимка

Источник: https://pharmacy-order.103.by/api/private/ (вход по логину и паролю из чата 103.by, в git не хранить), прочитано 04.12.2026.
Плюс инструкция «Подключение к api инструкция 2026.docx» от 103.by.

## Доступ

- Базовый адрес: `https://pharmacy-order.103.by/v1`.
- Заголовки в каждом запросе: `Accept: application/json`, `Content-Type: application/json`, `Authorization: Bearer <токен точки>`.
- Токен свой у каждой из 7 точек (файл «Beauty Scale(tokens).xlsx» от 103.by: id точки, адрес, токен). Живёт 20 лет. Без токена ответ 401.
- Токены хранятся только на сервере в `/opt/beautyscale-103/tokens.json` (права 600), в git нет.

## Методы

| Метод | Запрос | Что делает |
|---|---|---|
| Список заказов | `GET /pharmacy/orders` | заказы точки; параметры `page`, `timestamp` (с какого момента, unix-время), `last_id` |
| Заказ подробно | `GET /pharmacy/orders/{public_id}` | один заказ |
| Изменение заказа | `PATCH /pharmacy/orders/{public_id}` | ставит статус; ответ 202 |

Статусы, которые ставит магазин: `accepted` (подтверждён), `rejected` (отклонён), `purchased` (выкуплен), `not_purchased` (не выкуплен).
При `accepted` и `rejected` 103.by отправляет покупателю SMS.
Необязательно: `status_note` (комментарий, например «В наличии только две единицы»), `timestamp_x` (`27.02.2018 10:00:00`), `items` (`sku_id`, `sold_price`, `sold_quantity`).

## Что приходит в заказе

- `public_id` (например `180620-9872`), `status` (`new` у нового), `comment`, `date_create`, `timestamp_x` (формат `18.06.2020 13:26:03`).
- `user`: `name`, `phone`, `email`.
- `items.data[]`: `sku_id` (id товара в каталоге 103.by, не наш), `name`, `producer`, `country`, `feed` (название, производитель и страна из нашего файла остатков), `price`, `quantity`.
- `delivery.data` (у заказов с доставкой): адрес (`street`, `building`, `flat`, `porch`, `floor`), способ (`type`: например `Курьером платно`, код `courier_paid`, цена 5,5), оплата (`paysystem`: например `Наличными`, код `cash`).
- Ответ постраничный: `meta.pagination` (`total_pages`, `current_page`, `links.next`).

Вывод: способ доставки и оплаты покупатель выбирает в форме 103.by, они приходят в заказе. Какие способы доступны и цены доставки, настраивает 103.by по данным магазина (вопрос 103.by и Елене).
