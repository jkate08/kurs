# ответы и очки игроков

from datetime import datetime

from flask import render_template

from my_quiz.db import get_db

# считает очки за ответ
def awarded_points(points, mode, spent_ms, limit_ms):
    if mode == 'fixed':
        return points

    return (
        points * (2 * limit_ms - spent_ms) + limit_ms
    ) // (2 * limit_ms)

# записывает ответ и обновляет счёт
def record_answer(
    cursor,
    player_id,
    question_id,
    choices,
    text,
    submitted_at,
    spent_ms,
    points,
):
    # каждый выбранный вариант сохраняется отдельной записью
    for index, answer_id in enumerate(choices or [None]):
        answer_points = 0
        if index == 0:
            answer_points = points
        cursor.execute(
            '''INSERT INTO PLAYER_ANSWERS
               (PLAYER_ID, QUESTION_ID, ANSWER_ID, ANSWER_TEXT,
                SUBMITTED_AT, TIME_SPENT_MS, AWARDED_POINTS)
               VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (
                player_id,
                question_id,
                answer_id,
                text,
                submitted_at,
                spent_ms,
                answer_points,
            ),
        )

    cursor.execute(
        '''UPDATE PLAYERS SET
           TOTAL_SCORE=COALESCE(TOTAL_SCORE, 0)+?,
           TOTAL_TIME_MS=TOTAL_TIME_MS+?
           WHERE ID=?''',
        (points or 0, spent_ms, player_id),
    )

# проверяет и сохраняет ответ
def save_answer(player, form):
    quiz = player['QUIZ']

    try:
        question_id = int(form.get('question_id', ''))
    except ValueError:
        raise ValueError('Не найден вопрос.')

    if (
        quiz['STATUS'] != 'question'
        or question_id != quiz.get('CURRENT_QUESTION_ID')
    ):
        raise ValueError(
            'Время ответа на этот вопрос закончилось.'
        )

    cursor = get_db().cursor()

    # проверка повторной отправки ответа
    cursor.execute(
        '''SELECT ID FROM PLAYER_ANSWERS
           WHERE PLAYER_ID=? AND QUESTION_ID=?''',
        (player['ID'], question_id),
    )

    if cursor.fetchone() is not None:
        raise ValueError('Ответ на этот вопрос уже сохранён.')

    cursor.execute(
        'SELECT * FROM QUESTIONS WHERE ID=? AND QUIZ_ID=?',
        (question_id, player['QUIZ_ID']),
    )
    row = cursor.fetchonemap()

    if row is None:
        raise ValueError(
            'Вопрос не принадлежит этой викторине.'
        )

    question = dict(row.items())
    kind = question['QUESTION_TYPE'].strip()

    if kind not in (
        'Обычный',
        'Множественный',
        'Открытый',
        'Голосование',
    ):
        raise ValueError(
            'Неизвестный тип вопроса. Обратитесь к создателю.'
        )

    text = None
    choices = []
    correct = False

    # проверка текстового ответа
    if kind == 'Открытый':
        text = form.get('answer_text', '').strip()

        if not 1 <= len(text) <= 200:
            raise ValueError(
                'Введите ответ длиной от 1 до 200 символов.'
            )

        if form.getlist('answer_id'):
            raise ValueError(
                'Для открытого вопроса отправьте только текст.'
            )

    else:
        # проверка выбранных вариантов
        try:
            for value in form.getlist('answer_id'):
                answer_id = int(value)
                if answer_id not in choices:
                    choices.append(answer_id)
            choices.sort()
        except ValueError:
            raise ValueError('Некорректный вариант ответа.')

        if not choices:
            raise ValueError('Выберите ответ.')

        if kind != 'Множественный' and len(choices) != 1:
            raise ValueError('Выберите только один вариант.')

        cursor.execute(
            'SELECT ID, IS_CORRECT FROM ANSWERS WHERE QUESTION_ID=?',
            (question_id,),
        )
        answers = cursor.fetchall()

        available = set()
        for row in answers:
            available.add(row[0])
        right = set()
        for row in answers:
            if row[1]:
                right.add(row[0])

        for answer_id in choices:
            if answer_id not in available:
                raise ValueError(
                    'Выбранный вариант не относится к этому вопросу.'
                )


        correct = bool(right) and set(choices) == right

    # проверка времени ответа на сервере
    now = datetime.now()

    if now >= quiz['QUESTION_END_AT']:
        raise ValueError('Время ответа закончилось.')

    limit_ms = quiz['TIMER'] * 1000

    spent_ms = max(
        0,
        min(
            limit_ms,
            int(
                (now - quiz['QUESTION_STARTED_AT']).total_seconds()
                * 1000
            ),
        ),
    )

    # открытый ответ ожидает проверки, голосование не даёт очков
    points = 0

    if kind == 'Открытый':
        points = None
    elif kind != 'Голосование' and correct:
        points = awarded_points(
            question['POINTS'],
            quiz['SCORING_MODE'].strip(),
            spent_ms,
            limit_ms,
        )

    record_answer(
        cursor,
        player['ID'],
        question_id,
        choices,
        text,
        now,
        spent_ms,
        points,
    )

# готовит вопрос и результаты игрока
def player_data(player):
    quiz = player['QUIZ']
    cursor = get_db().cursor()

    # общий счёт и время участника
    cursor.execute(
        'SELECT TOTAL_SCORE, TOTAL_TIME_MS FROM PLAYERS WHERE ID=?',
        (player['ID'],),
    )
    score, total_time = cursor.fetchone()

    cursor.execute(
        '''SELECT COUNT(*) FROM PLAYER_ANSWERS
           WHERE PLAYER_ID=? AND AWARDED_POINTS IS NULL''',
        (player['ID'],),
    )
    pending = cursor.fetchone()[0] > 0

    total_seconds = None
    if total_time is not None:
        total_seconds = round(total_time / 1000, 3)

    data = {
        'status': quiz['STATUS'],
        'remaining_ms': quiz.get('REMAINING_MS'),
        'total_score': score or 0,
        'total_time_seconds': total_seconds,
        'pending': pending,
        'question_id': quiz.get('CURRENT_QUESTION_ID'),
        'answered': False,
        'html': '',
    }

    if quiz['STATUS'] == 'finished':
        from my_quiz.statistics import ranking
        players = ranking(cursor, quiz['ID'])
        rating_pending = False
        for item in players:
            if item['PENDING']:
                rating_pending = True
                break

        data['xp'] = None
        if player.get('ACCOUNT_ID') is not None:
            cursor.execute('SELECT XP FROM QUIZ_HISTORY WHERE PLAYER_ID=?', (player['ID'],))
            reward = cursor.fetchone()
            data['xp'] = reward[0] if reward else 0

        visible_players = None
        if quiz['SHOW_LEADERBOARD']:
            visible_players = players
        data['html'] = render_template(
            'participant/results.html', player=player, data=data,
            players=visible_players,
            rating_pending=rating_pending,
        )

    if quiz['STATUS'] not in ('question', 'reveal'):
        return data

    # загрузка текущего вопроса и его вариантов
    question_id = quiz['CURRENT_QUESTION_ID']

    cursor.execute(
        'SELECT * FROM QUESTIONS WHERE ID=? AND QUIZ_ID=?',
        (question_id, quiz['ID']),
    )
    question = dict(cursor.fetchonemap().items())
    question['QUESTION_TYPE'] = question['QUESTION_TYPE'].strip()

    cursor.execute(
        '''SELECT * FROM ANSWERS
           WHERE QUESTION_ID=?
           ORDER BY ANSWER_ORDER, ID''',
        (question_id,),
    )
    answers = []
    for row in cursor.fetchallmap():
        answers.append(dict(row.items()))

    # загрузка ответа участника на текущий вопрос
    cursor.execute(
        '''SELECT ANSWER_ID, ANSWER_TEXT, AWARDED_POINTS, TIME_SPENT_MS
           FROM PLAYER_ANSWERS
           WHERE PLAYER_ID=? AND QUESTION_ID=?
           ORDER BY ID''',
        (player['ID'], question_id),
    )
    rows = []
    for row in cursor.fetchallmap():
        rows.append(dict(row.items()))

    data['answered'] = bool(rows)

    chosen = set()
    for row in rows:
        if row['ANSWER_ID'] is not None:
            chosen.add(row['ANSWER_ID'])

    if rows:
        text = rows[0]['ANSWER_TEXT']
    else:
        text = None
    points = 0
    for row in rows:
        points += row['AWARDED_POINTS'] or 0

    question_pending = False
    for row in rows:
        if row['AWARDED_POINTS'] is None:
            question_pending = True
            break

    # подсчёт голосов после окончания времени ответа
    votes = {}

    if (
        quiz['STATUS'] == 'reveal'
        and question['QUESTION_TYPE'] == 'Голосование'
    ):
        cursor.execute(
            '''SELECT ANSWER_ID, COUNT(*)
               FROM PLAYER_ANSWERS
               WHERE QUESTION_ID=? AND ANSWER_ID IS NOT NULL
               GROUP BY ANSWER_ID''',
            (question_id,),
        )
        votes = dict(cursor.fetchall())

    # подготовка html для вставки в игровую страницу
    data['html'] = render_template(
        'participant/question.html',
        quiz=quiz,
        question=question,
        answers=answers,
        chosen=chosen,
        answered=bool(rows),
        text=text,
        points=points,
        pending=question_pending,
        missed=not rows,


votes=votes,
    )

    return data
