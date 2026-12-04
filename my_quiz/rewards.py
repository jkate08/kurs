# опыт и история прохождений

from flask import Blueprint, g, render_template

from my_quiz.auth import login_required
from my_quiz.db import get_db

bp = Blueprint('rewards', __name__)
BASE_XP = 10
MAX_BONUS_XP = 20
XP_TITLES = (
    (0, 'Новичок'),
    (200, 'Участник'),
    (1500, 'Знаток'),
    (3000, 'Эксперт'),
    (6000, 'Мастер викторин'),
    (12000, 'Легенда викторин'),
)


# определяет звание и сколько опыта нужно до следующего
def get_xp_title(total_xp):
    title = XP_TITLES[0][1]
    for threshold, next_title in XP_TITLES[1:]:
        if total_xp < threshold:
            return title, next_title, threshold - total_xp
        title = next_title
    return title, None, 0


# считает опыт с округлением бонуса до целого
def calculate_xp(score, max_score):
    if max_score <= 0:
        return BASE_XP

    score = max(0, min(score, max_score))
    bonus = (MAX_BONUS_XP * score + max_score // 2) // max_score
    return BASE_XP + bonus


# пересчитывает очки и опыт в истории после проверки ответа
def update_reward(cursor, player_id, difference):
    cursor.execute(
        'SELECT SCORE, MAX_SCORE, XP FROM QUIZ_HISTORY WHERE PLAYER_ID=?',
        (player_id,),
    )
    reward = cursor.fetchone()
    if reward is None:
        return

    score, max_score, xp = reward
    score += difference
    if max_score is not None:
        xp = calculate_xp(score, max_score)

    cursor.execute(
        'UPDATE QUIZ_HISTORY SET SCORE=?, XP=? WHERE PLAYER_ID=?',
        (score, xp, player_id),
    )


# сохраняет результат и опыт при завершении игры
def save_rewards(cursor, quiz_id):
    cursor.execute(
        """SELECT POINTS
           FROM QUESTIONS WHERE QUIZ_ID=? AND QUESTION_TYPE <> ?""",
        (quiz_id, 'Голосование'),
    )
    # складывает очки в Python чтобы драйверу не пришлось читать INT128
    max_score = sum(points or 0 for (points,) in cursor.fetchall())

    cursor.execute(
        '''SELECT P.ID, P.ACCOUNT_ID, Q.TITLE, COALESCE(P.TOTAL_SCORE, 0)
           FROM PLAYERS P
           JOIN QUIZZES Q ON Q.ID=P.QUIZ_ID
           WHERE P.QUIZ_ID=? AND P.ACCOUNT_ID IS NOT NULL
             AND EXISTS (
                 SELECT 1 FROM PLAYER_RESPONSES A WHERE A.PLAYER_ID=P.ID
             )
             AND NOT EXISTS (
                 SELECT 1 FROM QUIZ_HISTORY H WHERE H.PLAYER_ID=P.ID
             )''',
        (quiz_id,),
    )
    results = cursor.fetchall()
    for player_id, account_id, title, score in results:
        cursor.execute(
            '''INSERT INTO QUIZ_HISTORY
               (PLAYER_ID, ACCOUNT_ID, QUIZ_TITLE, FINISHED_AT, SCORE, XP, MAX_SCORE)
               VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?)''',
            (player_id, account_id, title, score, calculate_xp(score, max_score), max_score),
        )


# показывает историю текущего аккаунта
@bp.route('/profile')
@login_required
def profile():
    cursor = get_db().cursor()
    cursor.execute(
        '''SELECT QUIZ_TITLE, FINISHED_AT, SCORE, XP FROM QUIZ_HISTORY
           WHERE ACCOUNT_ID=? ORDER BY FINISHED_AT DESC, PLAYER_ID DESC''',
        (g.user['ID'],),
    )
    results = cursor.fetchallmap()
    total_xp = 0
    for result in results:
        total_xp += result['XP']
    title, next_title, xp_left = get_xp_title(total_xp)
    return render_template(
        'auth/profile.html',
        results=results,
        total_xp=total_xp,
        title=title,
        next_title=next_title,
        xp_left=xp_left,
    )
