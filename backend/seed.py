"""Наполняет базу демонстрационными данными и генерирует аватары и фото велосипедов.

Фотографии постов лежат в seed_media/posts (Wikimedia Commons, см. seed_media/CREDITS.md).
Запуск: python seed.py [--force]
Пароль всех демо-пользователей: TestPassword123
"""
import argparse
import asyncio
import hashlib
import os
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from argon2 import PasswordHasher
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import delete, select

from auth.models import UserModel, UserRole
from community.models import (
    Bike,
    Comment,
    CommentReaction,
    Post,
    PostLike,
    PostPhoto,
)
from config import Config
from shared import new_session_maker

PASSWORD = "TestPassword123"
SEED_MEDIA = Path(__file__).resolve().parent / "seed_media"
AVATAR_FONT = SEED_MEDIA / "fonts" / "DejaVuSans-Bold.ttf"
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", str(Path(__file__).resolve().parent.parent / "uploads")))
RNG = random.Random(42)

USERS = [
    ("Алиса", "alice@example.com", "Самара", "MTB", ["маршруты", "ремонт"],
     "Катаюсь по лесам и оврагам Самарской Луки, люблю длинные грунтовые петли.", UserRole.USER),
    ("Борис", "bob@example.com", "Москва", "шоссе", ["скорость", "тренировки"],
     "Шоссейник по выходным, собираю маршруты по Подмосковью и слежу за каденсом.", UserRole.USER),
    ("Карина", "carol@example.com", "Казань", "BMX", ["трюки", "парк"],
     "Тренируюсь в парке, учусь новым трюкам и снимаю прогресс на видео.", UserRole.USER),
    ("Дмитрий", "dave@example.com", "Новосибирск", "гравий", ["путешествия", "снаряжение"],
     "Гоняю гравийные бреветы, ночую в палатках и собираю лёгкий bikepacking-сетап.", UserRole.USER),
    ("Елена", "eve@example.com", "Екатеринбург", "MTB", ["лес", "грязь"],
     "Люблю грязевые трассы и техничные спуски, не боюсь разбитых лесных дорог.", UserRole.USER),
    ("Фёдор", "frank@example.com", "Санкт-Петербург", "шоссе", ["комьютинг", "погода"],
     "Езжу на работу круглый год и знаю все питерские ветра и дожди.", UserRole.USER),
    ("Мария", "moderator@example.com", "Москва", "шоссе", ["сообщество", "порядок"],
     "Помогаю сообществу: слежу за порядком в обсуждениях и отвечаю на жалобы.", UserRole.MODERATOR),
    ("Артём", "admin@example.com", "Казань", "BMX", ["сообщество", "развитие"],
     "Организатор клуба и администратор форума. Пишите идеи по развитию!", UserRole.ADMIN),
]

