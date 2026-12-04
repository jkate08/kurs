# этапы и время викторины

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

from my_quiz.db import get_db
from my_quiz.rewards import save_rewards

# возвращает путь к времени старта
def game_path(quiz_id):
    directory = Path(current_app.instance_path) / 'games'
    directory.mkdir(parents=True, exist_ok=True)

    return directory / f'{int(quiz_id)}.json'

# удаляет время старта
def clear_game(quiz_id):
    game_path(quiz_id).unlink(missing_ok=True)

# удаляет участников и ответы
def clear_players(cursor, quiz_id):
    cursor.execute(
        '''DELETE FROM PLAYER_RESPONSES
           WHERE PLAYER_ID IN (
               SELECT ID FROM PLAYERS WHERE QUIZ_ID=?
           )
           OR QUESTION_ID IN (
               SELECT ID FROM QUESTIONS WHERE QUIZ_ID=?
           )''',
        (quiz_id, quiz_id),
    )

    cursor.execute(
        'DELETE FROM PLAYERS WHERE QUIZ_ID=?',
        (quiz_id,),
    )

# получает вопросы по порядку
def question_ids(cursor, quiz_id):
    cursor.execute(
        '''SELECT ID FROM QUESTIONS
           WHERE QUIZ_ID=?
           ORDER BY QUESTION_ORDER, ID''',
        (quiz_id,),
    )

    ids = []
    for row in cursor.fetchall():
        ids.append(row[0])
    return ids

# запускает викторину
def begin_game(quiz, started_at=None):
    cursor = get_db().cursor()

    if not question_ids(cursor, quiz['ID']):
        raise ValueError(
            'Перед запуском добавьте хотя бы один вопрос.'
        )

    if started_at is None:
        started_at = datetime.now()

    path = game_path(quiz['ID'])
    temporary = path.with_suffix('.tmp')

    state = {
        'started_at': started_at.isoformat(),
    }

    # сначала записываем временный файл, затем заменяем основной
    temporary.write_text(
        json.dumps(state),
        encoding='utf-8',
    )
    temporary.replace(path)

    cursor.execute(
        "UPDATE QUIZZES SET STATUS='countdown' WHERE ID=?",
        (quiz['ID'],),
    )

    quiz['STATUS'] = 'countdown'

# определяет этап игры
def phase_at(elapsed, countdown, timer, reveal, count):
    if elapsed < countdown:
        return 'countdown', None, math.ceil(countdown - elapsed)

    elapsed -= countdown
    duration = timer + reveal
    index = int(elapsed // duration)

    if index >= count:
        return 'finished', None, 0

    offset = elapsed % duration

    if offset < timer:
        return 'question', index, math.ceil(timer - offset)

    return 'reveal', index, math.ceil(duration - offset)

# обновляет этап и таймер
def refresh_game(quiz):
    cursor = get_db().cursor()

    # блокировка защищает одновременное изменение состояния
    cursor.execute(
        'SELECT * FROM QUIZZES WHERE ID=? WITH LOCK',
        (quiz['ID'],),
    )
    row = cursor.fetchonemap()

    if row is None:
        return

    quiz.update(dict(row.items()))

    status = quiz['STATUS'].strip()
    now = datetime.now()

    quiz['STATUS'] = status
    quiz['SERVER_NOW'] = now
    quiz['REMAINING_MS'] = None
    quiz['CURRENT_QUESTION_ID'] = None

    # проверка запуска по расписанию
    if (
        status == 'waiting'
        and quiz['START_MODE'].strip() == 'scheduled'
        and quiz['START_DATE'] is not None
        and now >= quiz['START_DATE']
    ):
        try:
            begin_game(quiz, quiz['START_DATE'])
        except ValueError:
            return

        status = 'countdown'

    if status not in ('countdown', 'question', 'reveal'):
        return

    # чтение сохранённого времени начала
    try:
        state = json.loads(
            game_path(quiz['ID']).read_text(encoding='utf-8')
        )
        started_at = datetime.fromisoformat(state['started_at'])

    except (OSError, ValueError, KeyError, TypeError):
        cursor.execute(
            "UPDATE QUIZZES SET STATUS='finished' WHERE ID=?",
            (quiz['ID'],),
        )
        quiz['STATUS'] = 'finished'

        current_app.logger.error(


'Нет корректного времени начала викторины %s',
            quiz['ID'],
        )
        return

    # определение текущего вопроса и этапа
    ids = question_ids(cursor, quiz['ID'])
    elapsed = max(0, (now - started_at).total_seconds())

    status, index, left = phase_at(
        elapsed,
        quiz['COUNTDOWN_SECONDS'],
        quiz['TIMER'],
        quiz['REVEAL_TIME_SECONDS'],
        len(ids),
    )

    quiz['STATUS'] = status
    quiz['SECONDS_LEFT'] = left
    quiz['STARTED_AT'] = started_at
    quiz['QUESTION_IDS'] = ids
    quiz['QUESTION_COUNT'] = len(ids)
    quiz['QUESTION_NUMBER'] = None

    end = now

    # расчёт времени окончания текущего этапа
    if status == 'countdown':
        end = started_at + timedelta(
            seconds=quiz['COUNTDOWN_SECONDS']
        )

    elif index is not None:
        quiz['CURRENT_QUESTION_ID'] = ids[index]
        quiz['QUESTION_NUMBER'] = index + 1

        duration = quiz['TIMER'] + quiz['REVEAL_TIME_SECONDS']
        offset = quiz['COUNTDOWN_SECONDS'] + index * duration

        quiz['QUESTION_STARTED_AT'] = started_at + timedelta(
            seconds=offset
        )
        quiz['QUESTION_END_AT'] = (
            quiz['QUESTION_STARTED_AT']
            + timedelta(seconds=quiz['TIMER'])
        )

        end = quiz['QUESTION_END_AT']

        if status == 'reveal':
            end += timedelta(
                seconds=quiz['REVEAL_TIME_SECONDS']
            )

    quiz['REMAINING_MS'] = max(
        0,
        round((end - now).total_seconds() * 1000),
    )

    cursor.execute(
        'UPDATE QUIZZES SET STATUS=? WHERE ID=?',
        (status, quiz['ID']),
    )

    if status == 'finished':
        save_rewards(cursor, quiz['ID'])
