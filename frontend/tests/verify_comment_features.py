"""Browser checks for comment reactions, replies and pinning by the post author.

Runs against mocked API responses (no database writes). Run after `npm run build`
from the frontend directory: .venv/bin/python tests/verify_comment_features.py
"""
import json
import re
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from verify_main_contract import SPA

CREATED = '2026-11-01T10:00:00Z'
REACTIONS = ('like', 'dislike')


def make_post(post_id, author, title):
    return dict(
        id=post_id, title=title, text='История поездки', category='route', author=author,
        created_at=CREATED, photo_url=None, photos=[], like_count=0, liked_by_me=False,
    )


def check(browser, base, width):
    rider = dict(id=1, username='rider', avatar_url=None, email='rider@example.com',
                 city=None, discipline=None, interests=[], bio=None, created_at=CREATED)
    friend = dict(id=2, username='friend', avatar_url=None, email='friend@example.com',
                  city=None, discipline=None, interests=[], bio=None, created_at=CREATED)
    post = make_post(1, dict(id=rider['id'], username=rider['username'], avatar_url=None), 'Мой маршрут')
    post_author = post['author']

    def make_comment(cid, author, text, parent_id=None):
        return dict(id=cid, post_id=1, parent_id=parent_id, author=author, text=text,
                    created_at=CREATED, is_pinned=False,
                    reactions={key: 0 for key in REACTIONS}, my_reactions=[], replies=[])

    comments = [
        make_comment(12, dict(id=friend['id'], username=friend['username'], avatar_url=None), 'Чужой комментарий'),
        make_comment(11, dict(id=rider['id'], username=rider['username'], avatar_url=None), 'Мой комментарий'),
    ]
    state = dict(auth=False, user=rider, pinned_id=None, next_id=20, fail_reaction=True)

    def find_comment(cid):
        for root in comments:
            if root['id'] == cid:
                return root, None
            for reply in root['replies']:
                if reply['id'] == cid:
                    return reply, root
        raise LookupError(cid)

    def serialize(comment, with_replies=False):
        data = dict(comment)
        data['reactions'] = dict(comment['reactions'])
        data['my_reactions'] = list(comment['my_reactions'])
        if with_replies:
            data['replies'] = [serialize(reply, True) for reply in comment['replies']]
        else:
            data['replies'] = []
        return data

    context = browser.new_context(viewport=dict(width=width, height=950))
    page = context.new_page()
    errors, failures = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def api(route):
        req = route.request
        parsed = urlparse(req.url)
        path = parsed.path.removeprefix('/api')
        if not req.url.startswith(base + '/api/'):
            return route.continue_()
        cors = {'Access-Control-Allow-Origin': base, 'Access-Control-Allow-Credentials': 'true',
                'Access-Control-Allow-Headers': 'content-type',
                'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE, OPTIONS'}

        def reply(data=None, status=200):
            route.fulfill(status=status, content_type='application/json',
                          body='' if status == 204 else json.dumps(data), headers=cors)

        if req.method == 'OPTIONS':
            return route.fulfill(status=204, headers=cors)
        status, result = 200, None
        try:
            if path == '/auth/me':
                if state['auth']:
                    result = state['user']
                else:
                    status, result = 401, dict(detail='Требуется вход')
            elif path == '/users/me/bikes' and req.method == 'GET':
                result = []
            elif path == '/posts/1' and req.method == 'GET':
                result = dict(post)
            elif path == '/posts/1/comments' and req.method == 'GET':
                pinned = next((c for c in comments if c['id'] == state['pinned_id']), None)
                roots = sorted((c for c in comments if c['id'] != state['pinned_id']),
                               key=lambda c: c['id'], reverse=True)
                result = dict(items=[serialize(c, True) for c in roots],
                              pinned=serialize(pinned, True) if pinned else None, next_cursor=None)
            elif path == '/posts/1/comments' and req.method == 'POST':
                data = req.post_data_json
                assert set(data) <= {'text', 'parent_id'}, data
                assert data['text'] == data['text'].strip() and 1 <= len(data['text']) <= 3000
                author = dict(id=state['user']['id'], username=state['user']['username'], avatar_url=None)
                parent_id = data.get('parent_id')
                if parent_id is not None:
                    parent, _ = find_comment(parent_id)
                    assert parent['parent_id'] is None
                    comment = make_comment(state['next_id'], author, data['text'], parent_id=parent['id'])
                    parent['replies'].append(comment)
                else:
                    comment = make_comment(state['next_id'], author, data['text'])
                    comments.append(comment)
                state['next_id'] += 1
                result, status = serialize(comment, True), 201
            elif re.fullmatch(r'/posts/1/comments/\d+/reactions/\w+', path) and req.method in ('PUT', 'DELETE'):
                _, _, _, _, raw_id, _, reaction = path.split('/')
                comment, _ = find_comment(int(raw_id))
                assert reaction in REACTIONS
                if req.method == 'PUT':
                    if state['fail_reaction']:
                        state['fail_reaction'] = False
                        status, result = 503, dict(detail='Тестовая ошибка реакции')
                    else:
                        if reaction not in comment['my_reactions']:
                            for old in list(comment['my_reactions']):
                                comment['my_reactions'].remove(old)
                                comment['reactions'][old] -= 1
                            comment['my_reactions'].append(reaction)
                            comment['my_reactions'].sort(key=REACTIONS.index)
                            comment['reactions'][reaction] += 1
                        result = dict(comment_id=comment['id'], reactions=dict(comment['reactions']),
                                      my_reactions=list(comment['my_reactions']))
                else:
                    if reaction in comment['my_reactions']:
                        comment['my_reactions'].remove(reaction)
                        comment['reactions'][reaction] -= 1
                    result = dict(comment_id=comment['id'], reactions=dict(comment['reactions']),
                                  my_reactions=list(comment['my_reactions']))
            elif re.fullmatch(r'/posts/1/comments/\d+', path) and req.method == 'DELETE':
                cid = int(path.split('/')[-1])
                comment, root = find_comment(cid)
                if root is None:
                    comments.remove(comment)
                    if state['pinned_id'] == cid:
                        state['pinned_id'] = None
                else:
                    root['replies'].remove(comment)
                status = 204
            elif re.fullmatch(r'/posts/1/comments/\d+/pin', path) and req.method in ('PUT', 'DELETE'):
                cid = int(path.split('/')[-2])
                comment, root = find_comment(cid)
                assert root is None, 'Only root comments can be pinned'
                for item in comments:
                    item['is_pinned'] = False
                if req.method == 'PUT':
                    comment['is_pinned'] = True
                    state['pinned_id'] = cid
                else:
                    state['pinned_id'] = None
                result = serialize(comment, True)
            else:
                raise AssertionError(f'Unexpected API request: {req.method} {path}')
        except KeyError as error:
            failures.append(str(error))
            status, result = 503, dict(detail=str(error))
        except Exception as error:
            failures.append(str(error))
            status, result = 500, dict(detail=str(error))
        reply(result, status)

    context.route('**/*', api)
    try:
        page.goto(base + '/post/1')
        panel = page.locator('.comments-panel')
        roots = panel.locator('.comments-list > .comment-item')
        expect(roots).to_have_count(2)
        first_root = roots.first
        expect(first_root).to_contain_text('Чужой комментарий')
        # Guest: reactions visible but disabled, no reply or moderation actions.
        guest_footer = first_root.locator(':scope > .comment-content > .comment-footer')
        expect(guest_footer.get_by_role('button', name='Нравится: 0', exact=True)).to_be_disabled()
        expect(panel.get_by_role('button', name='Ответить', exact=True)).to_have_count(0)
        expect(panel.get_by_role('button', name='Закрепить', exact=True)).to_have_count(0)
        expect(first_root.locator('.comment-reply-guest')).to_be_visible()

        state['auth'] = True
        page.reload()
        roots = panel.locator('.comments-list > .comment-item')
        expect(roots).to_have_count(2)
        expect(panel.locator('.comments-count')).to_have_text('2')
        own_root = roots.filter(has_text='Мой комментарий')
        foreign_root = roots.filter(has_text='Чужой комментарий')
        own_footer = own_root.locator(':scope > .comment-content > .comment-footer')
        foreign_footer = foreign_root.locator(':scope > .comment-content > .comment-footer')

        # Reaction error is shown, then success toggles count and pressed state.
        foreign_footer.get_by_role('button', name='Нравится: 0', exact=True).click()
        expect(panel.get_by_role('alert')).to_contain_text('Тестовая ошибка реакции')
        expect(foreign_footer.get_by_role('button', name='Нравится: 0', exact=True)).to_be_visible()
        foreign_footer.get_by_role('button', name='Нравится: 0', exact=True).click()
        expect(foreign_footer.get_by_role('button', name='Нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')
        # Switching to dislike replaces like; switching back replaces dislike.
        foreign_footer.get_by_role('button', name='Не нравится: 0', exact=True).click()
        dislike = foreign_footer.get_by_role('button', name='Не нравится: 1', exact=True)
        expect(dislike).to_have_attribute('aria-pressed', 'true')
        expect(foreign_footer.get_by_role('button', name='Нравится: 0', exact=True)).to_have_attribute('aria-pressed', 'false')
        foreign_footer.get_by_role('button', name='Нравится: 0', exact=True).click()
        expect(foreign_footer.get_by_role('button', name='Нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')
        expect(foreign_footer.get_by_role('button', name='Не нравится: 0', exact=True)).to_have_attribute('aria-pressed', 'false')
        foreign_footer.get_by_role('button', name='Не нравится: 0', exact=True).click()
        expect(dislike).to_have_attribute('aria-pressed', 'true')
        expect(foreign_footer.get_by_role('button', name='Нравится: 0', exact=True)).to_have_attribute('aria-pressed', 'false')
        # Clicking the active reaction removes it.
        dislike.click()
        expect(foreign_footer.get_by_role('button', name='Не нравится: 0', exact=True)).to_have_attribute('aria-pressed', 'false')
        foreign_footer.get_by_role('button', name='Не нравится: 0', exact=True).click()
        expect(foreign_footer.get_by_role('button', name='Не нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')

        # Reply to another user's comment; whitespace-only cannot be submitted.
        foreign_footer.get_by_role('button', name='Ответить', exact=True).click()
        reply_form = foreign_root.locator(':scope > .comment-content > .comment-reply-form')
        reply_field = reply_form.get_by_label('Ответ на комментарий', exact=True)
        reply_submit = reply_form.get_by_role('button', name='Отправить ответ', exact=True)
        reply_field.fill('   ')
        expect(reply_submit).to_be_disabled()
        reply_field.fill('Ответ на чужой <b>текст</b>')
        reply_submit.click()
        expect(panel.get_by_role('status')).to_contain_text('Ответ опубликован')
        expect(reply_form).to_have_count(0)
        reply_items = foreign_root.locator(':scope > .comment-content > .comment-replies > .comment-item')
        expect(reply_items).to_have_count(1)
        expect(panel.locator('.comments-count')).to_have_text('3')
        first_reply = reply_items.first
        expect(first_reply).to_contain_text('Ответ на чужой <b>текст</b>')
        assert first_reply.locator('b').count() == 0

        # Reply to a reply stays at the same level (one-level thread).
        first_reply.locator(':scope > .comment-content > .comment-footer').get_by_role(
            'button', name='Ответить', exact=True).click()
        reply_on_reply_form = first_reply.locator(':scope > .comment-content > .comment-reply-form')
        reply_on_reply_form.get_by_label('Ответ на комментарий', exact=True).fill('Уточнение к ответу')
        reply_on_reply_form.get_by_role('button', name='Отправить ответ', exact=True).click()
        expect(reply_items).to_have_count(2)
        expect(panel.locator('.comments-count')).to_have_text('4')
        expect(reply_items.nth(1)).to_contain_text('Уточнение к ответу')
        expect(foreign_root.locator(':scope > .comment-content > .comment-replies > .comment-item .comment-replies')).to_have_count(0)

        # Reaction on a reply updates only that reply.
        reply_footer = first_reply.locator(':scope > .comment-content > .comment-footer')
        reply_footer.get_by_role('button', name='Нравится: 0', exact=True).click()
        expect(reply_footer.get_by_role('button', name='Нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')
        expect(foreign_footer.get_by_role('button', name='Нравится: 0', exact=True)).to_have_attribute('aria-pressed', 'false')
        expect(foreign_footer.get_by_role('button', name='Не нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')

        # Own reply can be deleted without affecting the parent or sibling reply.
        second_reply = reply_items.nth(1)
        second_reply.get_by_role('button', name='Удалить', exact=True).click()
        dialog = page.get_by_role('dialog', name='Удалить комментарий?')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Удалить', exact=True).click()
        expect(dialog).to_have_count(0)
        expect(reply_items).to_have_count(1)
        expect(panel.locator('.comments-count')).to_have_text('3')
        expect(panel.get_by_role('status')).to_contain_text('Комментарий удалён')

        # Post author pins a foreign root comment: it moves to the top with reactions and replies.
        foreign_root.get_by_role('button', name='Закрепить', exact=True).click()
        expect(panel.get_by_role('status')).to_contain_text('Комментарий закреплён')
        pinned = panel.locator('.comments-list > .comment-item-pinned')
        expect(pinned).to_have_count(1)
        expect(pinned).to_contain_text('Чужой комментарий')
        expect(pinned.locator('.comment-pinned-badge')).to_have_text('Закреплён')
        expect(roots).to_have_count(2)
        expect(roots.first).to_have_class(re.compile('comment-item-pinned'))
        expect(pinned.locator(':scope > .comment-content > .comment-footer .comment-reactions .comment-reaction')).to_have_count(2)
        expect(pinned.locator('.comment-replies .comment-item')).to_have_count(1)
        expect(pinned.get_by_role('button', name='Открепить', exact=True)).to_be_visible()
        pinned_footer = pinned.locator(':scope > .comment-content > .comment-footer')
        expect(pinned_footer.get_by_role('button', name='Не нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')
        expect(pinned_footer.get_by_role('button', name='Нравится: 0', exact=True)).to_have_attribute('aria-pressed', 'false')
        expect(pinned.locator('.comment-replies .comment-item').locator(
            ':scope > .comment-content > .comment-footer').get_by_role(
            'button', name='Нравится: 1', exact=True)).to_have_attribute('aria-pressed', 'true')

        # Pinning another root releases the previous pinned comment back into the list.
        roots.filter(has_text='Мой комментарий').get_by_role('button', name='Закрепить', exact=True).click()
        expect(panel.get_by_role('status')).to_contain_text('Комментарий закреплён')
        expect(roots.first).to_contain_text('Мой комментарий')
        expect(roots.first).to_have_class(re.compile('comment-item-pinned'))
        expect(roots.nth(1)).to_contain_text('Чужой комментарий')
        expect(roots.nth(1)).not_to_have_class(re.compile('comment-item-pinned'))
        expect(roots.nth(1).get_by_role('button', name='Закрепить', exact=True)).to_be_visible()

        # Unpin returns it to id-descending order.
        roots.first.get_by_role('button', name='Открепить', exact=True).click()
        expect(panel.get_by_role('status')).to_contain_text('Комментарий откреплён')
        expect(panel.locator('.comments-list > .comment-item-pinned')).to_have_count(0)
        expect(roots.first).to_contain_text('Чужой комментарий')
        expect(roots.nth(1)).to_contain_text('Мой комментарий')
        expect(panel.locator('.comment-pinned-badge')).to_have_count(0)

        # Pin state is shared by all viewers, but only the post author has pin controls.
        roots.filter(has_text='Мой комментарий').get_by_role('button', name='Закрепить', exact=True).click()
        expect(panel.locator('.comments-list > .comment-item-pinned')).to_have_count(1)
        state['user'] = friend
        page.reload()
        roots = panel.locator('.comments-list > .comment-item')
        expect(roots.first).to_have_class(re.compile('comment-item-pinned'))
        expect(roots.first).to_contain_text('Мой комментарий')
        expect(panel.get_by_role('button', name='Закрепить', exact=True)).to_have_count(0)
        expect(panel.get_by_role('button', name='Открепить', exact=True)).to_have_count(0)
        # Friend owns the foreign root now: edit/delete controls appear, but still no pin.
        foreign_as_own = roots.filter(has_text='Чужой комментарий')
        expect(foreign_as_own.get_by_role('button', name='Редактировать', exact=True)).to_be_visible()
        expect(foreign_as_own.get_by_role('button', name='Удалить', exact=True)).to_be_visible()
        expect(foreign_as_own.locator(':scope > .comment-content > .comment-footer').get_by_role(
            'button', name='Ответить', exact=True)).to_be_visible()

        # Back as post author: deleting the pinned comment clears the pinned slot.
        state['user'] = rider
        page.reload()
        pinned = panel.locator('.comments-list > .comment-item-pinned')
        expect(pinned).to_contain_text('Мой комментарий')
        pinned.get_by_role('button', name='Удалить', exact=True).click()
        dialog = page.get_by_role('dialog', name='Удалить комментарий?')
        dialog.get_by_role('button', name='Удалить', exact=True).click()
        expect(dialog).to_have_count(0)
        expect(panel.locator('.comments-list > .comment-item-pinned')).to_have_count(0)
        expect(panel.get_by_role('status')).to_contain_text('Комментарий удалён')
        expect(panel.locator('.comments-list > .comment-item')).to_have_count(1)
        expect(panel.locator('.comments-list > .comment-item')).to_contain_text('Чужой комментарий')
        expect(panel.locator('.comments-count')).to_have_text('2')

        assert not failures, failures
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
        page.screenshot(path=str(Path(__file__).parent / 'artifacts' / f'comments-features-{width}.png'), full_page=True)
        assert not errors, errors
        print(f'PASS {width}px: reactions, replies, pin/unpin, permissions, delete pinned')
    finally:
        context.close()


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SPA, directory=str(Path(__file__).resolve().parents[1] / 'dist')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='msedge', headless=True)
            for width in (1440, 390):
                check(browser, f'http://127.0.0.1:{server.server_port}', width)
            browser.close()
    finally:
        server.shutdown()
