# управление викторинами

import io
import re
import secrets
from datetime import datetime
from pathlib import Path

import fdb
import qrcode
import qrcode.image.svg
from PIL import Image, UnidentifiedImageError
from flask import (
    Blueprint, abort, current_app, flash, g, redirect,
    render_template, request, send_file, send_from_directory, url_for,
)

from my_quiz.auth import login_required
from my_quiz.db import get_db
from my_quiz.rewards import save_rewards
from my_quiz.presence import connected_players
from my_quiz.game import (
    begin_game, clear_game, clear_players, refresh_game,
)
from my_quiz.security import check_csrf

bp = Blueprint('quiz', __name__, url_prefix='/quizzes')

# создаёт папку обложек
def cover_directory():
    directory = Path(
        current_app.config.get(
            'UPLOAD_FOLDER',
            Path(current_app.instance_path) / 'uploads' / 'covers',
        )
    )

    directory.mkdir(parents=True, exist_ok=True)

    return directory

# проверяет и сохраняет обложку
def save_cover():
    uploaded = request.files.get('cover')

    if uploaded is None or not uploaded.filename:
        return None

    data = uploaded.read(5 * 1024 * 1024 + 1)

    if len(data) > 5 * 1024 * 1024:
        raise ValueError(
            'Обложка должна быть не больше 5 МБ.'
        )

    try:
        # проверка формата, размера и целостности изображения
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format not in ('PNG', 'JPEG'):
                raise ValueError(
                    'Разрешены только PNG и JPEG.'
                )

            if picture.width * picture.height > 16_000_000:
                raise ValueError(
                    'Обложка должна содержать не более '
                    '16 миллионов пикселей.'
                )

            picture.verify()

        filename = secrets.token_hex(16) + '.jpg'

        with Image.open(io.BytesIO(data)) as picture:
            picture.convert('RGB').save(
                cover_directory() / filename,
                'JPEG',
                quality=90,
            )

    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
    ):
        raise ValueError(
            'Не удалось прочитать изображение PNG/JPEG.'
        )

    return 'uploads/covers/' + filename

# удаляет файл обложки
def remove_cover(path):
    if path and re.fullmatch(
        r'uploads/covers/[0-9a-f]{32}\.jpg',
        path,
    ):
        (cover_directory() / Path(path).name).unlink(
            missing_ok=True
        )

# находит викторину создателя
def owned_quiz(quiz_id):
    cursor = get_db().cursor()

    cursor.execute(
        '''SELECT * FROM QUIZZES
           WHERE ID=? AND CREATOR_ID=?''',
        (quiz_id, g.user['ID']),
    )
    quiz = cursor.fetchonemap()

    if quiz is None:
        abort(404)

    quiz = dict(quiz.items())
    refresh_game(quiz)

    return quiz

# проверяет настройки формы
def read_settings():
    form = request.form

    title = form.get('title', '').strip()
    description = form.get('description', '').strip()

    if not title or len(title) > 150 or len(description) > 800:
        raise ValueError(
            'Название: от 1 до 150 символов; описание: до 800.'
        )

    start_mode = form.get('start_mode', '')
    scoring_mode = form.get('scoring_mode', '')

    if start_mode not in ('manual', 'scheduled'):
        raise ValueError('Выберите способ запуска.')

    if scoring_mode not in ('fixed', 'speed'):
        raise ValueError(
            'Выберите способ начисления очков.'
        )

    # проверка даты для запуска по расписанию
    start_date = None

    if start_mode == 'scheduled':
        try:
            start_date = datetime.strptime(
                form.get('start_date', ''),
                '%Y-%m-%dT%H:%M',
            )
        except ValueError:
            raise ValueError(
                'Укажите дату и время запланированного запуска.'
            )

        if start_date <= datetime.now():
            raise ValueError(
                'Планируемое время должно быть в будущем '
                '(время сервера).'
            )

    # проверка длительности этапов игры
    values = []

    for key, label, minimum in (
        ('countdown_seconds', 'Обратный отсчёт', 0),
        ('timer', 'Время ответа', 1),
        ('reveal_time_seconds', 'Показ результата', 0),
    ):
        try:
            value = int(form.get(key, ''))
        except ValueError:
            raise ValueError(
                f'{label}: введите целое число секунд.'
            )

        if not minimum <= value <= 3600:
            raise ValueError(
                f'{label}: допустимо от {minimum} до 3600 секунд.'
            )

        values.append(value)

    return (
        title,
        description or None,
        start_mode,
        start_date,
        values[0],
        values[1],
        values[2],
        scoring_mode,
        form.get('show_leaderboard') == 'on',
    )

# выбирает состояние после сохранения
def settings_status(start_mode, previous='draft'):
    if start_mode == 'scheduled':
        if previous == 'finished':
            raise ValueError(
                'Сначала подготовьте повторную игру, затем задайте расписание.'
            )
        return 'waiting'
    if previous == 'finished':
        return 'finished'
    else:
        return 'draft'


