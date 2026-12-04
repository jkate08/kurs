# подключение и действия игрока

import re

import fdb
from flask import (
    Blueprint, current_app, flash, g, jsonify, redirect,
    render_template, request, session, url_for,
)

from my_quiz.db import get_db
from my_quiz.game import refresh_game
from my_quiz.gameplay import save_answer
from my_quiz.security import check_csrf
from my_quiz.presence import has_left, update_player, leave_player, resume_player

bp = Blueprint('participant', __name__, url_prefix='/play')

# находит игрока по сессии
def _current_player(cursor):
    player_id = session.get('player_id')

    if type(player_id) is not int or player_id < 1:
        session.pop('player_id', None)
        return None

    cursor.execute(
        '''SELECT P.ID, P.QUIZ_ID, P.PLAYER_NAME,
                  P.ACCOUNT_ID, Q.TITLE, Q.PIN_CODE, Q.STATUS
           FROM PLAYERS P
           JOIN QUIZZES Q ON Q.ID=P.QUIZ_ID
           WHERE P.ID=?''',
        (player_id,),
    )
    row = cursor.fetchonemap()

    if row is None:
        session.pop('player_id', None)
        return None

    account_id = g.user['ID'] if getattr(g, 'user', None) else None
    if row['ACCOUNT_ID'] != account_id or has_left(player_id):
        session.pop('player_id', None)
        return None

    player = dict(row.items())

    cursor.execute(
        'SELECT * FROM QUIZZES WHERE ID=?',
        (player['QUIZ_ID'],),
    )
    quiz = dict(cursor.fetchonemap().items())

    refresh_game(quiz)

    if not update_player(player_id):
        session.pop('player_id', None)
        return None

    player['STATUS'] = quiz['STATUS']
    player['SECONDS_LEFT'] = quiz.get('SECONDS_LEFT')
    player['QUIZ'] = quiz

    return player

# отменяет изменения при ошибке
def _rollback(db):
    if db is not None:
        try:
            db.rollback()
        except fdb.DatabaseError:
            current_app.logger.exception(
                'Не удалось откатить транзакцию участника'
            )

# показывает форму подключения
def join_page(pin, player_name, errors, status=200):
    return render_template(
        'participant/join.html',
        pin=pin,
        player_name=player_name,
        errors=errors,
    ), status

