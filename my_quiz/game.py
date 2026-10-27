"""Смена этапов игры. Время старта хранится отдельно от неизменённой схемы БД."""
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app
from my_quiz.db import get_db


def game_path(quiz_id):
    directory = Path(current_app.instance_path) / 'games'
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f'{int(quiz_id)}.json'


def clear_game(quiz_id):
    game_path(quiz_id).unlink(missing_ok=True)


def clear_players(cursor, quiz_id):
    cursor.execute('''DELETE FROM PLAYER_ANSWERS WHERE PLAYER_ID IN
        (SELECT ID FROM PLAYERS WHERE QUIZ_ID=?) OR QUESTION_ID IN
        (SELECT ID FROM QUESTIONS WHERE QUIZ_ID=?)''', (quiz_id, quiz_id))
    cursor.execute('DELETE FROM PLAYERS WHERE QUIZ_ID=?', (quiz_id,))


def question_ids(cursor, quiz_id):
    cursor.execute('SELECT ID FROM QUESTIONS WHERE QUIZ_ID=? ORDER BY QUESTION_ORDER, ID', (quiz_id,))
    return [row[0] for row in cursor.fetchall()]


def begin_game(quiz, started_at=None):
    cursor = get_db().cursor()
    if not question_ids(cursor, quiz['ID']):
        raise ValueError('Перед запуском добавьте хотя бы один вопрос.')
    started_at = started_at or datetime.now()
    path = game_path(quiz['ID'])
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'started_at': started_at.isoformat()}), encoding='utf-8')
    temporary.replace(path)
    cursor.execute("UPDATE QUIZZES SET STATUS='countdown' WHERE ID=?", (quiz['ID'],))
    quiz['STATUS'] = 'countdown'


def phase_at(elapsed, countdown, timer, reveal, count):
    """Возвращает этап, индекс вопроса и остаток секунд по времени сервера."""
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


def refresh_game(quiz):
    # Блокировка строки сериализует запуск, удаление, вход и обновление этапов.
    cursor = get_db().cursor()
    cursor.execute('SELECT * FROM QUIZZES WHERE ID=? WITH LOCK', (quiz['ID'],))
    current = cursor.fetchonemap()
    if current is None:
        return
    quiz.update(dict(current.items()))
    status = quiz['STATUS'].strip()
    quiz['STATUS'] = status
    now = datetime.now()
    quiz['SERVER_NOW'] = now
    quiz['REMAINING_MS'] = None
    quiz['CURRENT_QUESTION_ID'] = None
    if (status == 'waiting' and quiz['START_MODE'].strip() == 'scheduled'
            and quiz['START_DATE'] is not None and now >= quiz['START_DATE']):
        try:
            begin_game(quiz, quiz['START_DATE'])
        except ValueError:
            return
        status = 'countdown'
    if status not in ('countdown', 'question', 'reveal'):
        return
    try:
        state = json.loads(game_path(quiz['ID']).read_text(encoding='utf-8'))
        started_at = datetime.fromisoformat(state['started_at'])
    except (OSError, ValueError, KeyError, TypeError):
        # Без времени начала нельзя безопасно продолжать игру.
        cursor.execute("UPDATE QUIZZES SET STATUS='finished' WHERE ID=?", (quiz['ID'],))
        quiz['STATUS'] = 'finished'
        current_app.logger.error('Нет корректного времени начала викторины %s', quiz['ID'])
        return
    ids = question_ids(cursor, quiz['ID'])
    status, index, left = phase_at(max(0, (now - started_at).total_seconds()),
        quiz['COUNTDOWN_SECONDS'], quiz['TIMER'], quiz['REVEAL_TIME_SECONDS'], len(ids))
    quiz['STATUS'] = status
    quiz['SECONDS_LEFT'] = left
    quiz['CURRENT_QUESTION_ID'] = ids[index] if index is not None else None
    quiz['STARTED_AT'] = started_at
    quiz['QUESTION_IDS'] = ids
    quiz['QUESTION_NUMBER'] = index + 1 if index is not None else None
    quiz['QUESTION_COUNT'] = len(ids)
    if status == 'countdown':
        end = started_at + timedelta(seconds=quiz['COUNTDOWN_SECONDS'])
    elif index is not None:
        offset = quiz['COUNTDOWN_SECONDS'] + index * (quiz['TIMER'] + quiz['REVEAL_TIME_SECONDS'])
        quiz['QUESTION_STARTED_AT'] = started_at + timedelta(seconds=offset)
        quiz['QUESTION_END_AT'] = quiz['QUESTION_STARTED_AT'] + timedelta(seconds=quiz['TIMER'])
        end = quiz['QUESTION_END_AT']
        if status == 'reveal':
            end += timedelta(seconds=quiz['REVEAL_TIME_SECONDS'])
    else:
        end = now
    quiz['REMAINING_MS'] = max(0, round((end - now).total_seconds() * 1000))
    cursor.execute('UPDATE QUIZZES SET STATUS=? WHERE ID=?', (status, quiz['ID']))
