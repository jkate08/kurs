# редактор вопросов и вариантов

import fdb
from flask import (
    Blueprint, abort, flash, g, redirect,
    render_template, request, url_for,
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
def read_form():
    texts = request.form.getlist('answer_text')
    explanations = request.form.getlist('answer_explanation')
    correct = request.form.getlist('correct')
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
        'QUESTION_TEXT': request.form.get('question_text', '').strip(),
        'QUESTION_TYPE': request.form.get('question_type', ''),
        'POINTS': request.form.get('points', ''),
        'QUESTION_ORDER': request.form.get('question_order', ''),
        'EXPLANATION': request.form.get('explanation', '').strip(),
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
        '''SELECT COUNT(*) FROM PLAYER_ANSWERS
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

    draft = None
    question_id = None

    if request.method == 'POST':
        if not editable:
            db.rollback()

            abort(
                409,
                'Редактирование закрыто. Завершите игру '
                'и подготовьте повторную игру.',
            )

        action = request.form.get('action')

        try:
            # добавление вопроса с двумя начальными вариантами
            if action == 'add':
                cursor.execute(
                    '''SELECT MAX(QUESTION_ORDER)
                       FROM QUESTIONS WHERE QUIZ_ID=?''',
                    (quiz_id,),
                )
                order = (cursor.fetchone()[0] or 0) + 1

                if order > 2147483647:
                    raise ValueError(
                        'Уменьшите порядок последнего вопроса '
                        'перед добавлением нового.'
                    )

                cursor.execute(
                    '''INSERT INTO QUESTIONS
                       (QUIZ_ID, QUESTION_TYPE, QUESTION_TEXT,
                        POINTS, QUESTION_ORDER)
                       VALUES (?, ?, ?, ?, ?)
                       RETURNING ID''',
                    (
                        quiz_id,
                        'Обычный',
                        'Новый вопрос',
                        100,
                        order,
                    ),
                )
                question_id = cursor.fetchone()[0]

                for i in range(2):
                    cursor.execute(
                        '''INSERT INTO ANSWERS
                           (QUESTION_ID, ANSWER_TEXT,
                            IS_CORRECT, ANSWER_ORDER)
                           VALUES (?, ?, ?, ?)''',
                        (
                            question_id,
                            f'Вариант {i + 1}',
                            i == 0,
                            i + 1,
                        ),
                    )

            elif action in ('save', 'delete'):
                try:
                    question_id = int(
                        request.form.get('question_id', '')
                    )
                except ValueError:
                    abort(400)

                cursor.execute(
                    '''SELECT ID FROM QUESTIONS
                       WHERE ID=? AND QUIZ_ID=?''',
                    (question_id, quiz_id),
                )

                if cursor.fetchone() is None:
                    abort(404)

                # сохранение текста и настроек вопроса
                if action == 'save':
                    draft = read_form()
                    validate(draft)

                    cursor.execute(
                        '''UPDATE QUESTIONS SET
                           QUESTION_TYPE=?, QUESTION_TEXT=?,
                           POINTS=?, QUESTION_ORDER=?, EXPLANATION=?


WHERE ID=? AND QUIZ_ID=?''',
                        (
                            draft['QUESTION_TYPE'],
                            draft['QUESTION_TEXT'],
                            draft['POINTS'],
                            draft['QUESTION_ORDER'],
                            draft['EXPLANATION'] or None,
                            question_id,
                            quiz_id,
                        ),
                    )

                cursor.execute(
                    'DELETE FROM ANSWERS WHERE QUESTION_ID=?',
                    (question_id,),
                )

                if action == 'delete':
                    # удаление вопроса после удаления его вариантов
                    cursor.execute(
                        '''DELETE FROM QUESTIONS
                           WHERE ID=? AND QUIZ_ID=?''',
                        (question_id, quiz_id),
                    )

                else:
                    # запись обновлённого списка вариантов
                    for i, answer in enumerate(draft['answers'], 1):
                        cursor.execute(
                            '''INSERT INTO ANSWERS
                               (QUESTION_ID, ANSWER_TEXT, IS_CORRECT,
                                ANSWER_ORDER, EXPLANATION)
                               VALUES (?, ?, ?, ?, ?)''',
                            (
                                question_id,
                                answer['ANSWER_TEXT'],
                                answer['IS_CORRECT'],
                                i,
                                answer['EXPLANATION'] or None,
                            ),
                        )

            else:
                abort(400)

            db.commit()

            messages = {
                'add': 'Вопрос добавлен',
                'save': 'Вопрос сохранён',
                'delete': 'Вопрос удалён',
            }
            flash(messages[action].rstrip('.'))

            target = url_for(
                'questions.editor',
                quiz_id=quiz_id,
            )

            if action != 'delete':
                target += f'#question-{question_id}'

            return redirect(target)

        except ValueError as error:
            db.rollback()
            flash(str(error).rstrip('.'))

        except fdb.DatabaseError:
            db.rollback()
            raise

    questions = load_questions(cursor, quiz_id)

    # возвращение введённых данных при ошибке сохранения
    if draft is not None:
        for i, question in enumerate(questions):
            if question['ID'] == question_id:
                draft['ID'] = question_id
                questions[i] = draft
                break

    return render_template(
        'questions/editor.html',
        quiz=quiz,
        questions=questions,
        editable=editable,
        types=TYPES,
    )
