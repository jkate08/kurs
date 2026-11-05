import csv
import io

from flask import Blueprint, abort, flash, redirect, render_template, request, Response, url_for

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.quiz import owned_quiz
from my_quiz.security import check_csrf

bp = Blueprint('statistics', __name__, url_prefix='/quizzes')


# получает рейтинг с учётом очков, времени и непроверенных ответов
def ranking(cursor, quiz_id):
    cursor.execute(
        '''SELECT P.ID, P.PLAYER_NAME, P.TOTAL_SCORE, P.TOTAL_TIME_MS,
                  (SELECT COUNT(*) FROM PLAYER_ANSWERS A
                   WHERE A.PLAYER_ID=P.ID AND A.AWARDED_POINTS IS NULL) AS PENDING
           FROM PLAYERS P WHERE P.QUIZ_ID=?''', (quiz_id,),
    )
    players = [dict(row.items()) for row in cursor.fetchallmap()]
    players.sort(key=lambda p: (
        -(p['TOTAL_SCORE'] or 0),
        p['TOTAL_TIME_MS'] is None,
        p['TOTAL_TIME_MS'] or 0,
        p['ID'],
    ))
    previous = None
    place = 0
    for index, player in enumerate(players, 1):
        result = (player['TOTAL_SCORE'] or 0, player['TOTAL_TIME_MS'])
        if result != previous:
            place = index
        player['PLACE'] = place
        player['SECONDS'] = (
            None if player['TOTAL_TIME_MS'] is None
            else round(player['TOTAL_TIME_MS'] / 1000, 3)
        )
        previous = result
    return players


# собирает ответы по одному блоку на игрока и вопрос
def answer_details(cursor, quiz_id):
    # нумерует все вопросы по месту в викторине без пропусков
    cursor.execute(
        'SELECT ID FROM QUESTIONS WHERE QUIZ_ID=? ORDER BY QUESTION_ORDER, ID',
        (quiz_id,),
    )
    numbers = {row[0]: number for number, row in enumerate(cursor.fetchall(), 1)}
    cursor.execute(
        '''SELECT A.ID, A.PLAYER_ID, A.QUESTION_ID, A.ANSWER_TEXT,
                  A.AWARDED_POINTS, A.TIME_SPENT_MS, A.SUBMITTED_AT,
                  P.PLAYER_NAME, Q.QUESTION_TEXT, Q.QUESTION_TYPE,
                  Q.POINTS, Q.QUESTION_ORDER, V.ANSWER_TEXT AS OPTION_TEXT
           FROM PLAYER_ANSWERS A
           JOIN PLAYERS P ON P.ID=A.PLAYER_ID
           JOIN QUESTIONS Q ON Q.ID=A.QUESTION_ID
           LEFT JOIN ANSWERS V ON V.ID=A.ANSWER_ID
           WHERE P.QUIZ_ID=? AND Q.QUIZ_ID=?
           ORDER BY P.ID, Q.QUESTION_ORDER, Q.ID, A.ID''',
        (quiz_id, quiz_id),
    )
    grouped = {}
    for row in cursor.fetchallmap():
        row = dict(row.items())
        key = (row['PLAYER_ID'], row['QUESTION_ID'])
        if key not in grouped:
            grouped[key] = dict(row, OPTIONS=[], SCORE=0, PENDING=False)
        item = grouped[key]
        if row['OPTION_TEXT'] is not None:
            item['OPTIONS'].append(row['OPTION_TEXT'])
        item['SCORE'] += row['AWARDED_POINTS'] or 0
        item['PENDING'] |= row['AWARDED_POINTS'] is None
    for item in grouped.values():
        item['QUESTION_NUMBER'] = numbers[item['QUESTION_ID']]
        item['SECONDS'] = (
            None if item['TIME_SPENT_MS'] is None
            else round(item['TIME_SPENT_MS'] / 1000, 3)
        )
    return list(grouped.values())


# сохраняет ручную оценку без повторного начисления прежних очков
def grade_answer(cursor, quiz_id, answer_id, points):
    cursor.execute(
        '''SELECT A.ID, A.PLAYER_ID, A.AWARDED_POINTS, Q.POINTS,
                  Q.QUESTION_TYPE
           FROM PLAYER_ANSWERS A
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
    cursor.execute('UPDATE PLAYER_ANSWERS SET AWARDED_POINTS=? WHERE ID=?', (points, answer_id))
    cursor.execute(
        'UPDATE PLAYERS SET TOTAL_SCORE=COALESCE(TOTAL_SCORE, 0)+? WHERE ID=?',
        (difference, row['PLAYER_ID']),
    )


# показывает участников и ответы и принимает оценку после завершения игры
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
            flash('Оценка сохранена. Счёт и рейтинг обновлены.')
        except ValueError as error:
            db.rollback()
            flash(str(error) or 'Введите целое количество очков.')
        return redirect(url_for('statistics.index', quiz_id=quiz_id))
    players = ranking(cursor, quiz_id)
    return render_template(
        'quiz/statistics.html', quiz=quiz, players=players,
        details=answer_details(cursor, quiz_id),
        pending=any(p['PENDING'] for p in players),
    )


# выгружает рейтинг выбранной викторины в csv для открытия в таблицах
@bp.route('/<int:quiz_id>/statistics.csv')
@login_required
def export(quiz_id):
    quiz = owned_quiz(quiz_id)
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    writer.writerow(['PIN', 'Место', 'Игрок', 'Очки', 'Время, с', 'Ожидают проверки'])
    for player in ranking(get_db().cursor(), quiz_id):
        name = player['PLAYER_NAME']
        if name.lstrip().startswith(('=', '+', '-', '@')):
            name = "'" + name
        writer.writerow([
            quiz['PIN_CODE'], player['PLACE'], name,
            player['TOTAL_SCORE'] or 0,
            player['SECONDS'] if player['SECONDS'] is not None else 'Неизвестно',
            player['PENDING'],
        ])
    return Response(
        '\ufeff' + output.getvalue(),
        content_type='text/csv; charset=utf-8',
        headers={
            'Content-Disposition': f'attachment; filename="quiz-{quiz_id}-rating.csv"',
            'Cache-Control': 'no-store',
        },
    )
