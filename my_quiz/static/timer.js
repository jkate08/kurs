const settings = document.getElementById('timer-settings');
const timer = document.getElementById('game-timer');
const value = document.getElementById('timer-value');
const error = document.getElementById('timer-error');

const messages = {
    draft: 'Организатор готовит викторину. Вход временно закрыт.',
    waiting: 'Ждём игроков, скоро начнём.',
    countdown: 'Приготовьтесь! Викторина скоро начнётся.',
    question: 'Идёт время ответа на вопрос.',
    reveal: 'Показ результата вопроса.',
    finished: 'Викторина завершена.'
};

let deadline = null;
let lastUpdate = null;
let stopped = false;

function drawTimer() {
    if (deadline === null) {
        timer.hidden = true;
        return;
    }

    if (lastUpdate !== null && performance.now() - lastUpdate > 10000) {
        timer.hidden = true;
        error.textContent = 'Нет свежих данных. Восстанавливаем соединение…';
        return;
    }

    timer.hidden = false;
    value.textContent = Math.max(
        0,
        Math.ceil((deadline - performance.now()) / 1000)
    );
}

function showControls(status) {
    document.querySelectorAll('[data-states]').forEach(element => {
        const visible = element.dataset.states.split(' ').includes(status);
        element.hidden = !visible;

        element.querySelectorAll('button, input').forEach(input => {
            input.disabled = !visible;
        });
    });
}

async function updateState() {
    if (stopped) return;

    const started = performance.now();

    try {
        const response = await fetch(settings.dataset.url, {
            cache: 'no-store',
            signal: AbortSignal.timeout(8000)
        });

        if (
            response.redirected ||
            response.status === 401 ||
            response.status === 404
        ) {
            stopped = true;
            deadline = null;
            error.textContent =
                'Подключение недоступно. Откройте главную страницу и войдите заново.';
            drawTimer();
            return;
        }

        if (!response.ok) {
            throw new Error('Не удалось получить состояние');
        }

        const data = await response.json();
        lastUpdate = performance.now();

        if (data.remaining_ms === null) {
            deadline = null;
        } else {
            const delay = (lastUpdate - started) / 2;
            deadline = lastUpdate + Math.max(0, data.remaining_ms - delay);
        }

        document.getElementById('game-status').textContent = data.label;

        const message = document.getElementById('game-message');
        if (message) {
            message.textContent = messages[data.status] || '';
        }

        settings.dataset.status = data.status;
        showControls(data.status);
        error.textContent = '';
        drawTimer();
    } catch (exception) {
        error.textContent =
            'Не удалось обновить таймер. Повторяем подключение…';
    } finally {
        if (!stopped) {
            setTimeout(updateState, 2000);
        }
    }
}

showControls(settings.dataset.status);
setInterval(drawTimer, 200);
updateState();