# рейтинг и проверка ответов

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.quiz import owned_quiz
from my_quiz.security import check_csrf
from my_quiz.rewards import update_reward

bp = Blueprint('statistics', __name__, url_prefix='/quizzes')


# сортирует участников по результату
def ranking(cursor, quiz_id):
    cursor.execute(
        '''SELECT P.ID, P.PLAYER_NAME, P.TOTAL_SCORE, P.TOTAL_TIME_MS,
                  CASE WHEN P.ACCOUNT_ID=Q.CREATOR_ID THEN 1 ELSE 0 END AS IS_HOST,
                  (SELECT COUNT(*) FROM PLAYER_RESPONSES A
                   WHERE A.PLAYER_ID=P.ID AND A.AWARDED_POINTS IS NULL) AS PENDING
           FROM PLAYERS P JOIN QUIZZES Q ON Q.ID=P.QUIZ_ID WHERE P.QUIZ_ID=?
           ORDER BY COALESCE(P.TOTAL_SCORE, 0) DESC,
                    P.TOTAL_TIME_MS ASC NULLS LAST, P.ID''', (quiz_id,),
    )
    players = []
    for row in cursor.fetchallmap():
        players.append(dict(row.items()))
    previous = None
    place = 0
    for index, player in enumerate(players, 1):
        result = (player['TOTAL_SCORE'] or 0, player['TOTAL_TIME_MS'])
        if result != previous:
            place = index
        player['PLACE'] = place
        if player['TOTAL_TIME_MS'] is None:
            player['SECONDS'] = None
        else:
            player['SECONDS'] = round(player['TOTAL_TIME_MS'] / 1000, 3)
        previous = result
    return players


# собирает ответы участников
def answer_details(cursor, quiz_id):
    # нумерует все вопросы по месту в викторине без пропусков
    cursor.execute(
        'SELECT ID FROM QUESTIONS WHERE QUIZ_ID=? ORDER BY QUESTION_ORDER, ID',
        (quiz_id,),
    )
    numbers = {}
    for number, row in enumerate(cursor.fetchall(), 1):
        numbers[row[0]] = number
    cursor.execute(
        '''SELECT A.ID, A.PLAYER_ID, A.QUESTION_ID, A.ANSWER_TEXT,
                  A.AWARDED_POINTS, A.TIME_SPENT_MS, A.SUBMITTED_AT,
                  P.PLAYER_NAME, Q.QUESTION_TEXT, Q.QUESTION_TYPE,
                  Q.POINTS, Q.QUESTION_ORDER, V.ANSWER_TEXT AS OPTION_TEXT
           FROM PLAYER_RESPONSES A
           JOIN PLAYERS P ON P.ID=A.PLAYER_ID
           JOIN QUESTIONS Q ON Q.ID=A.QUESTION_ID
           LEFT JOIN RESPONSE_CHOICES C ON C.RESPONSE_ID=A.ID
           LEFT JOIN ANSWERS V ON V.ID=C.ANSWER_ID
           WHERE P.QUIZ_ID=? AND Q.QUIZ_ID=?
           ORDER BY P.ID, Q.QUESTION_ORDER, Q.ID, A.ID''',
        (quiz_id, quiz_id),
    )
    grouped = {}
    for row in cursor.fetchallmap():
        row = dict(row.items())
        key = (row['PLAYER_ID'], row['QUESTION_ID'])
        if key not in grouped:
            grouped[key] = row.copy()
            grouped[key]['OPTIONS'] = []
            grouped[key]['SCORE'] = 0
            grouped[key]['PENDING'] = False
        item = grouped[key]
        if row['OPTION_TEXT'] is not None:
            item['OPTIONS'].append(row['OPTION_TEXT'])
        item['SCORE'] = row['AWARDED_POINTS'] or 0
        if row['AWARDED_POINTS'] is None:
            item['PENDING'] = True
    for item in grouped.values():
        item['QUESTION_NUMBER'] = numbers[item['QUESTION_ID']]
        if item['TIME_SPENT_MS'] is None:
            item['SECONDS'] = None
        else:
            item['SECONDS'] = round(item['TIME_SPENT_MS'] / 1000, 3)
    return list(grouped.values())


# сохраняет оценку открытого ответа
def grade_answer(cursor, quiz_id, answer_id, points):
    cursor.execute(
        '''SELECT A.ID, A.PLAYER_ID, A.AWARDED_POINTS, Q.POINTS,
                  Q.QUESTION_TYPE
           FROM PLAYER_RESPONSES A
           JOIN PLAYERS P ON P.ID=A.PLAYER_ID
           JOIN QUESTIONS Q ON Q.ID=A.QUESTION_ID
           WHERE A.ID=? AND P.QUIZ_ID=? AND Q.QUIZ_ID=?''',
        (answer_id, quiz_id, quiz_id),
    )
    row = cursor.fetchonemap()
    if row is None:
        abort(404)
    if row['QUESTION_TYPE'].strip() != 'Открытый':
        raise ValueError('Вручную оцениваются только открытые ответы.')
    if not 0 <= points <= row['POINTS']:
        raise ValueError(f"Допустимо от 0 до {row['POINTS']} очков.")
    difference = points - (row['AWARDED_POINTS'] or 0)
    cursor.execute('UPDATE PLAYER_RESPONSES SET AWARDED_POINTS=? WHERE ID=?', (points, answer_id))
    cursor.execute(
        'UPDATE PLAYERS SET TOTAL_SCORE=COALESCE(TOTAL_SCORE, 0)+? WHERE ID=?',
        (difference, row['PLAYER_ID']),
    )

    # обновляет сохранённый результат после проверки ответа
    update_reward(cursor, row['PLAYER_ID'], difference)


# показывает статистику и принимает оценку
@bp.route('/<int:quiz_id>/statistics', methods=['GET', 'POST'])
@login_required
def index(quiz_id):
    quiz = owned_quiz(quiz_id)
    db = get_db()
    cursor = db.cursor()
    if request.method == 'POST':
        check_csrf()
        # owned_quiz блокирует викторину до конца транзакции
        if quiz['STATUS'] != 'finished':
            abort(409, 'Оценивать ответы можно после завершения игры.')
        try:
            try:
                answer_id = int(request.form.get('answer_id', ''))
                points = int(request.form.get('points', ''))
            except ValueError:
                raise ValueError('Введите целое количество очков.')
            grade_answer(cursor, quiz_id, answer_id, points)
            db.commit()
            flash('Оценка сохранена. Счёт и рейтинг обновлены')
        except ValueError as error:
            db.rollback()
            flash((str(error) or 'Введите целое количество очков.').rstrip('.'))
        return redirect(url_for('statistics.index', quiz_id=quiz_id))
    players = ranking(cursor, quiz_id)
    rating_pending = False
    for player in players:
        if player['PENDING']:
            rating_pending = True
            break

    return render_template(
        'quiz/statistics.html', quiz=quiz, players=players,
        details=answer_details(cursor, quiz_id),
        pending=rating_pending,
    )
