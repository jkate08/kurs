# редактор вопросов и вариантов

import hashlib
import json

import fdb
from flask import (
    Blueprint, abort, g,
    render_template, request,
)

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.game import refresh_game
from my_quiz.security import check_csrf

bp = Blueprint('questions', __name__, url_prefix='/quizzes')

TYPES = (
    'Обычный',
    'Множественный',
    'Открытый',
    'Голосование',
)

# собирает вопрос и варианты из формы
def read_form(prefix):
    form = request.form
    texts = form.getlist(prefix + 'answer_text')
    explanations = form.getlist(prefix + 'answer_explanation')
    correct = form.getlist(prefix + 'correct')
    answers = []

    for i, text in enumerate(texts):
        explanation = ''

        if i < len(explanations):
            explanation = explanations[i].strip()

        answers.append({
            'ANSWER_TEXT': text.strip(),
            'EXPLANATION': explanation,
            'IS_CORRECT': str(i) in correct,
        })

    return {
        'QUESTION_TEXT': form.get(prefix + 'question_text', '').strip(),
        'QUESTION_TYPE': form.get(prefix + 'question_type', ''),
        'POINTS': form.get(prefix + 'points', ''),
        'QUESTION_ORDER': form.get(prefix + 'question_order', ''),
        'EXPLANATION': form.get(prefix + 'explanation', '').strip(),
        'answers': answers,
    }

# проверяет данные вопроса
def validate(question):
    kind = question['QUESTION_TYPE']

    if kind not in TYPES:
        raise ValueError('Выберите тип вопроса')

    if not 1 <= len(question['QUESTION_TEXT']) <= 500:
        raise ValueError(
            'Текст вопроса должен содержать от 1 до 500 символов.'
        )

    if len(question['EXPLANATION']) > 2000:
        raise ValueError(
            'Пояснение вопроса должно быть не длиннее 2000 символов.'
        )

    # проверка числовых полей
    try:
        points = int(question['POINTS'])
        order = int(question['QUESTION_ORDER'])
    except ValueError:
        raise ValueError(
            'Очки и порядок должны быть целыми числами.'
        )

    if not 0 <= points <= 2147483647:
        raise ValueError(
            'Очки должны быть от 0 до 2147483647.'
        )

    if not 1 <= order <= 2147483647:
        raise ValueError(
            'Порядок должен быть от 1 до 2147483647.'
        )

    question['POINTS'] = points
    question['QUESTION_ORDER'] = order

    # у открытого вопроса нет готовых вариантов
    if kind == 'Открытый':
        question['answers'] = []
        return

    if not 2 <= len(question['answers']) <= 20:
        raise ValueError(
            'Добавьте от 2 до 20 вариантов ответа.'
        )

    for answer in question['answers']:
        if not 1 <= len(answer['ANSWER_TEXT']) <= 200:
            raise ValueError(
                'Каждый вариант должен содержать от 1 до 200 символов.'
            )

        if len(answer['EXPLANATION']) > 500:
            raise ValueError(
                'Пояснение варианта должно быть не длиннее 500 символов.'
            )

    # проверка количества правильных вариантов
    correct_count = 0
    for answer in question['answers']:
        correct_count += answer['IS_CORRECT']

    if kind == 'Обычный' and correct_count != 1:
        raise ValueError(
            'Для обычного вопроса отметьте один правильный вариант.'
        )

    if kind == 'Множественный' and correct_count < 1:
        raise ValueError(
            'Отметьте хотя бы один правильный вариант.'
        )

    if kind == 'Голосование':
        question['POINTS'] = 0

        for answer in question['answers']:
            answer['IS_CORRECT'] = False

# загружает вопросы и варианты
def load_questions(cursor, quiz_id):
    cursor.execute(
        '''SELECT * FROM QUESTIONS
           WHERE QUIZ_ID=?
           ORDER BY QUESTION_ORDER, ID''',
        (quiz_id,),
    )
    questions = []
    for row in cursor.fetchallmap():
        questions.append(dict(row.items()))

    for question in questions:
        cursor.execute(
            '''SELECT * FROM ANSWERS
               WHERE QUESTION_ID=?


ORDER BY ANSWER_ORDER, ID''',
            (question['ID'],),
        )
        question['answers'] = []
        for row in cursor.fetchallmap():
            question['answers'].append(dict(row.items()))

    return questions

# замечает изменения из другой вкладки
def question_revision(questions):
    return hashlib.sha256(
        json.dumps(questions, sort_keys=True, default=str).encode()
    ).hexdigest()

