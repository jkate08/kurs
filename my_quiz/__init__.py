# настройка приложения

import os

from flask import Flask, g, render_template

# создаёт приложение и подключает разделы
def create_app(test_config=None):
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=os.environ.get('MYQUIZ_INSTANCE_PATH'),
    )

    app.config['MAX_CONTENT_LENGTH'] = 6 * 1024 * 1024
    os.makedirs(app.instance_path, exist_ok=True)

    if test_config is None:
        app.config.from_pyfile(
            os.environ.get('MYQUIZ_CONFIG') or 'config.py'
        )
    else:
        app.config.update(test_config)

    if not app.config.get('SECRET_KEY'):
        raise RuntimeError(
            'Задайте SECRET_KEY в конфигурации приложения.'
        )

    # переводит состояние игры
    @app.template_filter('status_ru')
    def status_ru(value):
        statuses = {
            'draft': 'Черновик',
            'waiting': 'Ожидание игроков',
            'countdown': 'Обратный отсчёт',
            'question': 'Приём ответов',
            'reveal': 'Показ результата вопроса',
            'finished': 'Завершена',
        }

        return statuses.get(
            str(value).strip(),
            'Неизвестное состояние',
        )

    from .security import csrf_token

    # передаёт токен в шаблоны
    @app.context_processor
    def template_helpers():
        return {'csrf_token': csrf_token}

    # открывает главную страницу
    @app.route('/')
    def home():
        return render_template(
            'participant/join.html',
            pin='',
            player_name=g.user['FIRST_NAME'] if g.user is not None else '',
            errors={},
        )

    # сообщает о большом файле
    @app.errorhandler(413)
    def too_large(error):
        message = (
            'Файл слишком большой. '
            'Выберите обложку PNG/JPEG до 5 МБ.'
        )

        return render_template(
            'error.html',
            message=message,
        ), 413

    # подключение базы и разделов приложения
    from . import auth, db, participant, questions, quiz, timer

    from . import rewards, statistics

    db.init_app(app)

    app.register_blueprint(auth.bp)
    app.register_blueprint(quiz.bp)
    app.register_blueprint(participant.bp)
    app.register_blueprint(timer.bp)
    app.register_blueprint(questions.bp)
    app.register_blueprint(statistics.bp)
    app.register_blueprint(rewards.bp)

    from . import scheduler

    scheduler.init_app(app)

    return app