# подключает игрока к викторине
@bp.route('/join', methods=['GET', 'POST'])
def join():
    pin = request.args.get('pin', '').strip()
    player_name = g.user['FIRST_NAME'] if g.user is not None else ''
    errors = {}
    db = None

    if request.method == 'POST':
        check_csrf()

        # проверка кода и никнейма
        pin = request.form.get('pin', pin).strip()
        player_name = request.form.get('player_name', '').strip()
        account_id = None
        if g.user is not None:
            account_id = g.user['ID']

        if re.fullmatch(r'[0-9]{1,10}', pin) is None:
            errors['pin'] = (
                'Введите PIN: от 1 до 10 цифр от 0 до 9.'
            )

        if not 1 <= len(player_name) <= 100:
            errors['player_name'] = (
                'Введите имя длиной от 1 до 100 символов.'
            )

        if errors:
            return join_page(pin, player_name, errors)

        try:
            db = get_db()
            cursor = db.cursor()
            player = _current_player(cursor)

            # поиск викторины по коду
            cursor.execute(
                'SELECT * FROM QUIZZES WHERE PIN_CODE=? WITH LOCK',
                (pin,),
            )
            row = cursor.fetchonemap()

            if row is None:
                errors['pin'] = (
                    'Викторина с таким PIN не найдена.'
                )
                db.rollback()

                return join_page(pin, player_name, errors)

            quiz = dict(row.items())
            refresh_game(quiz)

            # возвращение уже подключённого участника
            if player is not None and player['QUIZ_ID'] == quiz['ID']:
                if quiz['STATUS'] == 'waiting':
                    cursor.execute('UPDATE PLAYERS SET PLAYER_NAME=? WHERE ID=?',
                                   (player_name, player['ID']))
                db.commit()
                return redirect(url_for('participant.waiting'))

            # восстанавливает прежнее участие из того же аккаунта
            if account_id is not None:
                cursor.execute(
                    'SELECT ID FROM PLAYERS WHERE QUIZ_ID=? AND ACCOUNT_ID=?',
                    (quiz['ID'], account_id),
                )
                previous = cursor.fetchone()
                if previous is not None:
                    player_id = int(previous[0])
                    if quiz['STATUS'] == 'waiting':
                        cursor.execute('UPDATE PLAYERS SET PLAYER_NAME=? WHERE ID=?',
                                       (player_name, player_id))
                    resume_player(player_id)
                    db.commit()
                    session['player_id'] = player_id
                    return redirect(url_for('participant.waiting'))

            if quiz['STATUS'] != 'waiting':
                errors['pin'] = (
                    'Подключение закрыто: '
                    'викторина не ожидает участников.'
                )
                db.rollback()

                return join_page(pin, player_name, errors)

            # добавление нового участника
            cursor.execute(
                '''INSERT INTO PLAYERS
                   (QUIZ_ID, PLAYER_NAME, JOINED_AT,
                    TOTAL_SCORE, TOTAL_TIME_MS, ACCOUNT_ID)
                   VALUES (?, ?, CURRENT_TIMESTAMP, 0, 0, ?)
                   RETURNING


ID''',
                (quiz['ID'], player_name, account_id),
            )
            row = cursor.fetchonemap()

            if row is None:
                raise fdb.DatabaseError(
                    'INSERT PLAYERS не вернул ID'
                )

            player_id = int(row['ID'])
            update_player(player_id)
            db.commit()

            session['player_id'] = player_id

            return redirect(url_for('participant.waiting'))

        except fdb.DatabaseError:
            _rollback(db)
            current_app.logger.exception(
                'Ошибка подключения к викторине'
            )
            errors['general'] = (
                'Не удалось подключиться. Попробуйте ещё раз.'
            )

            return join_page(pin, player_name, errors, 503)

    # восстановление подключения при открытии страницы
    if session.get('player_id') is not None:
        try:
            db = get_db()
            player = _current_player(db.cursor())
            db.commit()

            if player is not None and (
                not pin
            ):
                return redirect(url_for('participant.waiting'))

        except fdb.DatabaseError:
            _rollback(db)
            current_app.logger.exception(
                'Ошибка восстановления участника'
            )
            errors['general'] = (
                'Не удалось проверить подключение. '
                'Попробуйте ещё раз.'
            )

            return join_page(pin, player_name, errors, 503)

    return join_page(pin, player_name, errors)

# открывает экран игрока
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
        current_app.logger.exception(
            'Ошибка загрузки страницы ожидания'
        )

        return render_template(
            'participant/wait.html',
            player=None,
            error=(
                'Не удалось загрузить викторину. '
                'Попробуйте обновить страницу.'
            ),
        ), 503

    if player is None:
        flash(
            'Подключение участника не найдено. Введите PIN ещё раз',
            'error',
        )
        return redirect(url_for('home'))

    return render_template(
        'participant/wait.html',
        player=player,
        error=None,
    )

# возвращает игрока на главную
@bp.route('/leave', methods=['POST'])
def leave():
    check_csrf()
    player = _current_player(get_db().cursor())
    if player is not None:
        leave_player(player['ID'])
    session.pop('player_id', None)

    return redirect(url_for('home'))

# принимает ответ игрока
@bp.route('/answer', methods=['POST'])
def answer():
    check_csrf()
    db = None

    try:
        db = get_db()
        player = _current_player(db.cursor())

        if player is None:
            return jsonify(
                error='Подключение не найдено. Войдите заново.'
            ), 401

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
        current_app.logger.exception(
            'Ошибка сохранения ответа'
        )

        return jsonify(
            error='Не удалось сохранить ответ. Повторите отправку.'
        ), 503
