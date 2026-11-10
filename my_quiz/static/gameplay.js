const settings = document.getElementById('timer-settings');
const area = document.getElementById('question-area');
const timer = document.getElementById('game-timer');
const value = document.getElementById('timer-value');
const error = document.getElementById('timer-error');
const answerError = document.getElementById('answer-error');

const messages = {
    draft: 'Организатор готовит викторину.',
    waiting: 'Ждём игроков, скоро начнём.',
    countdown: 'Приготовьтесь! Викторина скоро начнётся.',
    question: 'Идёт время ответа на вопрос.',
    reveal: 'Результат вопроса.',
    finished: 'Викторина завершена.'
};

let deadline = null;
let lastUpdate = null;
let key = '';
let status = '';
let busy = false;
let posting = false;
let stopped = false;
let nextUpdate = null;
let revision = 0;

// обновляет таймер на экране
function drawTimer() {
    const stale =
        lastUpdate === null ||
        performance.now() - lastUpdate > 10000;

    timer.hidden = deadline === null || stale;

    if (!timer.hidden) {
        value.textContent = Math.max(
            0,
            Math.ceil((deadline - performance.now()) / 1000)
        );
    }

    const form = document.getElementById('answer-form');

    if (form) {
        const disabled =
            form.dataset.saved === 'yes' ||
            posting ||
            stale ||
            status !== 'question' ||
            deadline === null ||
            performance.now() >= deadline;

        for (const field of form.querySelectorAll('input, textarea, button')) {
            field.disabled = disabled;
        }
    }
}

// запрашивает состояние игры
async function updateState() {
    if (busy || posting || stopped) return;

    clearTimeout(nextUpdate);
    busy = true;

    const requestRevision = revision;
    const started = performance.now();

    try {
        const response = await fetch(settings.dataset.url, {
            cache: 'no-store',
            signal: AbortSignal.timeout(8000)
        });

        if (requestRevision !== revision) return;

        if (
            response.redirected ||
            response.status === 401 ||
            response.status === 404
        ) {
            stopped = true;
            deadline = null;
            lastUpdate = null;

            error.textContent =
                'Подключение недоступно. Войдите в игру заново.';

            return;
        }

        if (!response.ok) {
            throw new Error();
        }

        const data = await response.json();

        if (requestRevision !== revision) return;

        lastUpdate = performance.now();

        if (data.remaining_ms === null) {
            deadline = null;
        } else {
            const delay = (lastUpdate - started) / 2;

            deadline = lastUpdate + Math.max(
                0,
                data.remaining_ms - delay
            );
        }

        status = data.status;

        document.getElementById('game-status').textContent = data.label;

        document.getElementById('game-message').textContent =
            messages[status] || '';

        document.getElementById('page-heading').textContent =
            status === 'finished'
                ? 'Результат викторины'
                : 'Викторина';

        document.getElementById('player-score').textContent =
            data.total_score;

        document.getElementById('player-time').textContent =
            data.total_time_seconds === null
                ? 'неизвестно'
                : data.total_time_seconds;

        document.getElementById('score-note').textContent =
            data.pending
                ? 'Результат предварительный: открытые ответы ожидают проверки.'
                : '';

        const nextKey =
            `${data.status}:${data.question_id}:${data.answered}`;

        if (key !== nextKey || status === 'reveal' || status === 'finished') {
            area.innerHTML = data.html;
            answerError.textContent = '';
            key = nextKey;
        }

        error.textContent = '';

    } catch (exception) {
        error.textContent =
            'Не удалось обновить игру. Восстанавливаем соединение…';

    } finally {
        busy = false;
        drawTimer();

        if (!stopped && !posting) {
            nextUpdate = setTimeout(updateState, 2000);
        }
    }
}

// отправка ответа

// обрабатывает отправку формы
area.addEventListener('submit', async function (event) {
    const form = event.target;

    if (form.id !== 'answer-form') return;

    event.preventDefault();

    if (posting) return;

    const data = new FormData(form);

    if (
        form.querySelector('[name="answer_id"]') &&
        !data.getAll('answer_id').length
    ) {
        answerError.textContent = 'Выберите ответ.';
        return;
    }

    posting = true;
    revision += 1;

    clearTimeout(nextUpdate);
    drawTimer();

    answerError.textContent = '';

    try {
        const response = await fetch(form.action, {
            method: 'POST',
            body: data,
            signal: AbortSignal.timeout(10000)
        });

        const contentType = response.headers.get('content-type');
        if (!contentType || !contentType.includes('application/json')) {
            throw new Error(
                'Не удалось отправить ответ. ' +
                'Обновите страницу и проверьте подключение.'
            );
        }

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.error || 'Не удалось сохранить ответ.'
            );
        }

        form.dataset.saved = 'yes';
        form.querySelector('button').textContent = 'Ответ сохранён';

    } catch (exception) {
        answerError.textContent =
            exception.message || 'Не удалось отправить ответ.';

    } finally {
        posting = false;
        revision += 1;

        await updateState();
        drawTimer();
    }
});

setInterval(drawTimer, 200);
updateState();