# добавляет изменяет и удаляет вопросы
@bp.route('/<int:quiz_id>/questions', methods=['GET', 'POST'])
@login_required
def editor(quiz_id):
    db = get_db()
    cursor = db.cursor()

    # проверка принадлежности викторины создателю
    sql = 'SELECT * FROM QUIZZES WHERE ID=? AND CREATOR_ID=?'

    if request.method == 'POST':
        check_csrf()
        sql += ' WITH LOCK'

    cursor.execute(sql, (quiz_id, g.user['ID']))
    row = cursor.fetchonemap()

    if row is None:
        abort(404)

    quiz = dict(row.items())
    refresh_game(quiz)

    # редактирование закрыто, если уже сохранены ответы игроков
    cursor.execute(
        '''SELECT COUNT(*) FROM PLAYER_RESPONSES
           WHERE QUESTION_ID IN (
               SELECT ID FROM QUESTIONS WHERE QUIZ_ID=?
           )''',
        (quiz_id,),
    )
    has_answers = cursor.fetchone()[0] > 0

    editable = (
        (
            quiz['STATUS'].strip() in ('draft', 'finished')
            or (quiz['STATUS'].strip() == 'waiting'
                and quiz['START_MODE'].strip() == 'scheduled')
        )
        and not has_answers
    )

    questions = load_questions(cursor, quiz_id)
    revision = question_revision(questions)

    if request.method == 'POST':
        if not editable:
            abort(409, 'Редактирование этой викторины закрыто.')

        if request.form.get('revision') != revision:
            return {'error': 'Вопросы изменились. Откройте редактор в новой вкладке, чтобы сверить изменения.'}, 409

        existing = {question['ID'] for question in questions}
        retained = set()
        drafts = []
        try:
            question_ids = request.form.getlist('question_id')
            if request.form.get('count') != str(len(question_ids)):
                abort(400)
            for index, value in enumerate(question_ids):
                question_id = int(value) if value else None
                if value and (question_id not in existing or question_id in retained):
                    abort(400)
                if value:
                    retained.add(question_id)
                draft = read_form(f'{index}.')
                try:
                    validate(draft)
                except ValueError as error:
                    raise ValueError(f'Вопрос {index + 1}. {error}') from error
                drafts.append((question_id, draft))

            # удаление вопроса после удаления его вариантов
            for question_id in existing - retained:
                cursor.execute('DELETE FROM ANSWERS WHERE QUESTION_ID=?', (question_id,))
                cursor.execute('DELETE FROM QUESTIONS WHERE ID=? AND QUIZ_ID=?', (question_id, quiz_id))

            # сохранение текста и настроек вопроса
            saved_ids = []
            for question_id, draft in drafts:
                values = (draft['QUESTION_TYPE'], draft['QUESTION_TEXT'],
                          draft['POINTS'], draft['QUESTION_ORDER'], draft['EXPLANATION'] or None)
                if question_id is None:
                    cursor.execute(
                        '''INSERT INTO QUESTIONS
                           (QUESTION_TYPE, QUESTION_TEXT, POINTS, QUESTION_ORDER, EXPLANATION, QUIZ_ID)
                           VALUES (?, ?, ?, ?, ?, ?) RETURNING ID''',
                        values + (quiz_id,),
                    )
                    question_id = cursor.fetchone()[0]
                else:
                    cursor.execute(
                        '''UPDATE QUESTIONS SET QUESTION_TYPE=?, QUESTION_TEXT=?,
                           POINTS=?, QUESTION_ORDER=?, EXPLANATION=? WHERE ID=? AND QUIZ_ID=?''',
                        values + (question_id, quiz_id),
                    )
                    cursor.execute('DELETE FROM ANSWERS WHERE QUESTION_ID=?', (question_id,))

                saved_ids.append(question_id)

                # запись обновлённого списка вариантов
                for order, answer in enumerate(draft['answers'], 1):
                    cursor.execute(
                        '''INSERT INTO ANSWERS
                           (QUESTION_ID, ANSWER_TEXT, IS_CORRECT, ANSWER_ORDER, EXPLANATION)
                           VALUES (?, ?, ?, ?, ?)''',
                        (question_id, answer['ANSWER_TEXT'], answer['IS_CORRECT'],
                         order, answer['EXPLANATION'] or None),
                    )

            revision = question_revision(load_questions(cursor, quiz_id))
            db.commit()
            return {'saved': True, 'revision': revision, 'ids': saved_ids}

        except ValueError as error:
            db.rollback()
            return {'error': str(error)}, 400

        except fdb.DatabaseError:
            db.rollback()
            raise

    return render_template(
        'questions/editor.html',
        quiz=quiz,
        questions=questions,
        editable=editable,
        types=TYPES,
        revision=revision,
    )
