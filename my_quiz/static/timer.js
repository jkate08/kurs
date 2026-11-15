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

// обновляет таймер на экране
function drawTimer() {
    timer.hidden = true;

    if (deadline === null) {
        return;
    }

    if (
        lastUpdate !== null &&
        performance.now() - lastUpdate > 10000
    ) {
        error.textContent =
            'Нет свежих данных. Восстанавливаем соединение…';
        return;
    }

    timer.hidden = false;

    value.textContent = Math.max(
        0,
        Math.ceil((deadline - performance.now()) / 1000)
    );
}

// показывает доступные кнопки
function showControls(status) {
    for (const element of document.querySelectorAll('[data-states]')) {
        const visible = element.dataset.states
            .split(' ')
            .includes(status);

        element.hidden = !visible;
        if (element.tagName === 'BUTTON') {
            element.disabled = !visible;
        }

        for (const input of element.querySelectorAll('button, input')) {
            input.disabled = !visible;
        }
    }
}

// запрашивает состояние игры
async function updateState() {
    if (stopped) {
        return;
    }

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
                'Подключение недоступно. ' +
                'Откройте главную страницу и войдите заново.';

            drawTimer();
            return;
        }

        if (!response.ok) {
            throw new Error('Не удалось получить состояние');
        }

        const data = await response.json();

        lastUpdate = performance.now();
        deadline = null;

        if (data.remaining_ms !== null) {
            const delay = (lastUpdate - started) / 2;

            deadline = lastUpdate + Math.max(
                0,
                data.remaining_ms - delay
            );
        }

        document.getElementById('game-status').textContent =
            data.label;

        const message = document.getElementById('game-message');

        if (message) {
            message.textContent = messages[data.status] || '';
        }

        const participants = document.getElementById('quiz-participants');
        if (participants && participants.innerHTML !== data.participants_html) {
            participants.innerHTML = data.participants_html;
        }

        const screen = document.getElementById('creator-question-area');
        if (screen && typeof data.html === 'string' && screen.innerHTML !== data.html) {
            screen.innerHTML = data.html;
        }

        const timerLabel = document.getElementById('timer-label');
        if (timerLabel) {
            if (data.status === 'question') {
                timerLabel.textContent = 'На ответ осталось:';
            } else if (data.status === 'countdown') {
                timerLabel.textContent = 'До начала игры:';
            } else {
                timerLabel.textContent = 'До следующего этапа:';
            }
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
