import json
from datetime import datetime

from flask import Blueprint, current_app, jsonify

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.game import game_path, phase_at, question_ids
from my_quiz.participant import _current_player
from my_quiz.quiz import owned_quiz

bp = Blueprint('timer', __name__, url_prefix='/timer')

def state_response(quiz):
    status = quiz['STATUS'].strip()
    remaining_ms = None

    if status in ('countdown', 'question', 'reveal'):
        state = json.loads(
            game_path(quiz['ID']).read_text(encoding='utf-8')
        )
        started_at = datetime.fromisoformat(state['started_at'])
        elapsed = max(0, (datetime.now() - started_at).total_seconds())

        countdown = quiz['COUNTDOWN_SECONDS']
        timer = quiz['TIMER']
        reveal = quiz['REVEAL_TIME_SECONDS']

        cursor = get_db().cursor()
        count = len(question_ids(cursor, quiz['ID']))

        status, index, _ = phase_at(
            elapsed, countdown, timer, reveal, count
        )

        cursor.execute(
            'UPDATE QUIZZES SET STATUS=? WHERE ID=?',
            (status, quiz['ID'])
        )

        if status == 'finished':
            end = elapsed
        elif status == 'countdown':
            end = countdown
        else:
            end = countdown + index * (timer + reveal) + timer
            if status == 'reveal':
                end += reveal

        remaining_ms = max(0, round((end - elapsed) * 1000))

    label = current_app.jinja_env.filters['status_ru'](status)

    response = jsonify(
        status=status,
        label=label,
        remaining_ms=remaining_ms
    )
    response.headers['Cache-Control'] = 'no-store'
    return response

@bp.route('/quizzes/<int:quiz_id>')
@login_required
def creator_state(quiz_id):
    return state_response(owned_quiz(quiz_id))

@bp.route('/player')
def player_state():
    cursor = get_db().cursor()
    player = _current_player(cursor)

    if player is None:
        response = jsonify(
            error='Подключение не найдено. Войдите заново.'
        )
        response.status_code = 401
        response.headers['Cache-Control'] = 'no-store'
        return response

    cursor.execute(
        'SELECT * FROM QUIZZES WHERE ID=?',
        (player['QUIZ_ID'],)
    )
    quiz = dict(cursor.fetchonemap().items())
    return state_response(quiz)