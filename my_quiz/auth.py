from functools import wraps

import fdb
from flask import (
    Blueprint, flash, g, redirect, render_template,
    request, session, url_for,
)
from werkzeug.security import (
    check_password_hash,
    generate_password_hash,
)

from my_quiz.db import get_db
from my_quiz.security import check_csrf

bp = Blueprint('auth', __name__, url_prefix='/auth')

# определяет вошедшего создателя перед обработкой запроса
@bp.before_app_request
def load_logged_in_user():
    g.user = None
    user_id = session.get('user_id')

    if user_id is not None:
        cursor = get_db().cursor()

        cursor.execute(
            'SELECT ID, EMAIL, FIRST_NAME FROM CREATORS WHERE ID=?',
            (user_id,),
        )

        g.user = cursor.fetchonemap()

# проверяет данные регистрации и создаёт аккаунт создателя
@bp.route('/register', methods=['GET', 'POST'])
def register():
    if g.user is not None:
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        check_csrf()

        # данные из формы регистрации
        last_name = request.form.get('last_name', '').strip()
        first_name = request.form.get('first_name', '').strip()
        middle_name = request.form.get('middle_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        error = None

        # проверка заполнения полей
        if not last_name or not first_name:
            error = 'Введите фамилию и имя.'
        elif not email:
            error = 'Введите электронную почту.'
        elif '@' not in email:
            error = 'Проверьте электронную почту.'
        elif not password:
            error = 'Введите пароль.'
        elif max(
            len(last_name),
            len(first_name),
            len(middle_name),
            len(email),
        ) > 100:
            error = (
                'Поля ФИО и почты должны быть '
                'не длиннее 100 символов.'
            )

        if error is None:
            db = get_db()
            cursor = db.cursor()

            cursor.execute(
                'SELECT ID FROM CREATORS WHERE EMAIL=?',
                (email,),
            )

            if cursor.fetchone() is not None:
                error = 'Эта почта уже зарегистрирована.'
            else:
                # запись нового создателя с хэшем пароля
                try:
                    cursor.execute(
                        '''INSERT INTO CREATORS
                           (EMAIL, PASSWORD_HASH, LAST_NAME,
                            FIRST_NAME, MIDDLE_NAME)
                           VALUES (?, ?, ?, ?, ?)''',
                        (
                            email,
                            generate_password_hash(password),
                            last_name,
                            first_name,
                            middle_name or None,
                        ),
                    )

                    db.commit()

                except fdb.DatabaseError as exception:
                    db.rollback()

                    if (
                        len(exception.args) > 2
                        and exception.args[2] == 335544665
                    ):
                        error = (
                            'Не удалось создать запись: '
                            'такое значение уже существует.'
                        )
                    else:
                        raise

                else:
                    flash('Регистрация прошла успешно!')
                    return redirect(url_for('auth.login'))

        flash(error)

    return render_template('auth/register.html')

# проверяет почту и пароль и сохраняет вход в сессии
@bp.route('/login', methods=['GET', 'POST'])
def login():
    if g.user is not None:
        return redirect(url_for('quiz.index'))

    if request.method == 'POST':
        check_csrf()

        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        cursor = get_db().cursor()
        cursor.execute(
            'SELECT ID, PASSWORD_HASH FROM CREATORS WHERE EMAIL=?',
            (email,),
        )
        user = cursor.fetchone()

        if user is not None and check_password_hash(user[1], password):
            session.clear()
            session['user_id'] = user[0]

            return redirect(url_for('quiz.index'))

        flash('Неверная почта или пароль.')

    return render_template('auth/login.html')

# очищает сессию и возвращает на страницу входа
@bp.route('/logout', methods=['POST'])
def logout():
    check_csrf()
    session.clear()

    return redirect(url_for('auth.login'))

# добавляет проверку входа к страницам создателя
def login_required(view):
    # сохраняет имя исходного обработчика для flask
    @wraps(view)
    def wrapped_view(**kwargs):
        # перенаправляет на вход или открывает нужную страницу
        if g.user is None:
            return redirect(url_for('auth.login'))

        return view(**kwargs)

    return wrapped_view