# title, text, category, place (lat, lon, name) | None, photo files from seed_media/posts
POSTS = [
    ("Рассветная петля вокруг озера",
     "Стартовали в 5:30, пока туман ещё лежал на воде. Круг получился 42 км: сначала ровный асфальт, "
     "потом грунтовка вдоль камышей и небольшой подъём к смотровой площадке. На спусках скользко от росы, "
     "зато виды на рассвете стоят любой ранней побудки.",
     "route", (53.1959, 50.1002, "Самарская Лука"), ["01_lake_pier.jpg", "01_lake_sunset.jpg"]),
    ("Тихий привод: чистим и смазываем цепь",
     "После дождливых выходных цепь начала скрипеть. Снял её, промыл в уайт-спирите, просушил и смазал "
     "каждое звено по капле, вытер лишнее. Привод стал практически бесшумным, переключения — чёткими.",
     "maintenance", None, ["02_chain.jpg"]),
    ("Переход на бескамерку: первые впечатления",
     "Поставил покрышки 2.35 и герметик, отказался от камер. Монтаж занял больше времени, чем ожидал, "
     "зато давление теперь можно держать ниже: на корнях и мелких камнях велосипед идёт заметно мягче "
     "и увереннее. За неделю проколов не было.",
     "upgrade", None, ["03_tires_new.jpg", "03_tire_tread.jpg"]),
    ("Bunny hop: разбор ошибок",
     "Долго не получалось оторвать заднее колесо. Помогло упражнение: сначала учимся поднимать переднее "
     "колесо, затем резко переносим вес вперёд и подтягиваем ноги. Записал тренировку на видео — "
     "со стороны сразу видно, что не хватало не силы, а тайминга.",
     "tricks", (55.7961, 49.1064, "Казанский велопарк"), ["04_bunny_hop.jpg"]),
    ("Гравийный бревет 120 км",
     "Проехали 120 км по смешанному покрытию: асфальт, гравий, пара бродов и грунтовые подъёмы. "
     "Средняя скорость вышла невысокой, но удовольствия — море. Обязательно берите с собой запас еды "
     "и проверяйте герметичность сумок перед стартом.",
     "route", (55.0084, 82.9357, "Новосибирское водохранилище"),
     ["05_bikepacking_packed.jpg", "05_bikepacking_bike.jpg", "05_gravel_road.jpg"]),
    ("Переборка каретки своими руками",
     "Хруст при педалировании оказался старым подшипником. Выпрессовал чашки, промыл, заменил подшипники "
     "и собрал с правильной смазкой. Из инструментов понадобились съёмник каретки и динамометрический ключ. "
     "Всё заняло около часа.",
     "maintenance", None, ["06_bottom_bracket.jpg"]),
    ("Установка гидравлических тормозов",
     "Заменил механические дисковые тормоза на гидравлику. Пришлось укоротить гидролинии и прокачать "
     "систему. Разница чувствуется сразу: модуляция лучше, усилие на ручке меньше, руки меньше устают "
     "на длинных спусках.",
     "upgrade", None, ["07_disc_brake.jpg", "07_disc_brake_caliper.jpg"]),
    ("Manual на 20 метров: план тренировок",
     "Разбил обучение на три недели: первая — баланс на заднем колесе, вторая — стабильные 5–7 метров, "
     "третья — работа над скоростью. Главное — тренироваться на ровной площадке и всегда держать "
     "палец на заднем тормозе. Прогресс есть!",
     "tricks", None, ["08_manual_street.jpg", "08_manual_mountains.jpg"]),
    ("Ночная покатушка по набережной",
     "Проехали 30 км вдоль воды с фонарями и светоотражателями. Город ночью выглядит совсем иначе, "
     "а прохладный воздух бодрит лучше кофе. Не забывайте про задний красный маячок и запас батареек.",
     "route", (59.9343, 30.3351, "Набережная Фонтанки"), ["09_night_ride.jpg", "09_night_city.jpg"]),
    ("Зимняя консервация велосипеда",
     "После сезона тщательно вымыл раму, просушил и обработал болты и подседельный штырь. Снял цепь, "
     "убрал её в масло, колёса повесил разгруженными. Весной велосипед будет готов к первому выезду "
     "без лишних сюрпризов.",
     "maintenance", None, ["10_bike_maintenance.jpg"]),
    ("Новые колёса: соберём или купим?",
     "Сравнил стоимость сборки на втулках и ободах с готовым вилсетом. Для города выбрал прочные "
     "двойные обода и втулки на промышленных подшипниках. Сборка заняла вечер, зато спицы и натяжение "
     "теперь точно под мои задачи.",
     "upgrade", None, ["11_wheel_hub.jpg", "11_wheel_bike.jpg"]),
    ("Трюки на дёрте: учимся прыгать уверенно",
     "Начал с небольших трамплинов и постепенно увеличивал скорость. Ключевое — уверенно стоять "
     "на педалях и смотреть на приземление, а не под переднее колесо. Защита шлема и наколенников "
     "обязательна, даже когда всё кажется простым.",
     "tricks", None, ["12_dirt_jump.jpg"]),
    ("Лесные синглтреки после дождя",
     "Лесная петля 18 км после ночного дождя: сырые корни, грязь и запах хвои. Резина с крупным "
     "протектором справилась отлично, но пару раз пришлось спешиться на мокрых мостках. Берите "
     "сменную одежду и не гоните на слепых поворотах.",
     "route", (56.8389, 60.6057, "Каменные палатки"), ["13_forest_trail.jpg", "13_muddy_trail.jpg"]),
    ("Настройка переключателей за 15 минут",
     "Если передачи стали перескакивать, не спешите менять трос. Сначала проверьте натяжение, "
     "предельные винты и ровность петуха. Небольшая подстройка натяжителя троса вернула чёткое "
     "переключение по всей кассете.",
     "maintenance", None, ["14_derailleur.jpg"]),
    ("Седло и посадка: ищем комфорт на длинных дистанциях",
     "Попробовал три разных седла и наклон руля. Оказалось, что дело было не только в форме седла, "
     "но и в высоте и небольшом сдвиге назад. После подбора высоты на 200 км перестала болеть спина "
     "и онемение прошло.",
     "upgrade", None, ["15_saddle.jpg"]),
    ("Комьютинг зимой: шипы против фэта",
     "Сравнил поездки на шоссейнике с шипованной резиной и на фэтбайке. Шипы выигрывают на укатанном "
     "льду, фэт — на снежной каше и рыхлом насте. Для города выбрал первый вариант: легче заносить "
     "домой и проще хранить.",
     "route", (59.9343, 30.3351, "Петербург"), ["16_winter_commute.jpg"]),
]

