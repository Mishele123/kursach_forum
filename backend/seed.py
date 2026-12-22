"""Наполняет базу демонстрационными данными и генерирует фотографии для них.

Запуск: python seed.py [--force]
Пароль всех демо-пользователей: TestPassword123
"""
import argparse
import asyncio
import hashlib
import os
import random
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
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", str(Path(__file__).resolve().parent.parent / "uploads")))
RNG = random.Random(42)

USERS = [
    ("alice", "alice@example.com", "Самара", "MTB", ["маршруты", "ремонт"],
     "Катаюсь по лесам и оврагам Самарской Луки, люблю длинные грунтовые петли.", UserRole.USER),
    ("bob", "bob@example.com", "Москва", "шоссе", ["скорость", "тренировки"],
     "Шоссейник по выходным, собираю маршруты по Подмосковью и слежу за каденсом.", UserRole.USER),
    ("carol", "carol@example.com", "Казань", "BMX", ["трюки", "парк"],
     "Тренируюсь в парке, учусь новым трюкам и снимаю прогресс на видео.", UserRole.USER),
    ("dave", "dave@example.com", "Новосибирск", "гравий", ["путешествия", "снаряжение"],
     "Гоняю гравийные бреветы, ночую в палатках и собираю лёгкий bikepacking-сетап.", UserRole.USER),
    ("eve", "eve@example.com", "Екатеринбург", "MTB", ["лес", "грязь"],
     "Люблю грязевые трассы и техничные спуски, не боюсь разбитых лесных дорог.", UserRole.USER),
    ("frank", "frank@example.com", "Санкт-Петербург", "шоссе", ["комьютинг", "погода"],
     "Езжу на работу круглый год и знаю все питерские ветра и дожди.", UserRole.USER),
    ("moderator", "moderator@example.com", "Москва", "шоссе", ["сообщество", "порядок"],
     "Помогаю сообществу: слежу за порядком в обсуждениях и отвечаю на жалобы.", UserRole.MODERATOR),
    ("admin", "admin@example.com", "Казань", "BMX", ["сообщество", "развитие"],
     "Организатор клуба и администратор форума. Пишите идеи по развитию!", UserRole.ADMIN),
]

