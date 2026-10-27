import os

from flask import Flask, render_template

def create_app(test_config=None):
    instance_path = os.environ.get('MYQUIZ_INSTANCE_PATH')
    app = Flask(__name__, instance_relative_config=True, instance_path=instance_path)

    app.config.from_mapping(
        MAX_CONTENT_LENGTH=6 * 1024 * 1024
    )

    os.makedirs(app.instance_path, exist_ok=True)

    if test_config is None:
        config_path = os.environ.get('MYQUIZ_CONFIG')
        if config_path:
            app.config.from_pyfile(config_path)
        else:
            app.config.from_pyfile('config.py')
    else:
        app.config.update(test_config)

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
            'Неизвестное состояние'
        )

    if not app.config.get('SECRET_KEY'):
        raise RuntimeError('Задайте SECRET_KEY в конфигурации приложения.')

    from .security import csrf_token

    @app.context_processor
    def template_helpers():
        return {'csrf_token': csrf_token}

    @app.route('/')
    def home():
        return render_template('participant/join.html', pin='', player_name='', errors={})

    @app.errorhandler(413)
    def too_large(error):
        return render_template('error.html', message='Файл слишком большой. Выберите обложку PNG/JPEG до 5 МБ.'), 413


    from . import db
    db.init_app(app)

    from . import auth
    app.register_blueprint(auth.bp)

    from . import quiz
    app.register_blueprint(quiz.bp)

    from . import participant
    app.register_blueprint(participant.bp)

    @app.after_request
    def finish_transaction(response):
        from flask import g
        connection = g.get('db')
        if connection is not None:
            if response.status_code < 400:
                connection.commit()
            else:
                connection.rollback()
        return response
    from . import timer
    app.register_blueprint(timer.bp)

    from . import questions
    app.register_blueprint(questions.bp)

    return app