BIKES = [
    ("Trek", "Marlin 7", 2023),
    ("Giant", "Escape 3", 2022),
    ("Specialized", "Rockhopper", 2024),
    ("Cannondale", "Trail 8", 2021),
    ("Scott", "Aspect 940", 2022),
    ("Merida", "Big Nine 300", 2023),
    ("GT", "Avalanche", 2020),
    ("Author", "Raptor", 2024),
    ("Stels", "Navigator 700", 2021),
    ("Forward", "Apache", 2022),
    ("Cube", "Aim Race", 2023),
    ("Kona", "Rove DL", 2024),
]

# Комментарии к каждому посту: (корневой комментарий, варианты ответов).
# Порядок соответствует POSTS; для каждого поста выбираются 2–3 ветки.
POST_THREADS = [
    [
        ("Красивые фото, особенно туман над водой. Во сколько реально выехали из города?",
         ["Стартовали в 5:30, к озеру подъехали уже на рассвете.",
          "Главное — не проспать: на рассвете там безлюдно и прохладно."]),
        ("А на какой резине ехали? После росы на грунтовке скользко.",
         ["Ехали на средней резине, на спусках специально сбрасывали скорость.",
          "Да, на росе лучше не рисковать и держать дистанцию."]),
        ("42 км с набором высоты — серьёзный круг для раннего утра. Сколько заняло по времени?",
         ["Около трёх с половиной часов с остановками на фото.",
          "Можно и быстрее, но мы никуда не спешили."]),
    ],
    [
        ("Тоже мучаюсь со скрипом после дождя. Уайт-спирит не сушит цепь?",
         ["Нет, если после промывки хорошо просушить и смазать каждое звено.",
          "Я после уайт-спирита ещё протираю цепь насухо тряпкой."]),
        ("А какую смазку используете — масло или воск?",
         ["В этот раз обычное масло для цепи, но на лето хочу попробовать воск.",
          "Воск тише, но обновлять его приходится чаще."]),
        ("Сколько примерно ушло смазки на одну цепь?",
         ["Буквально несколько капель на звено, главное — не переливать.",
          "Лишнее обязательно вытирать, иначе пыль липнет."]),
    ],
    [
        ("Тоже думаю переходить на бескамерку. Герметик сильно пачкает при монтаже?",
         ["Пачкает, но если работать в перчатках и не спешить, всё нормально.",
          "Главное — сразу вытереть обод и покрышку, потом отмывать сложнее."]),
        ("Какое давление в итоге поставили на 2.35?",
         ["Около 1.8 бар, на корнях иногда чуть ниже.",
          "Для моего веса 1.8 — прямо в точку."]),
        ("А если прокол всё же случится вдали от дома, чем заклеивать?",
         ["Вожу с собой жгутики и запасную камеру на всякий случай.",
          "Жгутики реально спасают, но навык надо потренировать заранее."]),
    ],
    [
        ("У меня тоже не получается оторвать заднее колесо. Главное — резко переносить вес вперёд?",
         ["Да, но сначала нужно научиться уверенно поднимать переднее.",
          "И не забывай подтягивать ноги — одной руки не хватает."]),
        ("Сколько времени ушло на первые стабильные прыжки?",
         ["Где-то месяц регулярных тренировок по 20 минут.",
          "У меня похоже, но без видео со стороны прогресс шёл медленнее."]),
        ("На каком велосипеде отрабатывали — BMX или MTB?",
         ["На MTB, поэтому важнее было поймать тайминг, а не силу.",
          "На BMX техника ставится быстрее, но принцип тот же."]),
    ],
    [
        ("120 км по смешанному покрытию — мощно! Сколько времени занял маршрут?",
         ["Около восьми часов с остановками на еду и перекус.",
          "Без спешки, главное было доехать и не убиться на броде."]),
        ("Что брали с собой из еды на такую дистанцию?",
         ["Батончики, орехи и пару бутербродов, плюс изотоник.",
          "Еды лучше брать с запасом, на гравии аппетит зверский."]),
        ("А броды глубокие? В обычных туфлях не пройти?",
         ["Один был почти по втулку, пришлось снимать обувь.",
          "В следующий раз возьму сменные носки, ноги промокли сразу."]),
    ],
    [
        ("Хруст при педалировании — это точно подшипник каретки? У меня похожий звук.",
         ["Не обязательно, но у меня после разборки всё подтвердилось.",
          "Сначала проверь педали и шатуны, чтобы зря не разбирать."]),
        ("Какой съёмник понадобился для чашек?",
         ["Обычный съёмник под квадрат и динамометрический ключ.",
          "Без правильного съёмника можно сорвать резьбу, так что лучше не экономить."]),
        ("Смазку какую использовали при сборке?",
         ["Водостойкую для подшипников и немного графитки на резьбу.",
          "Главное — не переборщить, иначе грязь налипнет."]),
    ],
    [
        ("После перехода на гидравлику тоже заметил разницу в модуляции. Как прокачивали?",
         ["По инструкции: шприц на ручке, шприц на калипере, пока не выйдут пузырьки.",
          "Прокачка заняла дольше, чем сама замена тормозов."]),
        ("Гидролинии пришлось укорачивать с обеих сторон?",
         ["Да, иначе петли получались огромные, пришлось обрезать и заново прокачивать.",
          "Зато теперь тросы не растягиваются и не рвутся."]),
        ("А на морозе гидравлика не подводит?",
         ["Зимой пока не проверял, но тормозная жидкость рассчитана на минус.",
          "Главное — не оставлять велосипед с выжатой ручкой на морозе."]),
    ],
    [
        ("Три недели — это реальный срок? У меня неделю не получается даже баланс поймать.",
         ["Баланс — самое сложное, у меня тоже ушла первая неделя.",
          "Неделя — это нормально, главное тренироваться регулярно."]),
        ("Задний тормоз реально держать под пальцем всё время?",
         ["Да, без него можно улететь назад, особенно на первых попытках.",
          "Лучше сразу привыкать к правильной постановке пальцев."]),
        ("На какой скорости пробовали manual?",
         ["На небольшой, главное было поймать баланс, а не разогнаться.",
          "Скорость помогает, но сначала лучше учиться на ровной площадке."]),
    ],
    [
        ("Ночью по набережной — атмосферно! Какой фонарь использовали?",
         ["Основной на руле и красный маячок сзади, плюс отражатели на спицах.",
          "Главное — не слепить встречных, поэтому режим ставили средний."]),
        ("А машин на набережной ночью много?",
         ["Почти нет, но на выездах к центру всё равно надо быть внимательным.",
          "Мы ехали неспешно и держались ближе к краю."]),
        ("30 км ночью — не холодно было?",
         ["Прохладно, но ветровка спасала, а на обратном пути даже согрелись.",
          "Ночью главное — не останавливаться надолго."]),
    ],
    [
        ("Тоже хочу законсервировать велосипед на зиму. Болты чем обрабатывали?",
         ["Прошёлся WD-40 и вытер лишнее, чтобы не собирать пыль.",
          "Ещё полезно проверить подседельный штырь, чтобы не прикипел."]),
        ("Цепь снимали полностью или оставляли на велосипеде?",
         ["Снял и убрал в масло, так она точно не заржавеет.",
          "Я оставляю на велосипеде, но смазываю после каждой зимней поездки."]),
        ("Колёса разгружать обязательно? У меня велосипед висит на крюке.",
         ["Да, так покрышки не деформируются за зиму.",
          "Если некуда повесить, хотя бы спусти давление."]),
    ],
    [
        ("Собирать самому интереснее, но где брать спицы нужной длины?",
         ["Я заказывал онлайн по расчёту калькулятора, всё подошло.",
          "Главное — правильно измерить ERD обода, иначе можно ошибиться."]),
        ("Втулки на промышленных подшипниках сильно лучше насыпных?",
         ["Для города разница заметна: меньше люфта и проще обслуживать.",
          "Если ездить круглый год, промышленные того стоят."]),
        ("Сколько времени заняла сборка первого колеса?",
         ["Первое колесо — около двух часов, второе уже быстрее.",
          "С натяжением спиц лучше не торопиться, потом проще подтянуть."]),
    ],
    [
        ("На дёрте главное — скорость или техника? У меня на маленьком трамплине колесо проваливается.",
         ["Скорость нужна, но главное — уверенно стоять на педалях.",
          "Попробуй начать с совсем маленького трамплина и смотреть на приземление."]),
        ("Защита кроме шлема какая нужна?",
         ["Наколенники и перчатки точно не лишние, особенно на первых прыжках.",
          "Я ещё и налокотники надеваю, когда пробую новый трамплин."]),
        ("Как перестать бояться отрываться от земли?",
         ["Начать с невысоких трамплинов и не спешить увеличивать скорость.",
          "Страх проходит после нескольких удачных приземлений."]),
    ],
    [
        ("После дождя там реально проехать на гравийнике или только MTB?",
         ["На гравийнике будет тяжело, особенно на мокрых корнях.",
          "Лучше MTB с широкой резиной, и то местами придётся спешиваться."]),
        ("Мокрые мостки — это самое опасное на маршруте?",
         ["Да, на них скользко даже в хорошей резине, лучше проходить пешком.",
          "Ещё корни под листьями коварные, их не видно."]),
        ("18 км после дождя — сколько по времени вышло?",
         ["Около двух с половиной часов, с учётом остановок и спешиваний.",
          "В сухую погоду этот же круг проезжается заметно быстрее."]),
    ],
    [
        ("У меня передачи перескакивают только на середине кассеты. Это натяжение троса?",
         ["Скорее всего да, попробуй немного подтянуть трос натяжителем.",
          "Ещё проверь ровность петуха, из-за него тоже может скакать."]),
        ("Предельные винты лучше крутить по пол-оборота?",
         ["Да, небольшими шагами и сразу проверять переключение.",
          "Главное — не сорвать винты, они довольно мягкие."]),
        ("А если цепь новая, всё равно нужна настройка?",
         ["Иногда да, особенно если кассета уже поношенная.",
          "Новая цепь может быстрее перескакивать на изношенных зубьях."]),
    ],
    [
        ("Тоже мучаюсь с онемением после 100 км. Помог сдвиг седла назад?",
         ["Да, плюс немного опустил нос седла, стало заметно легче.",
          "Ещё стоит проверить высоту седла, часто дело именно в ней."]),
        ("Сколько седел пришлось перепробовать, прежде чем нашли своё?",
         ["Три, и только третье подошло по форме.",
          "Лучше брать с примеркой или возможностью возврата."]),
        ("Наклон руля сильно влияет на посадку?",
         ["Да, буквально пара градусов меняет нагрузку на руки и спину.",
          "Я подбирал наклон уже после выбора седла."]),
    ],
    [
        ("Для города тоже склоняюсь к шипам. Какую резину ставили?",
         ["Шипованную 700x40, на укатанном льду держит уверенно.",
          "Главное — обкатать шипы первые километры по асфальту."]),
        ("А фэт на снежной каше реально выигрывает?",
         ["Да, на рыхлом снегу он идёт гораздо увереннее.",
          "Зато по льду и в горку на нём тяжелее."]),
        ("Зимой цепь и тросы не замерзают?",
         ["Замерзают, если после мокрой поездки не просушить и не смазать.",
          "Я после каждой зимней поездки протираю и капаю масло."]),
    ],
]

