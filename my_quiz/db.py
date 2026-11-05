import fdb
from flask import current_app, g

# открывает соединение с базой или возвращает уже открытое
def get_db():
    if 'db' not in g:
        g.db = fdb.connect(
            dsn=current_app.config['DATABASE'],
            user=current_app.config['USER'],
            password=current_app.config['PASSWORD'],
            fb_library_name=current_app.config['LIBRARY'],
            charset='UTF8',
        )

    return g.db

# сохраняет изменения после запроса или отменяет их при ошибке
def finish_transaction(response):
    db = g.get('db')

    if db is not None:
        if response.status_code < 400:
            db.commit()
        else:
            db.rollback()

    return response

# закрывает соединение с базой после завершения запроса
def close_db(error=None):
    db = g.pop('db', None)

    if db is not None:
        db.close()

# подключает обработчики сохранения и закрытия базы к приложению
def init_app(app):
    app.after_request(finish_transaction)
    app.teardown_appcontext(close_db)
