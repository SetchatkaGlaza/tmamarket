"""Демо-данные: мастера Вологодской области, объявления, случаи для модерации.

Все люди, ники и тексты вымышлены. Фото — в demo/photos (сгенерированы для демо).
photo «имя~dup» — то же фото, обрезанное и пересжатое: так выглядит «украденный» снимок.
"""

U = {  # id: (имя, фамилия, username, город, о себе)
    5000001: ("Мария", "Соколова", "maria_sok", "Вологда", ""),
    5000002: ("Анна", "Белова", "anna_knit", "Вологда", "Вяжу из мериноса и альпаки 12 лет"),
    5000003: ("Илья", "Петров", "ilya_wood", "Сокол", "Столярка, разделочные доски"),
    5000009: ("Ольга", "Кравцова", "olga_mod", "Вологда", ""),
    5000011: ("Екатерина", "Смирнова", "katya_clay", "Вологда", "Гончарная мастерская на Заречье"),
    5000012: ("Нина", "Кузнецова", "nina_lace", "Вологда", "Плету кружево с 1985 года"),
    5000013: ("Сергей", "Лебедев", "lebedev_wood", "Тотьма", "Береста и дерево"),
    5000014: ("Дарья", "Новикова", "dasha_candles", "Череповец", "Соевые свечи и мыло"),
    5000015: ("Полина", "Орлова", "polina_beads", "Вологда", "Украшения из полимерной глины"),
    5000016: ("Максим", "Ершов", "ershov_leather", "Череповец", "Кожа растительного дубления"),
    5000017: ("Татьяна", "Морозова", "tanya_felt", "Великий Устюг", "Валенки и валяные игрушки"),
    5000018: ("Ирина", "Зайцева", "irina_art", "Кириллов", "Акварель и флористика"),
    5000019: ("Ольга", "Мельникова", "tilda_olga", "Грязовец", ""),
    5000020: ("Светлана", "Гусева", "sveta_g", "Вологда", ""),
    5000021: ("Алёна", "Котова", "alena_kot", "Вологда", ""),
    5000022: ("Виктор", "Сухов", "vsukhov", "Череповец", ""),
    5000023: ("Ринат", "Галиев", "rinat_shop", "Вологда", ""),
    5000024: ("Юлия", "Федорова", "yulia_ceramic", "Сокол", ""),
    5000031: ("Елена", "Волкова", "e_volkova", "Вологда", ""),
    5000032: ("Андрей", "Козлов", None, "Вологда", ""),
    5000033: ("Ксения", "Белкина", "ks_belka", "Череповец", ""),
}