AVATAR_PALETTES = [
    ("#214fb4", "#4f8df7"), ("#1d6b8a", "#43b2c9"), ("#3a3f8f", "#7c82d9"),
    ("#1f5d4f", "#4aa58d"), ("#5b3a8f", "#a078d9"), ("#8a3a5b", "#d978a1"),
    ("#1c4a7a", "#4d95d1"), ("#4a4a4a", "#8f8f8f"),
]


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def lerp_color(first: tuple[int, int, int], second: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a + (b - a) * t) for a, b in zip(first, second))


def gradient_background(size: tuple[int, int], top: str, bottom: str) -> Image.Image:
    width, height = size
    image = Image.new("RGB", size, hex_to_rgb(top))
    draw = ImageDraw.Draw(image)
    start, end = hex_to_rgb(top), hex_to_rgb(bottom)
    for y in range(height):
        draw.line([(0, y), (width, y)], fill=lerp_color(start, end, y / max(1, height - 1)))
    return image


def seed_filename(kind: str, key: str) -> str:
    return hashlib.md5(f"seed:{kind}:{key}".encode()).hexdigest() + ".jpg"


def save_image(filename: str, image: Image.Image) -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    image.save(UPLOAD_DIR / filename, format="JPEG", quality=88, optimize=True)


def make_avatar(username: str, palette_index: int) -> str:
    top, bottom = AVATAR_PALETTES[palette_index % len(AVATAR_PALETTES)]
    size = 256
    image = gradient_background((size, size), top, bottom)
    draw = ImageDraw.Draw(image)
    draw.ellipse((36, 36, size - 36, size - 36), fill=lerp_color(hex_to_rgb(top), (255, 255, 255), 0.16))
    initials = username[:2].upper()
    font = ImageFont.truetype(str(AVATAR_FONT), 92)
    box = draw.textbbox((0, 0), initials, font=font)
    x = (size - (box[2] - box[0])) / 2 - box[0]
    y = (size - (box[3] - box[1])) / 2 - box[1]
    draw.text((x, y), initials, fill="white", font=font)
    filename = seed_filename("avatar", username)
    save_image(filename, image)
    return f"/media/{filename}"


