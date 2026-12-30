# Обмен по локальным файлам

В AI Marketing Kit 0.2.0 создайте новый инстанс: ./mkit init ../demo-marketing --authority enterprise. Из корня предприятия: ./ekit connect ../demo-marketing --mkit ../ai-marketing-kit/mkit. Маркетинговый CLI сам управляет подключённой работой. Один активный партнёр на инстанс. Локальные пути исключены из Git.

## Из предприятия в маркетинг

Образцы JSON вымышлены. Единый протокол и проверка полей: core/exchange.py. В properties элемента product задайте product_slug, description, price, currency, restrictions и decision. Необязательный max_cac означает утверждённый предел затрат на нового клиента в валюте продукта. В properties основного purpose задайте purpose, goals, restrictions и decision. Поля без префиксов, отдельная маркетинговая копия не нужна. decision содержит основание или ссылку на решение и проверяется человеком. Ревизия продукта берётся из реестра, ревизия бизнеса из номера снимка. Внутренние сведения и себестоимость в контекст не передаются.

~~~sh
./ekit export marketing --business --dry-run
./ekit export marketing --business
./ekit export marketing --product PRD-02 --dry-run
./ekit export marketing --product PRD-02
cd ../demo-marketing
./mkit import enterprise --review
./mkit import enterprise --accept P-ID "Имя владельца"
./mkit context
~~~

Владелец проверяет точность передачи каждого пакета, не утверждает заново стратегию. Вместо --product или --business можно указать путь к готовому JSON, если он полностью совпадает с проекцией. Проекции в enterprise-context не заменяют файлы business/ и products/. Для первичной настройки локального продукта при необходимости используйте обычный new-product с таким же slug. До первого импорта работает штатный контекст. После импорта локальные офферы, персоны, голос, ограничения и правила обещаний дополняют утверждённую часть. Внешние действия подчиняются локальной политике согласований.

## Из маркетинга в предприятие

Выберите проверенные агрегаты из отчёта за указанный период. clicks и leads означают клики и заявки, qualified_leads квалифицированные заявки, payments оплаты, new_customers впервые заплативших уникальных клиентов, spend_rub и revenue_rub расходы и выручку в рублях. Для стоимости привлечения делите расходы на новых клиентов, не на оплаты. При нуле знаменателя результат неизвестен. Не делайте выводов при менее 30 кликах или 5 заявках.

~~~sh
./mkit export evidence output/reports/evidence.json --dry-run
./mkit export evidence output/reports/evidence.json
./mkit export proposal output/proposals/change.json
cd ../demo-enterprise
./ekit import marketing --review
./ekit evidence P-ID KPRD-02 supports
~~~

Импорт складывает карточки в inbox/approvals. Повтор не создаёт копию. Устаревшие наблюдения остаются историческими, предложения с конфликтом требуют пересмотра. В evidence укажите конкретный ID пакета, утверждение этого продукта и выбранное после анализа направление supports либо contradicts. Полученная заявка требует review и решения владельца. Предложения об изменениях разбираются вручную. Историю передачи храните в integrations, иначе проверка происхождения пакетов не пройдёт.
