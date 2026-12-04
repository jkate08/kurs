# обновление игровых экранов

from flask import Blueprint, current_app, jsonify, render_template

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.presence import connected_players
from my_quiz.gameplay import player_data
from my_quiz.participant import _current_player
from my_quiz.quiz import owned_quiz
from my_quiz.statistics import ranking

bp = Blueprint('timer', __name__, url_prefix='/timer')

# отправляет состояние без кэширования
def state_response(data):
    data['label'] = current_app.jinja_env.filters['status_ru'](
        data['status']
    )

    response = jsonify(data)
    response.headers['Cache-Control'] = 'no-store'

    return response

# обновляет экран создателя
@bp.route('/quizzes/<int:quiz_id>')
@login_required
def creator_state(quiz_id):
    quiz = owned_quiz(quiz_id)

    participants = connected_players(get_db().cursor(), quiz_id)

    question = None
    answers = []
    votes = {}
    if quiz['STATUS'] in ('question', 'reveal'):
        cursor = get_db().cursor()
        cursor.execute(
            'SELECT * FROM QUESTIONS WHERE ID=? AND QUIZ_ID=?',
            (quiz['CURRENT_QUESTION_ID'], quiz_id),
        )
        row = cursor.fetchonemap()
        if row is not None:
            question = dict(row.items())
            question['QUESTION_TYPE'] = question['QUESTION_TYPE'].strip()
            cursor.execute(
                'SELECT * FROM ANSWERS WHERE QUESTION_ID=? ORDER BY ANSWER_ORDER, ID',
                (question['ID'],),
            )
            answers = []
            for row in cursor.fetchallmap():
                answers.append(dict(row.items()))
            if quiz['STATUS'] == 'reveal' and question['QUESTION_TYPE'] == 'Голосование':
                cursor.execute(
                    'SELECT ANSWER_ID, COUNT(*) FROM PLAYER_RESPONSES R JOIN RESPONSE_CHOICES C ON C.RESPONSE_ID=R.ID '
                    'WHERE QUESTION_ID=? AND ANSWER_ID IS NOT NULL GROUP BY ANSWER_ID',
                    (question['ID'],),
                )
                votes = dict(cursor.fetchall())

    if quiz['STATUS'] == 'finished':
        players = ranking(get_db().cursor(), quiz_id)
    else:
        players = []

    rating_pending = False
    for player in players:
        if player['PENDING']:
            rating_pending = True
            break

    return state_response({
        'participants_html': render_template(
            'quiz/participants.html', participants=participants,
        ),
        'status': quiz['STATUS'],
        'remaining_ms': quiz.get('REMAINING_MS'),
        'question_id': quiz.get('CURRENT_QUESTION_ID'),
        'html': render_template(
            'quiz/live_question.html', quiz=quiz, question=question,
            answers=answers, votes=votes, players=players,
            rating_pending=rating_pending,
        ),
    })

# обновляет экран игрока
@bp.route('/player')
def player_state():
    player = _current_player(get_db().cursor())

    if player is None:
        response = jsonify(
            error='Подключение не найдено. Войдите заново.'
        )
        response.status_code = 401
        response.headers['Cache-Control'] = 'no-store'

        return response

    return state_response(player_data(player))