# title, text, category, place (lat, lon, name) | None, number of photos
POSTS = [
    ("Рассветная петля вокруг озера",
     "Стартовали в 5:30, пока туман ещё лежал на воде. Круг получился 42 км: сначала ровный асфальт, "
     "потом грунтовка вдоль камышей и небольшой подъём к смотровой площадке. На спусках скользко от росы, "
     "зато виды на рассвете стоят любой ранней побудки.",
     "route", (53.1959, 50.1002, "Самарская Лука"), 2),
    ("Тихий привод: чистим и смазываем цепь",
     "После дождливых выходных цепь начала скрипеть. Снял её, промыл в уайт-спирите, просушил и смазал "
     "каждое звено по капле, вытер лишнее. Привод стал практически бесшумным, переключения — чёткими.",
     "maintenance", None, 1),
    ("Переход на бескамерку: первые впечатления",
     "Поставил покрышки 2.35 и герметик, отказался от камер. Монтаж занял больше времени, чем ожидал, "
     "зато давление теперь можно держать ниже: на корнях и мелких камнях велосипед идёт заметно мягче "
     "и увереннее. За неделю проколов не было.",
     "upgrade", None, 2),
    ("Bunny hop: разбор ошибок",
     "Долго не получалось оторвать заднее колесо. Помогло упражнение: сначала учимся поднимать переднее "
     "колесо, затем резко переносим вес вперёд и подтягиваем ноги. Записал тренировку на видео — "
     "со стороны сразу видно, что не хватало не силы, а тайминга.",
     "tricks", (55.7961, 49.1064, "Казанский велопарк"), 1),
    ("Гравийный бревет 120 км",
     "Проехали 120 км по смешанному покрытию: асфальт, гравий, пара бродов и грунтовые подъёмы. "
     "Средняя скорость вышла невысокой, но удовольствия — море. Обязательно берите с собой запас еды "
     "и проверяйте герметичность сумок перед стартом.",
     "route", (55.0084, 82.9357, "Новосибирское водохранилище"), 3),
    ("Переборка каретки своими руками",
     "Хруст при педалировании оказался старым подшипником. Выпрессовал чашки, промыл, заменил подшипники "
     "и собрал с правильной смазкой. Из инструментов понадобились съёмник каретки и динамометрический ключ. "
     "Всё заняло около часа.",
     "maintenance", None, 1),
    ("Установка гидравлических тормозов",
     "Заменил механические дисковые тормоза на гидравлику. Пришлось укоротить гидролинии и прокачать "
     "систему. Разница чувствуется сразу: модуляция лучше, усилие на ручке меньше, руки меньше устают "
     "на длинных спусках.",
     "upgrade", None, 2),
    ("Manual на 20 метров: план тренировок",
     "Разбил обучение на три недели: первая — баланс на заднем колесе, вторая — стабильные 5–7 метров, "
     "третья — работа над скоростью. Главное — тренироваться на ровной площадке и всегда держать "
     "палец на заднем тормозе. Прогресс есть!",
     "tricks", None, 0),
    ("Ночная покатушка по набережной",
     "Проехали 30 км вдоль воды с фонарями и светоотражателями. Город ночью выглядит совсем иначе, "
     "а прохладный воздух бодрит лучше кофе. Не забывайте про задний красный маячок и запас батареек.",
     "route", (59.9343, 30.3351, "Набережная Фонтанки"), 2),
    ("Зимняя консервация велосипеда",
     "После сезона тщательно вымыл раму, просушил и обработал болты и подседельный штырь. Снял цепь, "
     "убрал её в масло, колёса повесил разгруженными. Весной велосипед будет готов к первому выезду "
     "без лишних сюрпризов.",
     "maintenance", None, 1),
    ("Новые колёса: соберём или купим?",
     "Сравнил стоимость сборки на втулках и ободах с готовым вилсетом. Для города выбрал прочные "
     "двойные обода и втулки на промышленных подшипниках. Сборка заняла вечер, зато спицы и натяжение "
     "теперь точно под мои задачи.",
     "upgrade", None, 1),
    ("Трюки на дёрте: учимся прыгать уверенно",
     "Начал с небольших трамплинов и постепенно увеличивал скорость. Ключевое — уверенно стоять "
     "на педалях и смотреть на приземление, а не под переднее колесо. Защита шлема и наколенников "
     "обязательна, даже когда всё кажется простым.",
     "tricks", None, 1),
    ("Лесные синглтреки после дождя",
     "Лесная петля 18 км после ночного дождя: сырые корни, грязь и запах хвои. Резина с крупным "
     "протектором справилась отлично, но пару раз пришлось спешиться на мокрых мостках. Берите "
     "сменную одежду и не гоните на слепых поворотах.",
     "route", (56.8389, 60.6057, "Каменные палатки"), 2),
    ("Настройка переключателей за 15 минут",
     "Если передачи стали перескакивать, не спешите менять трос. Сначала проверьте натяжение, "
     "предельные винты и ровность петуха. Небольшая подстройка натяжителя троса вернула чёткое "
     "переключение по всей кассете.",
     "maintenance", None, 0),
    ("Седло и посадка: ищем комфорт на длинных дистанциях",
     "Попробовал три разных седла и наклон руля. Оказалось, что дело было не только в форме седла, "
     "но и в высоте и небольшом сдвиге назад. После подбора высоты на 200 км перестала болеть спина "
     "и онемение прошло.",
     "upgrade", None, 1),
    ("Комьютинг зимой: шипы против фэта",
     "Сравнил поездки на шоссейнике с шипованной резиной и на фэтбайке. Шипы выигрывают на укатанном "
     "льду, фэт — на снежной каше и рыхлом насте. Для города выбрал первый вариант: легче заносить "
     "домой и проще хранить.",
     "route", (59.9343, 30.3351, "Петербург"), 1),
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

COMMENTS = [
    "Отличный отчёт, спасибо! Обязательно повторю этот маршрут.",
    "Как раз искал подобный совет по настройке, очень помогло.",
    "Красивые места на фото, особенно понравился вид у воды.",
    "А какое давление в покрышках ставили?",
    "Проверял похожий вариант — на мокрых корнях действительно скользко.",
    "Спасибо за подробности, попробую на выходных.",
    "У меня была похожая проблема, помогла замена троса и настройка натяжителя.",
    "Забрал в закладки, пригодится для следующей поездки.",
    "Классный маршрут, хочу проехать его на гравийнике.",
    "Добавьте, пожалуйста, трек в следующий раз — хочется повторить.",
]

REPLIES = [
    "Спасибо! Давление держал около 1.8 бар, на грунте чуть ниже.",
    "Рад, что пригодилось! Расскажите потом, как прошло.",
    "Да, место действительно стоящее — лучше ехать на рассвете.",
    "Согласен, без нормального протектора там делать нечего.",
    "Попробуйте, главное — не спешить с темпом на первых километрах.",
    "Буду рад отчёту о результате!",
]

AVATAR_PALETTES = [
    ("#214fb4", "#4f8df7"), ("#1d6b8a", "#43b2c9"), ("#3a3f8f", "#7c82d9"),
    ("#1f5d4f", "#4aa58d"), ("#5b3a8f", "#a078d9"), ("#8a3a5b", "#d978a1"),
    ("#1c4a7a", "#4d95d1"), ("#4a4a4a", "#8f8f8f"),
]
PHOTO_PALETTES = [
    ("#7fb7e8", "#f7d9a0", "#3f7d5a", "#2f5f45", "#d8c3a5"),
    ("#f2a65a", "#fbe3b8", "#6b4f3a", "#4a3628", "#d9c2a6"),
    ("#8fc7d8", "#e8f1e5", "#4d7c6f", "#31574d", "#c9b79c"),
    ("#b8d4f0", "#f3e6c8", "#5b7fa3", "#3f5d7a", "#d8d0c0"),
    ("#f0b7c3", "#fde2d0", "#6d5b7c", "#4a3d57", "#d5c7b8"),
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
    font = ImageFont.load_default(size=92)
    box = draw.textbbox((0, 0), initials, font=font)
    x = (size - (box[2] - box[0])) / 2 - box[0]
    y = (size - (box[3] - box[1])) / 2 - box[1]
    draw.text((x, y), initials, fill="white", font=font)
    filename = seed_filename("avatar", username)
    save_image(filename, image)
    return f"/media/{filename}"


def make_photo(key: str, palette_index: int, variation: int) -> str:
    width, height = 800, 520
    sky_top, sky_bottom, hill, hill_dark, road = PHOTO_PALETTES[palette_index % len(PHOTO_PALETTES)]
    image = gradient_background((width, height), sky_top, sky_bottom)
    draw = ImageDraw.Draw(image)
    horizon = int(height * (0.58 + 0.04 * (variation % 3)))
    sun_x = int(width * (0.2 + 0.18 * (variation % 4)))
    sun_y = int(horizon * (0.35 + 0.1 * (variation % 2)))
    draw.ellipse((sun_x - 38, sun_y - 38, sun_x + 38, sun_y + 38), fill=lerp_color((255, 245, 210), hex_to_rgb(sky_bottom), 0.15))
    hill_color, dark_color = hex_to_rgb(hill), hex_to_rgb(hill_dark)
    draw.polygon([(0, horizon + 20), (int(width * 0.25), horizon - 70), (int(width * 0.52), horizon + 10),
                  (int(width * 0.78), horizon - 45), (width, horizon + 15), (width, height), (0, height)], fill=hill_color)
    draw.polygon([(0, horizon + 50), (int(width * 0.33), horizon - 15), (int(width * 0.6), horizon + 35),
                  (int(width * 0.85), horizon - 5), (width, horizon + 40), (width, height), (0, height)], fill=dark_color)
    road_color = hex_to_rgb(road)
    center = width // 2 + int((variation - 1) * 60)
    draw.polygon([(center - 22, horizon + 15), (center + 22, horizon + 15),
                  (center + 190, height), (center - 190, height)], fill=road_color)
    draw.line([(center, horizon + 20), (center, height)], fill=lerp_color(road_color, (255, 255, 255), 0.45), width=3)
    # Небольшой силуэт велосипедиста на дороге.
    rider_x, rider_y = center + 8, horizon + 78
    wheel_r = 14
    for offset in (-22, 22):
        draw.ellipse((rider_x + offset - wheel_r, rider_y - wheel_r,
                      rider_x + offset + wheel_r, rider_y + wheel_r), outline=(35, 40, 52), width=3)
    draw.line([(rider_x - 22, rider_y), (rider_x, rider_y - 22), (rider_x + 22, rider_y)], fill=(35, 40, 52), width=3)
    draw.line([(rider_x, rider_y - 22), (rider_x + 8, rider_y - 44)], fill=(35, 40, 52), width=3)
    draw.ellipse((rider_x + 1, rider_y - 60, rider_x + 15, rider_y - 46), fill=(35, 40, 52))
    filename = seed_filename("photo", key)
    save_image(filename, image)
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
            for index, (title, text, category, place, photo_count) in enumerate(POSTS):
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
                for photo_index in range(photo_count):
                    filename = make_photo(f"{index}:{photo_index}", index + photo_index, photo_index)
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
                root_count = RNG.randint(1, 3)
                for root_index in range(root_count):
                    author = RNG.choice(commentators)
                    created_at = post.created_at + timedelta(
                        hours=RNG.randint(1, 72), minutes=RNG.randint(0, 59))
                    created_at = min(created_at, now - timedelta(minutes=5))
                    root = Comment(
                        post_id=post.id,
                        author_id=author.id,
                        text=RNG.choice(COMMENTS),
                        created_at=created_at,
                    )
                    db.add(root)
                    await db.flush()
                    if root_index == 0 and post_index % 3 == 1:
                        root.is_pinned = True
                        pinned_created += 1
                    comments_created += 1

                    for reply_index in range(RNG.randint(0, 2)):
                        reply_author = RNG.choice([u for u in users if u.id != author.id])
                        reply = Comment(
                            post_id=post.id,
                            author_id=reply_author.id,
                            parent_id=root.id,
                            text=RNG.choice(REPLIES),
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
