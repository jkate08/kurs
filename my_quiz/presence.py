# подключённые участники

from pathlib import Path
from time import time

from flask import current_app

# возвращает файл подключения участника
def player_path(player_id):
    directory = Path(current_app.instance_path) / 'players'
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f'{int(player_id)}.txt'

# проверяет выход участника
def has_left(player_id):
    path = player_path(player_id)
    return path.exists() and path.read_text(encoding='utf-8') == 'left'

# обновляет время подключения
def update_player(player_id):
    if has_left(player_id):
        return False
    resume_player(player_id)
    return True

# восстанавливает подключение зарегистрированного игрока
def resume_player(player_id):
    player_path(player_id).write_text(str(time()), encoding='utf-8')

# отмечает выход участника
def leave_player(player_id):
    player_path(player_id).write_text('left', encoding='utf-8')

# выбирает участников с действующим подключением
def connected_players(cursor, quiz_id):
    cursor.execute(
        'SELECT ID, PLAYER_NAME FROM PLAYERS WHERE QUIZ_ID=? ORDER BY ID',
        (quiz_id,),
    )
    players = []
    now = time()
    for row in cursor.fetchallmap():
        try:
            last_seen = float(player_path(row['ID']).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if now - last_seen <= 30:
            players.append(row)
    return players

