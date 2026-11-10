# фоновая проверка расписания

import fcntl
from datetime import datetime
from pathlib import Path
from threading import Event

import click

from my_quiz.db import get_db
from my_quiz.game import refresh_game


# находит игры для обновления
def pending_games(app):
    with app.app_context():
        db = get_db()
        try:
            cursor = db.cursor()
            cursor.execute(
                '''SELECT ID FROM QUIZZES
                   WHERE (STATUS='waiting' AND START_MODE='scheduled'
                          AND START_DATE IS NOT NULL AND START_DATE<=?)
                      OR STATUS IN ('countdown', 'question', 'reveal')
                   ORDER BY ID''',
                (datetime.now(),),
            )
            ids = []
            for row in cursor.fetchall():
                ids.append(row[0])
            db.commit()
            return ids
        except Exception:
            db.rollback()
            raise


# обновляет найденные игры
def run_tick(app):
    ids = pending_games(app)
    for quiz_id in ids:
        with app.app_context():
            db = None
            try:
                db = get_db()
                # refresh_game повторно читает и блокирует запись игры
                refresh_game({'ID': quiz_id})
                db.commit()
            except Exception:
                if db is not None:
                    db.rollback()
                app.logger.exception(
                    'Не удалось обновить викторину %s по расписанию',
                    quiz_id,
                )


# добавляет команду планировщика
def init_app(app):
    # проверяет расписание в фоне
    @app.cli.command('scheduler')
    @click.option('--once', is_flag=True, help='Проверить расписание один раз.')
    def scheduler_command(once):
        directory = Path(app.instance_path)
        directory.mkdir(parents=True, exist_ok=True)

        # в одной папке instance может работать только один планировщик
        with (directory / 'scheduler.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise click.ClickException(
                    'Планировщик уже запущен для этой папки instance.'
                )

            click.echo('Планировщик запущен. Проверка расписания раз в секунду.')
            stop = Event()
            try:
                while True:
                    try:
                        run_tick(app)
                    except Exception:
                        if once:
                            raise
                        app.logger.exception('Ошибка проверки расписания')
                        if stop.wait(5):
                            break
                    if once or stop.wait(1):
                        break
            except KeyboardInterrupt:
                click.echo('Планировщик остановлен.')

