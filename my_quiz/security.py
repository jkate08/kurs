import hmac
import secrets

from flask import abort, request, session

def csrf_token():
    if '_quiz_csrf' not in session:
        session['_quiz_csrf'] = secrets.token_hex(32)
    return session['_quiz_csrf']

def check_csrf():
    expected = session.get('_quiz_csrf', '')
    received = request.form.get('csrf_token', '')
    if not expected or not hmac.compare_digest(expected.encode('utf-8'), received.encode('utf-8')):
        abort(400, 'Форма устарела. Обновите страницу и повторите действие.')

