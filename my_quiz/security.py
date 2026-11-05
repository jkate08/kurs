import hmac
import secrets

from flask import abort, request, session

# создаёт токен защиты формы и хранит его в сессии
def csrf_token():
    if '_quiz_csrf' not in session:
        session['_quiz_csrf'] = secrets.token_hex(32)

    return session['_quiz_csrf']

# проверяет, что отправленная форма содержит правильный токен
def check_csrf():
    expected = session.get('_quiz_csrf', '').encode('utf-8')
    received = request.form.get('csrf_token', '').encode('utf-8')

    if not expected or not hmac.compare_digest(expected, received):
        abort(
            400,
            'Форма устарела. Обновите страницу и повторите действие.',
        )
