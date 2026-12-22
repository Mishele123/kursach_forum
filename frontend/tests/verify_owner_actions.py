"""Browser checks for owner actions B1-B7 against mocked API; no database writes.

Covers deleting a post gallery photo, editing/deleting own comments,
editing/deleting a garage bike and its photo, and deleting the profile avatar.
Run after `npm run build` from the frontend directory.
"""
import io
import json
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from verify_main_contract import SPA

CREATED = '2026-11-01T10:00:00Z'

image = io.BytesIO()
Image.new('RGB', (64, 64), (140, 180, 120)).save(image, 'PNG')
PNG = image.getvalue()


def make_post(post_id, author, title):
    return dict(
        id=post_id, title=title, text='История поездки', category='route', author=author,
        created_at=CREATED, photo_url='/media/photo-1.png',
        photos=[dict(id=post_id * 100 + 1, url='/media/photo-1.png'),
                dict(id=post_id * 100 + 2, url='/media/photo-2.png')],
        like_count=0, liked_by_me=False,
    )


def check(browser, base, width):
    user = dict(id=1, username='rider', avatar_url='/media/avatar.png', email='rider@example.com',
                city=None, discipline=None, interests=[], bio=None, created_at=CREATED)
    other = dict(id=2, username='friend', avatar_url=None, email='friend@example.com',
                 city=None, discipline=None, interests=[], bio=None, created_at=CREATED)
    post = make_post(1, user, 'Мой маршрут')
    other_post = make_post(2, other, 'Чужой маршрут')
    comments = [
        dict(id=11, post_id=1, author=user, text='Мой комментарий', created_at=CREATED),
        dict(id=12, post_id=1, author=other, text='Чужой комментарий', created_at=CREATED),
    ]
    bike = dict(id=5, brand='Trek', model='Marlin 6', year=2022, photo_url='/media/bike.png')
    state = dict(avatar_deletes=0, bike_updates=0, bike_deletes=0, bike_photo_deletes=0,
                 photo_deletes=0, comment_updates=0, comment_deletes=0, fail_edit=True)
    errors, failures = [], []
    context = browser.new_context(viewport=dict(width=width, height=950))
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))

    def api(route):
        req = route.request
        parsed = urlparse(req.url)
        path = parsed.path.removeprefix('/api')
        if parsed.path.startswith('/media/'):
            return route.fulfill(status=200, content_type='image/png', body=PNG)
        if not req.url.startswith(base + '/api/'):
            return route.continue_()
        cors = {'Access-Control-Allow-Origin': base, 'Access-Control-Allow-Credentials': 'true',
                'Access-Control-Allow-Headers': 'content-type', 'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE, OPTIONS'}

        def reply(data=None, status=200):
            route.fulfill(status=status, content_type='application/json',
                          body='' if status == 204 else json.dumps(data), headers=cors)

        if req.method == 'OPTIONS':
            return route.fulfill(status=204, headers=cors)
        status, result = 200, None
        try:
            if path == '/auth/me':
                result = user
            elif path == '/users/me/bikes' and req.method == 'GET':
                result = [dict(bike)] if state['bike_deletes'] == 0 else []
            elif path == '/users/me/bikes/5' and req.method == 'PUT':
                data = req.post_data_json
                assert set(data) == {'brand', 'model', 'year'}, data
                assert data['brand'] == data['brand'].strip() and data['model'] == data['model'].strip()
                state['bike_updates'] += 1
                bike.update(data)
                result = dict(bike)
            elif path == '/users/me/bikes/5/photo' and req.method == 'DELETE':
                state['bike_photo_deletes'] += 1
                bike['photo_url'] = None
                status = 204
            elif path == '/users/me/bikes/5' and req.method == 'DELETE':
                state['bike_deletes'] += 1
                status = 204
            elif path == '/users/me/avatar' and req.method == 'DELETE':
                state['avatar_deletes'] += 1
                user['avatar_url'] = None
                status = 204
            elif path == '/posts' and req.method == 'GET':
                result = dict(items=[dict(post), dict(other_post)], next_cursor=None)
            elif path == '/posts/1' and req.method == 'GET':
                result = dict(post)
            elif path == '/posts/2' and req.method == 'GET':
                result = dict(other_post)
            elif path.startswith('/posts/1/photos/') and req.method == 'DELETE':
                photo_id = int(path.split('/')[-1])
                state['photo_deletes'] += 1
                post['photos'] = [photo for photo in post['photos'] if photo['id'] != photo_id]
                post['photo_url'] = post['photos'][0]['url'] if post['photos'] else None
                result = dict(post)
            elif path == '/posts/1/comments' and req.method == 'GET':
                result = dict(items=[dict(comment) for comment in comments], next_cursor=None)
            elif path == '/posts/1/comments/11' and req.method == 'PUT':
                data = req.post_data_json
                assert set(data) == {'text'}, data
                assert data['text'] == data['text'].strip() and 1 <= len(data['text']) <= 3000
                if state['fail_edit']:
                    state['fail_edit'] = False
                    status, result = 503, dict(detail='Тестовая ошибка сохранения')
                else:
                    state['comment_updates'] += 1
                    comment = next(item for item in comments if item['id'] == 11)
                    comment['text'] = data['text']
                    result = dict(comment)
            elif path == '/posts/1/comments/11' and req.method == 'DELETE':
                state['comment_deletes'] += 1
                comments[:] = [item for item in comments if item['id'] != 11]
                status = 204
            else:
                raise AssertionError(f'Unexpected API request: {req.method} {path}')
        except Exception as error:
            failures.append(str(error))
            status, result = 500, dict(detail=str(error))
        reply(result, status)

    context.route('**/*', api)
    try:
        # B1 + B2/B4: feed gallery deletion, comments ownership.
        page.goto(base + '/feed')
        own_card = page.locator('.post-card').filter(has_text='Мой маршрут')
        other_card = page.locator('.post-card').filter(has_text='Чужой маршрут')
        expect(own_card.locator('.post-gallery img')).to_have_count(2)
        expect(other_card.locator('.post-gallery img')).to_have_count(2)

        own_card.get_by_role('button', name='Открыть фото 1 из 2', exact=True).click()
        dialog = page.get_by_role('dialog', name='Просмотр фотографий')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Удалить фото', exact=True).click()
        confirm = dialog.get_by_role('group', name='Подтверждение удаления фото')
        expect(confirm).to_contain_text('Удалить эту фотографию из публикации?')
        confirm.get_by_role('button', name='Удалить фото', exact=True).click()
        expect(dialog.get_by_text('1 / 1', exact=True)).to_be_visible()
        expect(dialog.get_by_role('group', name='Подтверждение удаления фото')).to_have_count(0)
        expect(own_card.locator('.post-gallery img')).to_have_count(1)
        expect(own_card.locator('.post-gallery img')).to_have_attribute('src', '/media/photo-2.png')
        dialog.get_by_role('button', name='Закрыть', exact=True).click()
        expect(dialog).not_to_be_visible()

        other_card.get_by_role('button', name='Открыть фото 1 из 2', exact=True).click()
        expect(dialog).to_be_visible()
        expect(dialog.get_by_role('button', name='Удалить фото', exact=True)).to_have_count(0)
        dialog.get_by_role('button', name='Закрыть', exact=True).click()
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')

        # B1 on the post page: remove the remaining photo and keep the gallery update.
        page.goto(base + '/post/1')
        expect(page.locator('.post-gallery img')).to_have_count(1)
        page.get_by_role('button', name='Открыть фото 1 из 1', exact=True).click()
        dialog = page.get_by_role('dialog', name='Просмотр фотографий')
        dialog.get_by_role('button', name='Удалить фото', exact=True).click()
        dialog.get_by_role('group', name='Подтверждение удаления фото').get_by_role('button', name='Удалить фото', exact=True).click()
        expect(dialog).not_to_be_visible()
        expect(page.locator('.post-gallery')).to_have_count(0)
        expect(page.get_by_role('heading', name='Добавить фотографии', exact=True)).to_be_visible()
        assert state['photo_deletes'] == 2

        # B2/B4: own comment edit with error/retry, then delete; someone else's comment has no controls.
        panel = page.locator('.comments-panel')
        comment_items = panel.locator('.comment-item')
        expect(comment_items).to_have_count(2)
        # Comments are ordered by id descending: foreign comment 12, own comment 11.
        expect(comment_items.nth(0)).to_contain_text('Чужой комментарий')
        expect(comment_items.nth(1)).to_contain_text('Мой комментарий')
        own_comment = comment_items.nth(1)
        other_comment = comment_items.nth(0)
        expect(own_comment.get_by_role('button', name='Редактировать', exact=True)).to_be_visible()
        expect(own_comment.get_by_role('button', name='Удалить', exact=True)).to_be_visible()
        expect(other_comment.get_by_role('button', name='Редактировать', exact=True)).to_have_count(0)
        expect(other_comment.get_by_role('button', name='Удалить', exact=True)).to_have_count(0)
        expect(panel.get_by_role('button', name='Удалить как модератор', exact=True)).to_have_count(0)

        own_comment.get_by_role('button', name='Редактировать', exact=True).click()
        edit = own_comment.locator('.comment-edit-form')
        textarea = own_comment.get_by_label('Редактировать комментарий', exact=True)
        expect(textarea).to_have_value('Мой комментарий')
        expect(textarea).to_have_attribute('maxlength', '3000')
        save = edit.get_by_role('button', name='Сохранить', exact=True)
        textarea.fill('   ')
        expect(save).to_be_disabled()
        edit.get_by_role('button', name='Отмена', exact=True).click()
        expect(own_comment.locator('.comment-edit-form')).to_have_count(0)

        own_comment.get_by_role('button', name='Редактировать', exact=True).click()
        textarea = own_comment.get_by_label('Редактировать комментарий', exact=True)
        textarea.fill('   Обновлённый комментарий   ')
        edit = own_comment.locator('.comment-edit-form')
        edit.get_by_role('button', name='Сохранить', exact=True).click()
        expect(edit.get_by_role('alert')).to_contain_text('Тестовая ошибка сохранения')
        expect(textarea).to_have_value('   Обновлённый комментарий   ')
        edit.get_by_role('button', name='Сохранить', exact=True).click()
        expect(panel.locator('.comment-edit-form')).to_have_count(0)
        expect(panel.locator('.comment-item').filter(has_text='Обновлённый комментарий')).to_have_count(1)
        expect(panel.get_by_role('status')).to_contain_text('Комментарий обновлён')
        assert state['comment_updates'] == 1

        updated_own = panel.locator('.comment-item').filter(has_text='Обновлённый комментарий')
        updated_own.get_by_role('button', name='Удалить', exact=True).click()
        moderation = page.get_by_role('dialog', name='Удалить комментарий?')
        expect(moderation).to_be_visible()
        moderation.get_by_role('button', name='Удалить', exact=True).click()
        expect(moderation).not_to_be_visible()
        expect(panel.locator('.comment-item')).to_have_count(1)
        expect(panel.locator('.comment-item').filter(has_text='Обновлённый комментарий')).to_have_count(0)
        expect(panel.get_by_role('status')).to_contain_text('Комментарий удалён')
        assert state['comment_deletes'] == 1
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')

        # B3/B6/B7: garage bike edit, photo removal and bike removal.
        page.goto(base + '/bikes')
        cards = page.locator('.garage-bike-card')
        expect(cards).to_have_count(1)
        card = cards.first
        expect(card.locator('img.bike-photo')).to_have_attribute('src', '/media/bike.png')
        card.get_by_role('button', name='Редактировать', exact=True).click()
        brand = card.get_by_label('Бренд', exact=True)
        model = card.get_by_label('Модель', exact=True)
        year = card.get_by_label('Год выпуска', exact=True)
        save_bike = card.get_by_role('button', name='Сохранить', exact=True)
        brand.fill('  Canyon  ')
        model.fill(' Grizl 7 ')
        year.fill('1700')
        save_bike.click()
        expect(card.locator('.garage-bike-edit')).to_be_visible()
        assert state['bike_updates'] == 0
        assert year.evaluate('el => !el.checkValidity()')
        year.fill('2024')
        save_bike.click()
        expect(card.locator('h2')).to_have_text('Canyon Grizl 7')
        expect(card).to_contain_text('2024')
        expect(card.get_by_role('status')).to_contain_text('Велосипед обновлён')
        assert state['bike_updates'] == 1

        card.get_by_role('button', name='Удалить фото', exact=True).click()
        photo_dialog = page.get_by_role('dialog', name='Удалить фотографию велосипеда?')
        expect(photo_dialog).to_be_visible()
        photo_dialog.get_by_role('button', name='Удалить фото', exact=True).click()
        expect(photo_dialog).not_to_be_visible()
        expect(card.locator('.bike-no-photo')).to_be_visible()
        expect(card.get_by_role('button', name='+ Добавить фото', exact=True)).to_be_visible()
        expect(card.get_by_role('status')).to_contain_text('Фото удалено')
        assert state['bike_photo_deletes'] == 1

        card.locator('.garage-bike-actions').get_by_role('button', name='Удалить', exact=True).click()
        bike_dialog = page.get_by_role('dialog', name='Удалить велосипед?')
        expect(bike_dialog).to_be_visible()
        bike_dialog.get_by_role('button', name='Удалить', exact=True).click()
        expect(bike_dialog).not_to_be_visible()
        expect(cards).to_have_count(0)
        expect(page.locator('.garage-page').get_by_role('heading', name='Всё начинается с велосипеда.', exact=True)).to_be_visible()
        assert state['bike_deletes'] == 1
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')

        # B5: avatar deletion with cancel and refresh.
        page.goto(base + '/profile/edit')
        avatar_panel = page.locator('#account-avatar')
        remove_avatar = avatar_panel.get_by_role('button', name='Удалить аватар', exact=True)
        expect(remove_avatar).to_be_visible()
        expect(avatar_panel.locator('.avatar-crop-preview img')).to_have_attribute('src', '/media/avatar.png')
        remove_avatar.click()
        avatar_dialog = page.get_by_role('dialog', name='Удалить аватар?')
        expect(avatar_dialog).to_be_visible()
        avatar_dialog.get_by_role('button', name='Отмена', exact=True).click()
        expect(avatar_dialog).not_to_be_visible()
        assert state['avatar_deletes'] == 0
        remove_avatar.click()
        avatar_dialog.get_by_role('button', name='Удалить аватар', exact=True).click()
        expect(avatar_dialog).not_to_be_visible()
        expect(avatar_panel.get_by_role('status')).to_contain_text('Аватар удалён')
        expect(avatar_panel.get_by_role('button', name='Удалить аватар', exact=True)).to_have_count(0)
        expect(avatar_panel.locator('.avatar-crop-preview img')).to_have_count(0)
        expect(avatar_panel.locator('.avatar-crop-preview')).to_contain_text('R')
        expect(page.locator('.velo-header .avatar img')).to_have_count(0)
        assert state['avatar_deletes'] == 1
        assert page.locator('.velo-header .avatar').inner_text().strip() == 'R'
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
        assert not failures, failures
        assert not errors, errors
        print(f'PASS {width}px: gallery photo, own comment edit/delete, bike edit/photo/delete, avatar delete')
    finally:
        context.close()


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SPA, directory=str(Path(__file__).resolve().parents[1] / 'dist')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='msedge', headless=True)
            for viewport_width in (1440, 390):
                check(browser, f'http://127.0.0.1:{server.server_port}', viewport_width)
            browser.close()
    finally:
        server.shutdown()