def copy_seed_photo(source_name: str, key: str) -> str:
    source = SEED_MEDIA / "posts" / source_name
    if not source.is_file():
        raise FileNotFoundError(f"Нет фотографии seed: {source}")
    filename = seed_filename("photo", key)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, UPLOAD_DIR / filename)
    return filename


def make_bike_photo(key: str, palette_index: int) -> str:
    width, height = 640, 420
    # Светлый фон в цветах палитры сайта, чтобы карточки гаражa выглядели единообразно.
    accent = hex_to_rgb(AVATAR_PALETTES[(palette_index + 3) % len(AVATAR_PALETTES)][0])
    image = gradient_background((width, height), "#f2f6fc", "#dfe8f5")
    draw = ImageDraw.Draw(image)
    draw.ellipse((80, 320, 560, 380), fill=(207, 216, 232))
    wheel_r = 88
    rear_center = (190, 250)
    front_center = (450, 250)
    for cx, cy in (rear_center, front_center):
        draw.ellipse((cx - wheel_r, cy - wheel_r, cx + wheel_r, cy + wheel_r), outline=(32, 40, 56), width=10)
        draw.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=accent)
    draw.line([rear_center, (300, 250), (255, 150), (365, 150), front_center, (315, 250), rear_center],
              fill=accent, width=9, joint="curve")
    draw.line([(255, 150), (235, 110), (285, 110)], fill=(32, 40, 56), width=8, joint="curve")
    draw.line([(365, 150), (380, 118), (430, 118)], fill=(32, 40, 56), width=8, joint="curve")
    draw.line([(300, 250), (330, 300)], fill=(32, 40, 56), width=6)
    draw.ellipse((315, 296, 350, 308), fill=(32, 40, 56))
    filename = seed_filename("bike", key)
    save_image(filename, image)
    return filename


