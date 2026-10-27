from flask import Blueprint, current_app, jsonify

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.gameplay import player_data
from my_quiz.participant import _current_player
from my_quiz.quiz import owned_quiz

bp = Blueprint('timer', __name__, url_prefix='/timer')


def state_response(data):
    data['label'] = current_app.jinja_env.filters['status_ru'](data['status'])
    response = jsonify(data)
    response.headers['Cache-Control'] = 'no-store'
    return response


@bp.route('/quizzes/<int:quiz_id>')
@login_required
def creator_state(quiz_id):
    quiz = owned_quiz(quiz_id)
    return state_response({'status': quiz['STATUS'], 'remaining_ms': quiz.get('REMAINING_MS')})


@bp.route('/player')
def player_state():
    player = _current_player(get_db().cursor())
    if player is None:
        response = jsonify(error='Подключение не найдено. Войдите заново.')
        response.status_code = 401
        response.headers['Cache-Control'] = 'no-store'
        return response
    return state_response(player_data(player))
