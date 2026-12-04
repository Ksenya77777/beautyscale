# Баннеры для 103.by (04.12.2026)

Центральный баннер в листинге аптек на apteka.103.by. Требования 103.by: JPG/PNG/GIF до 300 КБ, desktop 1000 x 170 px, mobile 600 x 500 px.
Условия 103.by: название магазина на двух языках одним шрифтом («Beauty Scale» и «Бьюти Скэйл»), юр. наименование и УНП мелким шрифтом,
только слово «Доставка» (без «по Беларуси»), без «лечит» и «товары для здоровья»; юр. требования: https://info.103.by/legal_requirements

Файлы: `banner_103by_desktop_1000x170.png`, `banner_103by_mobile_600x500.png` (готовые), `banner_desktop.html`, `banner_mobile.html` (исходники), `logo.jpg` (логотип с сайта).

Пересборка после правки текста (из этой папки, Chrome должен быть установлен):

```bash
C="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
"$C" --headless=new --hide-scrollbars --force-device-scale-factor=1 --virtual-time-budget=8000 --window-size=1000,170 --screenshot=banner_103by_desktop_1000x170.png "file://$PWD/banner_desktop.html"
"$C" --headless=new --hide-scrollbars --force-device-scale-factor=1 --virtual-time-budget=8000 --window-size=600,500 --screenshot=banner_103by_mobile_600x500.png "file://$PWD/banner_mobile.html"
```
