import re

import fdb
from flask import (
    Blueprint, current_app, flash, jsonify, redirect, render_template,
    request, session, url_for,
)

from my_quiz.db import get_db
from my_quiz.security import check_csrf
from my_quiz.game import refresh_game
from my_quiz.gameplay import save_answer

bp = Blueprint('participant', __name__, url_prefix='/play')
PIN_PATTERN = re.compile(r'[0-9]{1,10}')

def _rollback(db):
    if db is not None:
        try:
            db.rollback()
        except fdb.DatabaseError:
            current_app.logger.exception('Не удалось откатить транзакцию участника')

def _current_player(cursor):
    player_id = session.get('player_id')
    if type(player_id) is not int or player_id < 1:
        session.pop('player_id', None)
        return None

    cursor.execute(
        '''SELECT P.ID, P.QUIZ_ID, P.PLAYER_NAME,
                  Q.TITLE, Q.PIN_CODE, Q.STATUS
           FROM PLAYERS P
           JOIN QUIZZES Q ON Q.ID = P.QUIZ_ID
           WHERE P.ID = ?''',
        (player_id,),
    )
    player = cursor.fetchonemap()
    if player is None:
        session.pop('player_id', None)
    if player is not None:
        player = dict(player.items())
        cursor.execute('SELECT * FROM QUIZZES WHERE ID=?', (player['QUIZ_ID'],))
        quiz = dict(cursor.fetchonemap().items())
        refresh_game(quiz)
        player['STATUS'] = quiz['STATUS']
        player['SECONDS_LEFT'] = quiz.get('SECONDS_LEFT')
        player['QUIZ'] = quiz
    return player

@bp.route('/join', methods=('GET', 'POST'))
def join():
    pin = request.args.get('pin', '').strip()
    player_name = ''
    errors = {}

    if request.method == 'POST':
        check_csrf()
        pin = request.form.get('pin', pin).strip()
        player_name = request.form.get('player_name', '').strip()

        if PIN_PATTERN.fullmatch(pin) is None:
            errors['pin'] = 'Введите PIN: от 1 до 10 цифр от 0 до 9.'
        if not player_name or len(player_name) > 100:
            errors['player_name'] = 'Введите имя длиной от 1 до 100 символов.'

        if not errors:
            db = None
            try:
                db = get_db()
                cursor = db.cursor()
                player = _current_player(cursor)

                cursor.execute(
                    '''SELECT *
                       FROM QUIZZES WHERE PIN_CODE = ? WITH LOCK''',
                    (pin,),
                )
                quiz = cursor.fetchonemap()
                if quiz is not None:
                    quiz = dict(quiz.items())
                    refresh_game(quiz)

                if quiz is None:
                    errors['pin'] = 'Викторина с таким PIN не найдена.'
                    db.rollback()
                elif player is not None and player['QUIZ_ID'] == quiz['ID']:
                    db.commit()
                    return redirect(url_for('participant.waiting'))
                elif str(quiz['STATUS']).strip() != 'waiting':
                    errors['pin'] = 'Подключение закрыто: викторина не ожидает участников.'
                    db.rollback()
                else:
                    cursor.execute(
                        '''INSERT INTO PLAYERS
                           (QUIZ_ID, PLAYER_NAME, JOINED_AT, TOTAL_SCORE, TOTAL_TIME_MS)
                           VALUES (?, ?, CURRENT_TIMESTAMP, 0, 0) RETURNING ID''',
                        (quiz['ID'], player_name),
                    )
                    new_player = cursor.fetchonemap()
                    if new_player is None:
                        raise fdb.DatabaseError('INSERT PLAYERS не вернул ID')
                    player_id = int(new_player['ID'])
                    db.commit()
                    session['player_id'] = player_id
                    return redirect(url_for('participant.waiting'))
            except fdb.DatabaseError:


                _rollback(db)
                current_app.logger.exception('Ошибка подключения к викторине')
                errors['general'] = 'Не удалось подключиться. Попробуйте ещё раз.'
                return render_template(
                    'participant/join.html', pin=pin,
                    player_name=player_name, errors=errors,
                ), 503

    elif session.get('player_id') is not None:
        db = None
        try:
            db = get_db()
            player = _current_player(db.cursor())
            db.commit()
            if player is not None and (
                not pin or pin == str(player['PIN_CODE']).strip()
            ):
                return redirect(url_for('participant.waiting'))
        except fdb.DatabaseError:
            _rollback(db)
            current_app.logger.exception('Ошибка восстановления участника')
            errors['general'] = 'Не удалось проверить подключение. Попробуйте ещё раз.'
            return render_template(
                'participant/join.html', pin=pin,
                player_name=player_name, errors=errors,
            ), 503

    return render_template(
        'participant/join.html', pin=pin,
        player_name=player_name, errors=errors,
    )

@bp.route('/wait')
def waiting():
    if session.get('player_id') is None:
        return redirect(url_for('home'))

    db = None
    try:
        db = get_db()
        player = _current_player(db.cursor())
        db.commit()
    except fdb.DatabaseError:
        _rollback(db)
        current_app.logger.exception('Ошибка загрузки страницы ожидания')
        return render_template(
            'participant/wait.html', player=None,
            error='Не удалось загрузить викторину. Попробуйте обновить страницу.',
        ), 503

    if player is None:
        flash('Подключение участника не найдено. Введите PIN ещё раз.', 'error')
        return redirect(url_for('home'))

    return render_template('participant/wait.html', player=player, error=None)

@bp.route('/leave', methods=('POST',))
def leave():
    check_csrf()
    # Участник остаётся в сессии для возвращения без новой записи в БД.
    return redirect(url_for('home'))



@bp.route('/answer', methods=('POST',))
def answer():
    check_csrf()
    db = None
    try:
        db = get_db()
        player = _current_player(db.cursor())
        if player is None:
            return jsonify(error='Подключение не найдено. Войдите заново.'), 401
        save_answer(player, request.form)
        db.commit()
        response = jsonify(ok=True)
        response.headers['Cache-Control'] = 'no-store'
        return response
    except ValueError as error:
        _rollback(db)
        return jsonify(error=str(error)), 409
    except fdb.DatabaseError:
        _rollback(db)
        current_app.logger.exception('Ошибка сохранения ответа')
        return jsonify(error='Не удалось сохранить ответ. Повторите отправку.'), 503