async def seed(force: bool = False) -> None:
    config = Config()
    maker = new_session_maker(config.postgres)
    hasher = PasswordHasher()
    password_hash = hasher.hash(PASSWORD)

    try:
        async with maker() as db:
            existing = await db.scalar(select(UserModel).limit(1))
            if existing and not force:
                print("Данные уже есть, сид пропущен. Используйте --force для пересоздания.")
                return
            if existing and force:
                for model in (CommentReaction, Comment, PostLike, PostPhoto, Bike, Post, UserModel):
                    await db.execute(delete(model))
                await db.commit()
                print("Старые данные удалены")

            now = datetime.now(timezone.utc)

            users: list[UserModel] = []
            for index, (username, email, city, discipline, interests, bio, role) in enumerate(USERS):
                user = UserModel(
                    username=username,
                    email=email,
                    password_hash=password_hash,
                    role=role,
                    avatar_url=make_avatar(username, index),
                    city=city,
                    discipline=discipline,
                    interests=interests,
                    bio=bio,
                    created_at=now - timedelta(days=40 - index * 3),
                )
                db.add(user)
                users.append(user)
            await db.flush()
            print(f"Создано пользователей: {len(users)}")

            posts: list[Post] = []
            photos_created = 0
            for index, (title, text, category, place, photo_files) in enumerate(POSTS):
                author = users[index % len(users)]
                latitude, longitude, place_name = place if place else (None, None, None)
                post = Post(
                    author_id=author.id,
                    title=title,
                    text=text,
                    category=category,
                    place_latitude=latitude,
                    place_longitude=longitude,
                    place_name=place_name,
                    created_at=now - timedelta(days=29 - index, hours=RNG.randint(0, 20),
                                               minutes=RNG.randint(0, 59)),
                )
                db.add(post)
                await db.flush()
                posts.append(post)
                for photo_index, source_name in enumerate(photo_files):
                    filename = copy_seed_photo(source_name, f"{index}:{photo_index}")
                    db.add(PostPhoto(post_id=post.id, filename=filename))
                    photos_created += 1
            await db.flush()
            print(f"Создано постов: {len(posts)}, фотографий постов: {photos_created}")

            likes_created = 0
            for post in posts:
                candidates = [user for user in users if user.id != post.author_id]
                for user in RNG.sample(candidates, RNG.randint(2, min(5, len(candidates)))):
                    db.add(PostLike(post_id=post.id, user_id=user.id))
                    likes_created += 1
            print(f"Создано лайков постов: {likes_created}")

            comments_created = reactions_created = pinned_created = 0
            for post_index, post in enumerate(posts):
                commentators = [user for user in users if user.id != post.author_id]
                threads = POST_THREADS[post_index]
                root_count = RNG.randint(2, len(threads))
                chosen_indices = sorted(RNG.sample(range(len(threads)), root_count))
                for root_index, thread_index in enumerate(chosen_indices):
                    root_text, reply_texts = threads[thread_index]
                    author = RNG.choice(commentators)
                    created_at = post.created_at + timedelta(
                        hours=RNG.randint(1, 72), minutes=RNG.randint(0, 59))
                    created_at = min(created_at, now - timedelta(minutes=5))
                    root = Comment(
                        post_id=post.id,
                        author_id=author.id,
                        text=root_text,
                        created_at=created_at,
                    )
                    db.add(root)
                    await db.flush()
                    if root_index == 0 and post_index % 3 == 1:
                        root.is_pinned = True
                        pinned_created += 1
                    comments_created += 1

                    for reply_text in reply_texts[:RNG.randint(1, len(reply_texts))]:
                        reply_author = RNG.choice([u for u in users if u.id != author.id])
                        reply = Comment(
                            post_id=post.id,
                            author_id=reply_author.id,
                            parent_id=root.id,
                            text=reply_text,
                            created_at=min(created_at + timedelta(minutes=RNG.randint(15, 300)),
                                           now - timedelta(minutes=1)),
                        )
                        db.add(reply)
                        await db.flush()
                        comments_created += 1
                        reactions_created += add_reactions(db, reply, users)

                    reactions_created += add_reactions(db, root, users)
            await db.flush()
            print(f"Создано комментариев: {comments_created} (закреплено: {pinned_created}), "
                  f"реакций: {reactions_created}")

            bikes_created = 0
            for user_index, user in enumerate(users):
                for bike_index in range(2):
                    brand, model, year = BIKES[(user_index * 2 + bike_index) % len(BIKES)]
                    photo = make_bike_photo(f"{user.username}:{bike_index}", user_index + bike_index)
                    db.add(Bike(owner_id=user.id, brand=brand, model=model, year=year, photo_filename=photo))
                    bikes_created += 1
            print(f"Создано велосипедов: {bikes_created}")

            await db.commit()
            print(f"Готово. Пароль всех пользователей: {PASSWORD}")
    finally:
        await maker.kw["bind"].dispose()


def add_reactions(db, comment: Comment, users: list[UserModel]) -> int:
    candidates = [user for user in users if user.id != comment.author_id]
    created = 0
    for user in RNG.sample(candidates, RNG.randint(0, min(3, len(candidates)))):
        reaction = RNG.choice(("like", "like", "like", "dislike"))
        db.add(CommentReaction(comment_id=comment.id, user_id=user.id, reaction=reaction))
        created += 1
    return created


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Удалить старые данные и создать заново")
    args = parser.parse_args()
    asyncio.run(seed(force=args.force))