# показывает викторины создателя
@bp.route('/')
@login_required
def index():
    cursor = get_db().cursor()

    cursor.execute(
        '''SELECT * FROM QUIZZES
           WHERE CREATOR_ID=?
           ORDER BY ID DESC''',
        (g.user['ID'],),
    )
    quizzes = cursor.fetchallmap()

    return render_template(
        'quiz/index.html',
        quizzes=quizzes,
    )

# создаёт викторину
@bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    if request.method == 'POST':
        check_csrf()
        cover = None

        try:
            values = read_settings()
            status = settings_status(values[2])
            cover = save_cover()

        except ValueError as error:
            flash(str(error).rstrip('.'))

        else:
            db = get_db()
            cursor = db.cursor()

            try:
                # подбор свободного шестизначного кода
                for attempt in range(10):
                    pin = f'{secrets.randbelow(1_000_000):06d}'

                    cursor.execute(
                        'SELECT ID FROM QUIZZES WHERE PIN_CODE=?',
                        (pin,),
                    )

                    if cursor.fetchone() is not None:
                        continue

                    try:
                        cursor.execute(
                            '''INSERT INTO QUIZZES
                               (CREATOR_ID, TITLE, DESCRIPTION,
                                START_MODE, START_DATE,
                                COUNTDOWN_SECONDS, TIMER,
                                REVEAL_TIME_SECONDS, SCORING_MODE,
                                SHOW_LEADERBOARD, PIN_CODE,
                                COVER_PATH, CREATED_AT, STATUS)
                               VALUES (
                                   ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                                   CURRENT_TIMESTAMP, ?
                               )
                               RETURNING ID''',
                            [g.user['ID']] + list(values) + [pin, cover, status],
                        )

                        quiz_id = cursor.fetchone()[0]
                        db.commit()
                        break

                    except fdb.IntegrityError as error:
                        db.rollback()

                        if (
                            len(error.args) < 3
                            or error.args[2] != 335544665
                            or attempt == 9
                        ):
                            raise

                else:
                    raise ValueError(
                        'Не удалось подобрать PIN. Повторите сохранение.'
                    )

            except (fdb.DatabaseError, ValueError):
                db.rollback()
                remove_cover(cover)
                raise

            flash('Викторина создана')

            return redirect(
                url_for('quiz.invite', quiz_id=quiz_id)
            )

    return render_template(
        'quiz/form.html',
        default_start=datetime.now().strftime('%Y-%m-%dT%H:%M'),
        quiz=None,
    )

# сохраняет настройки викторины
@bp.route('/<int:quiz_id>/edit',


methods=['GET', 'POST'])
@login_required
def edit(quiz_id):
    quiz = owned_quiz(quiz_id)

    if not (
        quiz['STATUS'] in ('draft', 'finished')
        or (quiz['STATUS'] == 'waiting'
            and quiz['START_MODE'].strip() == 'scheduled')
    ):
        abort(
            409,
            'Сначала завершите игру или закройте вход участников.',
        )

    if request.method == 'POST':
        check_csrf()
        cover = None

        try:
            values = read_settings()
            status = settings_status(values[2], quiz['STATUS'])
            cover = save_cover()

        except ValueError as error:
            flash(str(error).rstrip('.'))

        else:
            db = get_db()

            try:
                cursor = db.cursor()

                cursor.execute(
                    '''UPDATE QUIZZES SET
                       TITLE=?, DESCRIPTION=?,
                       START_MODE=?, START_DATE=?,
                       COUNTDOWN_SECONDS=?, TIMER=?,
                       REVEAL_TIME_SECONDS=?, SCORING_MODE=?,
                       SHOW_LEADERBOARD=?, COVER_PATH=?, STATUS=?
                       WHERE ID=? AND CREATOR_ID=?
                       AND (STATUS IN ('draft', 'finished')
                            OR (STATUS='waiting' AND START_MODE='scheduled'))''',
                    list(values) + [
                        cover or quiz['COVER_PATH'],
                        status,
                        quiz_id,
                        g.user['ID'],
                    ],
                )

                if cursor.rowcount != 1:
                    db.rollback()
                    remove_cover(cover)

                    abort(
                        409,
                        'Состояние викторины изменилось. '
                        'Обновите страницу.',
                    )

                db.commit()

            except fdb.DatabaseError:
                db.rollback()
                remove_cover(cover)
                raise

            # удаление прежней обложки после успешной замены
            if cover:
                remove_cover(quiz['COVER_PATH'])

            flash('Изменения сохранены')

            return redirect(
                url_for('quiz.invite', quiz_id=quiz_id)
            )

    return render_template(
        'quiz/form.html',
        default_start=datetime.now().strftime('%Y-%m-%dT%H:%M'),
        quiz=quiz,
    )

# открывает страницу викторины
@bp.route('/<int:quiz_id>')
@login_required
def invite(quiz_id):
    quiz = owned_quiz(quiz_id)

    join_url = url_for(
        'participant.join',
        pin=quiz['PIN_CODE'],
        _external=True,
    )

    participants = connected_players(get_db().cursor(), quiz_id)

    return render_template(
        'quiz/invite.html',
        quiz=quiz,
        join_url=join_url,
        participants=participants,
    )