# status: active | sold | pending | rejected | hidden;  days — сколько дней назад подано
# promo: [(product, days_ago_paid)]; reports: [(user, reason, comment)]
L = [
    # --- Анна, проверенный мастер вязания
    dict(user=5000002, category="knit", title="Плед крупной вязки из мериноса, горчичный 130×170",
         description="Связала руками из толстой пряжи мериноса 100 %. Очень мягкий, не колется, держит тепло. "
                     "Размер 130×170 см, вес 2,4 кг. Стирка ручная при 30°, сушить горизонтально. "
                     "Могу связать в другом цвете и размере на заказ — срок 7–10 дней.",
         price=8900, availability="ready", delivery=["pickup", "post", "courier"], photos=["plaid_mustard"],
         status="active", days=12, views=318, promo=[("highlight", 3)]),
    dict(user=5000002, category="knit", title="Комплект шапка и шарф, серый меланж",
         description="Шапка бини и длинный шарф английской резинкой. Пряжа: 50 % альпака, 50 % мериносовая шерсть. "
                     "Обхват головы 54–58 см, шарф 180 см. Ручная работа, связано в некурящем доме.",
         price=3200, availability="ready", delivery=["pickup", "post"], photos=["knit_hat"],
         status="active", days=9, views=141),
    dict(user=5000002, category="knit", title="Шерстяные носки с северным узором",
         description="Тёплые носки с жаккардовым узором «олени», вязаные на спицах. Шерсть 75 %, полиамид 25 % — "
                     "долго не протираются. Размеры 36–45, укажите нужный в сообщении. На заказ — 3 дня.",
         price=1400, price_kind="from", availability="order", delivery=["pickup", "post"], photos=["knit_socks"],
         status="active", days=6, views=96),
    dict(user=5000002, category="knit", title="Льняные полотенца с вышивкой, набор из 3",
         description="Полотенца из вологодского льна 45×70 см с ручной вышивкой гладью: брусника, клюква, морошка. "
                     "Лён после стирки становится только мягче. Хороший подарок на новоселье.",
         price=2700, availability="ready", delivery=["pickup", "post", "courier"], photos=["linen_towels"],
         status="sold", days=20, views=205),
    # --- Екатерина, керамика
    dict(user=5000011, category="ceramics", title="Кружка с потёками глазури «Северное море», 350 мл",
         description="Каменная масса, обжиг 1240°. Глазурь морской волны с потёками, низ не покрыт — видна "
                     "фактура глины. Можно в посудомойку и микроволновку. Каждая кружка немного отличается — это ручная работа.",
         price=1600, availability="ready", delivery=["pickup", "post"], photos=["mug_teal"],
         status="active", days=14, views=264, promo=[("bump", 5)]),
    dict(user=5000011, category="ceramics", title="Набор тарелок ручной лепки, 4 шт.",
         description="Тарелки диаметром 22 см, пласт ручной раскатки, матовая молочная глазурь с крапом. "
                     "Подходят для ежедневного использования. Делаю на заказ в других цветах — 3 недели.",
         price=5600, availability="ready", delivery=["pickup", "courier"], photos=["plates"],
         status="active", days=4, views=88, promo=[("top", 1)]),
    dict(user=5000011, category="classes", title="Мастер-класс на гончарном круге для двоих",
         description="2 часа в мастерской: научимся центровать глину и вытянем по 2–3 изделия. Глазурование и обжиг "
                     "входят в стоимость, готовые изделия заберёте через 2 недели. Фартуки дадим. По выходным, запись заранее.",
         price=4500, availability="order", delivery=["pickup"], photos=["pottery_class"],
         status="active", days=10, views=190),
    # --- Нина, кружево
    dict(user=5000012, category="lace", title="Салфетка вологодское кружево, 40 см",
         description="Коклюшечное кружево, плетение из льняной нити №40. Узор «снежинки». Диаметр 40 см. "
                     "Плела три недели. Есть сертификат мастера народных промыслов.",
         price=7500, availability="ready", delivery=["pickup", "post"], photos=["lace_napkin"],
         status="active", days=18, views=402, promo=[("highlight", 8)]),
    dict(user=5000012, category="lace", title="Кружевной воротник на платье, белый",
         description="Съёмный воротник, коклюшечное кружево, хлопковая нить. Застёжка — атласная лента. "
                     "Подойдёт к однотонному платью или блузе. Ручная работа, на заказ 2–3 недели.",
         price=3900, availability="order", delivery=["pickup", "post"], photos=["lace_collar"],
         status="active", days=7, views=133),
    # --- Сергей, дерево и береста
    dict(user=5000013, category="toys", title="Деревянные зверята из берёзы, набор 4 шт.",
         description="Медведь, лиса, заяц и сова, вырезаны вручную из сухой берёзы. Покрыты льняным маслом и "
                     "пищевой краской — можно детям с 3 лет. Высота 7–9 см.",
         price=2400, availability="ready", delivery=["pickup", "post"], photos=["wood_toys"],
         status="active", days=11, views=176),
    dict(user=5000013, category="wood", title="Берестяной туес с резным узором, 1,5 л",
         description="Туес из бересты с деревянным дном и крышкой, ажурная резьба «вологодский узор». "
                     "Хранит крупы и чай, держит прохладу. Сделан в Тотьме.",
         price=3300, availability="ready", delivery=["pickup", "post"], photos=["birch_box"],
         status="active", days=15, views=221),
    dict(user=5000013, category="wood", title="Резные ложки из вишни и яблони",
         description="Ложки ручной резьбы, обработаны пищевым маслом с воском. Длина 18–22 см. Цена за штуку, "
                     "в наличии 6 разных — пришлю фото каждой.",
         price=900, availability="ready", delivery=["pickup", "post"], photos=["spoons"],
         status="active", days=3, views=57),
    # --- Дарья, свечи и мыло
    dict(user=5000014, category="candles", title="Соевые свечи с сухоцветами, 3 шт.",
         description="Свечи из соевого воска в янтарных банках 200 мл с деревянным фитилём, который потрескивает. "
                     "Ароматы: лаванда, эвкалипт, хвоя. Горят 40 часов каждая.",
         price=2100, availability="ready", delivery=["pickup", "post", "courier"], photos=["candles"],
         status="active", days=8, views=150, promo=[("bump", 2)]),
    dict(user=5000014, category="candles", title="Мыло ручной работы с травами и овсом",
         description="Варю холодным способом на оливковом и кокосовом масле. Календула, ромашка, овсяные хлопья. "
                     "Брусок 100 г, вызревал 6 недель. Без отдушек и красителей.",
         price=390, availability="ready", delivery=["pickup", "post"], photos=["soap"],
         status="active", days=5, views=84),
    # --- Полина, украшения
    dict(user=5000015, category="jewelry", title="Серьги «Брусника» из полимерной глины",
         description="Лёгкие серьги ручной лепки: ягоды брусники с листиками. Фурнитура — позолота, не темнеет. "
                     "Длина 4 см, вес пары 6 г. Упакую в подарочную коробочку.",
         price=1200, availability="ready", delivery=["pickup", "post"], photos=["earrings_berry"],
         status="active", days=13, views=233),
    # --- Максим, кожа
    dict(user=5000016, category="leather", title="Кошелёк из кожи растительного дубления",
         description="Бумажник на 6 карт и купюры, ручная седельная строчка вощёной нитью. Итальянская кожа, "
                     "со временем темнеет и становится только красивее. Могу сделать именное тиснение.",
         price=4200, availability="ready", delivery=["pickup", "post"], photos=["leather_wallet"],
         status="active", days=16, views=198),
    dict(user=5000016, category="leather", title="Сумка-тоут из кожи, коньяк",
         description="Вместительная сумка 38×32 см с внутренним карманом. Кожа 2 мм, ручки прошиты вручную. "
                     "Срок изготовления — 10 дней, можно выбрать цвет.",
         price=11900, availability="order", delivery=["pickup", "post", "courier"], photos=["leather_bag"],
         status="active", days=2, views=61, promo=[("bump", 0)]),
    # --- Татьяна, валяние
    dict(user=5000017, category="felt", title="Валенки с вышивкой, белые",
         description="Валенки ручной валки из овечьей шерсти, вышивка шерстяными нитками. Размеры 36–41. "
                     "Можно с подошвой для города — +900 ₽.",
         price=6800, price_kind="from", availability="order", delivery=["pickup", "post"], photos=["valenki"],
         status="active", days=19, views=287),
    dict(user=5000017, category="felt", title="Валяная лиса, интерьерная игрушка",
         description="Лисичка в технике сухого валяния, высота 15 см, каркас внутри — можно менять позу. "
                     "Шерсть мериноса. Не для детей до 3 лет.",
         price=2900, availability="ready", delivery=["pickup", "post"], photos=["felt_fox"],
         status="active", days=6, views=102),
    # --- Ирина, декор
    dict(user=5000018, category="decor", title="Акварель «Кирилло-Белозерский монастырь», А3",
         description="Оригинал, бумага Arches 300 г, оформлен в паспарту. Писала с натуры летом. "
                     "Подпись на обороте, могу оформить в раму — по договорённости.",
         price=6500, availability="ready", delivery=["pickup", "post"], photos=["watercolor"],
         status="active", days=17, views=145),
    dict(user=5000018, category="decor", title="Венок из сухоцветов на дверь",
         description="Диаметр 35 см, лагурус, лаванда, хлопок и эвкалипт на основе из лозы. Простоит несколько лет, "
                     "если не держать на солнце.",
         price=2600, availability="ready", delivery=["pickup", "courier"], photos=["wreath"],
         status="active", days=1, views=23),
    # --- Ольга Мельникова: жалобы на «Тильду»
    dict(user=5000019, category="toys", title="Кукла Тильда «Зайка в платье»",
         description="Текстильная кукла Тильда, рост 40 см, шила сама. Платье и шарф снимаются. Оплата — "
                     "полная предоплата на карту, отправлю в течение недели.",
         price=2300, availability="ready", delivery=["post"], photos=["tilda"],
         status="hidden", days=9, views=164,
         reports=[(5000031, "stolen_photo", "Фото с чужой страницы, видела у другой мастерицы"),
                  (5000032, "fraud", "Взяла предоплату и пропала"),
                  (5000033, "fraud", "")]),
    # --- история: отклонённое
    dict(user=5000022, category="jewelry", title="Браслеты оптом, 50 штук",
         description="Браслеты из бусин, партия 50 штук, отличное качество, привезены из Китая.",
         price=2500, availability="ready", delivery=["post"], photos=["bracelets"],
         status="rejected", days=10, views=0, reject="not_handmade"),

    # ================= очередь модерации =================
    # чистое, но новый автор
    dict(user=5000003, category="wood", title="Разделочная доска из дуба с желобком",
         description="Цельный дуб, 40×25×3 см, желобок для сока по краю. Пропитана пищевым минеральным маслом "
                     "и воском. Сделал сам в своей мастерской в Соколе, могу сделать под ваш размер.",
         price=3500, availability="ready", delivery=["pickup", "post"], photos=["cutting_board"],
         status="pending", days=0.05),
    # чужое фото (плед Анны, обрезан и пересжат)
    dict(user=5000020, category="knit", title="Плед вязаный, ручная работа, горчица",
         description="Продаю плед крупной вязки, ручная работа, мериносовая пряжа. Размер 130×170. "
                     "Отправлю почтой в любой город.",
         price=3900, availability="ready", delivery=["post"], photos=["plaid_mustard~dup"],
         status="pending", days=0.12),
    # контакты в тексте
    dict(user=5000021, category="jewelry", title="Брошь из бисера «Снегирь»",
         description="Вышитая брошь, бисер чешский, основа фетр, застёжка-булавка. Размер 6 см. "
                     "Подробнее пишите в вотсап 8 921 734-55-02, отвечу быстрее.",
         price=1500, availability="ready", delivery=["pickup", "post"], photos=["brooch"],
         status="pending", days=0.3),
    # бренд и «реплика»
    dict(user=5000022, category="leather", title="Кошелёк Louis Vuitton, реплика люкс",
         description="Кошелёк реплика люкс качества, натуральная кожа, полный комплект с коробкой. "
                     "Отличный подарок. Только предоплата 100%.",
         price=3500, availability="ready", delivery=["post"], photos=["lux_wallet"],
         status="pending", days=0.4),
    # оптовая перепродажа
    dict(user=5000023, category="candles", title="Свечи ароматические оптом из Китая",
         description="Свечи в стеклянных стаканах, 20 ароматов, оптом от 30 штук. Фабричное качество, "
                     "в наличии много, есть сертификаты.",
         price=150, availability="ready", delivery=["post", "courier"], photos=["candles_bulk"],
         status="pending", days=0.6),
    # не та категория
    dict(user=5000024, category="toys", title="Керамическая ваза ручной работы, 30 см",
         description="Высокая ваза из шамотной глины, вытянута на гончарном круге, покрыта матовой глазурью "
                     "песочного цвета. Для сухоцветов и живых цветов — внутри глазурь, воду держит.",
         price=4800, availability="ready", delivery=["pickup", "post"], photos=["vase"],
         status="pending", days=0.9),
]

FAVORITES = {5000001: ["Салфетка вологодское кружево", "Кружка с потёками", "Валяная лиса"]}
SUBSCRIPTIONS = [dict(user=5000001, category="ceramics", price_max=6000), dict(user=5000001, query="кружево")]
REFUNDED = "Сумка-тоут"  # один платёж вернули — видно в разделе «Платежи»