# создаёт код подключения
@bp.route('/<int:quiz_id>/qr.svg')
@login_required
def qr(quiz_id):
    quiz = owned_quiz(quiz_id)

    address = url_for(
        'participant.join',
        pin=quiz['PIN_CODE'],
        _external=True,
    )

    picture = qrcode.make(
        address,
        image_factory=qrcode.image.svg.SvgPathImage,
    )

    output = io.BytesIO()
    picture.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype='image/svg+xml',
    )

# показывает обложку
@bp.route('/covers/<filename>')
def cover(filename):
    if not re.fullmatch(r'[0-9a-f]{32}\.jpg', filename):
        abort(404)

    return send_from_directory(
        cover_directory(),
        filename,
    )

# управляет запуском и входом игроков
@bp.route('/<int:quiz_id>/admission', methods=['POST'])
@login_required
def admission(quiz_id):
    check_csrf()

    db = get_db()
    cursor = db.cursor()

    cursor.execute(
        '''SELECT * FROM QUIZZES
           WHERE ID=? AND CREATOR_ID=? WITH LOCK''',
        (quiz_id, g.user['ID']),
    )
    quiz = cursor.fetchonemap()

    if quiz is None:
        abort(404)

    quiz = dict(quiz.items())
    action = request.form.get('action')

    try:
        refresh_game(quiz)

        if action == 'open' and quiz['STATUS'] == 'draft':
            status = 'waiting'

        elif action == 'close' and quiz['STATUS'] == 'waiting':
            status = 'draft'

        elif action == 'start' and quiz['STATUS'] == 'waiting':
            begin_game(quiz)
            db.commit()


            return redirect(
                url_for('quiz.invite', quiz_id=quiz_id)
            )

        elif action == 'finish' and quiz['STATUS'] in (
            'waiting',
            'countdown',
            'question',
            'reveal',
        ):
            status = 'finished'
            save_rewards(cursor, quiz_id)

        elif action == 'reset' and quiz['STATUS'] == 'finished':
            if request.form.get('confirm') != 'yes':
                abort(
                    400,
                    'Подтвердите удаление прежних участников и ответов.',
                )

            # очистка участников и ответов перед повторной игрой
            clear_players(cursor, quiz_id)

            # сброс прежнего расписания
            cursor.execute(
                '''UPDATE QUIZZES
                   SET START_MODE='manual', START_DATE=NULL
                   WHERE ID=?''',
                (quiz_id,),
            )

            status = 'draft'

        else:
            abort(
                409,
                'Недопустимое изменение состояния. Обновите страницу.',
            )

        cursor.execute(
            'UPDATE QUIZZES SET STATUS=? WHERE ID=?',
            (status, quiz_id),
        )

        db.commit()
        clear_game(quiz_id)

    except ValueError as error:
        db.rollback()
        flash(str(error).rstrip('.'))

    except fdb.DatabaseError:
        db.rollback()
        raise

    return redirect(
        url_for('quiz.invite', quiz_id=quiz_id)
    )

# удаляет викторину и её данные
@bp.route('/<int:quiz_id>/delete', methods=['GET', 'POST'])
@login_required
def delete(quiz_id):
    quiz = owned_quiz(quiz_id)

    if request.method == 'POST':
        check_csrf()

        if request.form.get('confirm') != 'yes':
            abort(400, 'Подтвердите удаление.')

        db = get_db()

        try:
            cursor = db.cursor()

            # удаление разрешено только вне активной игры
            cursor.execute(
                '''SELECT STATUS FROM QUIZZES
                   WHERE ID=? AND CREATOR_ID=? WITH LOCK''',
                (quiz_id, g.user['ID']),
            )
            row = cursor.fetchone()

            if row is None or row[0].strip() not in (
                'draft',
                'finished',
            ):
                db.rollback()

                abort(
                    409,
                    'Сначала завершите игру '
                    'или закройте вход участников.',
                )

            clear_players(cursor, quiz_id)

            # сначала удаляем связанные записи
            cursor.execute(
                '''DELETE FROM ANSWERS
                   WHERE QUESTION_ID IN (
                       SELECT ID FROM QUESTIONS WHERE QUIZ_ID=?
                   )''',
                (quiz_id,),
            )

            cursor.execute(
                'DELETE FROM QUESTIONS WHERE QUIZ_ID=?',
                (quiz_id,),
            )

            cursor.execute(
                'DELETE FROM QUIZZES WHERE ID=? AND CREATOR_ID=?',
                (quiz_id, g.user['ID']),
            )

            db.commit()

        except fdb.DatabaseError:
            db.rollback()
            raise

        # удаление файлов викторины после удаления данных
        clear_game(quiz_id)
        remove_cover(quiz['COVER_PATH'])

        flash('Викторина удалена')

        return redirect(url_for('quiz.index'))

    return render_template(
        'quiz/delete.html',
        quiz=quiz,
    )
