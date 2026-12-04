// обновляет варианты по типу вопроса
function updateAnswers(form) {
    const kind = form.querySelector('[name="question_type"]').value;
    const opened = kind === 'Открытый';
    const poll = kind === 'Голосование';

    const area = form.querySelector('.answers-area');
    const points = form.querySelector('[name="points"]');

    area.hidden = opened;
    const addAnswer = form.querySelector('.add-answer');
    addAnswer.hidden = opened;
    addAnswer.disabled = opened;

    for (const field of area.querySelectorAll('input, textarea, button')) {
        field.disabled = opened;
    }

    points.readOnly = poll;

    if (poll) {
        points.value = 0;
    }

    let selected = false;

    const rows = form.querySelectorAll('.answer-row');
    for (let index = 0; index < rows.length; index++) {
        const row = rows[index];
        row.querySelector('.answer-number').textContent =
            `Вариант ${index + 1}`;

        const correct = row.querySelector('[name="correct"]');

        correct.type = 'checkbox';
        correct.value = index;
        correct.disabled = opened || poll;

        row.querySelector('.correct-label').hidden = poll;

        if (poll) {
            correct.checked = false;
        }

        if (kind === 'Обычный' && correct.checked) {
            if (selected) {
                correct.checked = false;
            }

            selected = true;
        }
    }
}

// кнопки редактора

function bindQuestion(form) {
    // обрабатывает выбор в форме
    form.addEventListener('change', function (event) {
        // в обычном вопросе выбирается только один правильный ответ
        if (
            event.target.name === 'correct' && event.target.checked &&
            form.querySelector('[name="question_type"]').value === 'Обычный'
        ) {
            for (const field of form.querySelectorAll('[name="correct"]')) {
                if (field !== event.target) {
                    field.checked = false;
                }
            }
        }
    });

    form.querySelector('[name="question_type"]').addEventListener(
        'change',
        function () { updateAnswers(form); }
    );

    // обрабатывает нажатие кнопки
    form.querySelector('.add-answer').addEventListener('click', function () {
        if (form.querySelectorAll('.answer-row').length >= 20) {
            alert('Можно добавить не больше 20 вариантов.');
            return;
        }

        const row = document.getElementById('answer-template')
            .content.cloneNode(true);

        form.querySelector('.answers-list').append(row);
        updateAnswers(form);
        storeDraft();
    });

    // обрабатывает нажатие кнопки
    form.querySelector('.answers-list').addEventListener('click', function (event) {
        const row = event.target.closest('.answer-row');
        const button = event.target;

        if (!row || button.tagName !== 'BUTTON') {
            return;
        }

        if (button.classList.contains('remove-answer')) {
            row.remove();

        } else if (
            button.classList.contains('move-up') &&
            row.previousElementSibling
        ) {
            row.parentNode.insertBefore(
                row,
                row.previousElementSibling
            );

        } else if (
            button.classList.contains('move-down') &&
            row.nextElementSibling
        ) {
            row.parentNode.insertBefore(
                row.nextElementSibling,
                row
            );
        }

        updateAnswers(form);
        storeDraft();
    });

    updateAnswers(form);
}

const editor = document.getElementById('questions-editor');
const list = document.getElementById('question-list');
const errorMessage = document.getElementById('editor-error');
let revision = editor.dataset.revision;

function renumber() {
    Array.from(list.children).forEach((card, index) => {
        card.querySelector('legend').textContent = `Вопрос ${index + 1}`;
    });
    editor.querySelector('.editor-empty').hidden = list.children.length > 0;
}

// запоминает и незаконченные строки
function readFields(container, selector = '[name]') {
    const values = {};
    for (const field of container.querySelectorAll(selector)) {
        values[field.name] = field.type === 'checkbox' ? field.checked : field.value;
    }
    return values;
}

let editNumber = 0;
let dirty = false;
let timer;
let pending;

function storeDraft() {
    dirty = true;
    editNumber++;
    clearTimeout(timer);
    timer = setTimeout(saveQuestions, 600);
    rememberCards();
}

function rememberCards() {
    const cards = Array.from(list.children, card => ({
        id: card.dataset.id,
        fields: readFields(card, '[name]:not(.answer-row [name])'),
        answers: Array.from(card.querySelectorAll('.answer-row'), row => readFields(row)),
    }));
    try {
        sessionStorage.setItem(editor.dataset.key, JSON.stringify({revision, cards}));
    } catch {
        errorMessage.textContent = 'Браузер не смог запомнить черновик. Дождитесь автосохранения перед выходом.';
    }
}

function fillFields(container, values) {
    for (const field of container.querySelectorAll('[name]')) {
        if (!(field.name in values)) continue;
        if (field.type === 'checkbox') field.checked = values[field.name];
        else field.value = values[field.name];
    }
}

// собирает карточку из заготовки
function appendCard(id, fields, answers) {
    const card = document.getElementById('question-template').content.firstElementChild.cloneNode(true);
    card.dataset.id = id;
    fillFields(card, fields);
    for (const answer of answers) {
        const row = document.getElementById('answer-template').content.firstElementChild.cloneNode(true);
        fillFields(row, answer);
        card.querySelector('.answers-list').append(row);
    }
    list.append(card);
    bindQuestion(card);
    return card;
}

for (const card of list.children) bindQuestion(card);

if (errorMessage) {
    try {
        const draft = JSON.parse(sessionStorage.getItem(editor.dataset.key));
        if (draft) {
            revision = draft.revision;
            list.replaceChildren();
            for (const card of draft.cards) appendCard(card.id, card.fields, card.answers);
            renumber();
            storeDraft();
        }
    } catch {
        errorMessage.textContent = 'Не удалось открыть черновик.';
    }

    editor.addEventListener('input', storeDraft);
    editor.addEventListener('change', storeDraft);

    editor.querySelector('.position-editor-question-add').addEventListener('click', () => {
        let order = 0;
        for (const field of list.querySelectorAll('[name="question_order"]')) {
            order = Math.max(order, Number(field.value));
        }
        const card = appendCard('', {question_order: order + 1}, [{correct: true}, {}]);
        renumber();
        storeDraft();
        card.querySelector('[name="question_text"]').focus();
    });

    list.addEventListener('click', event => {
        const button = event.target.closest('.position-editor-question-delete');
        if (button && confirm('Удалить вопрос и его варианты?')) {
            button.closest('.question-form').remove();
            renumber();
            storeDraft();
        }
    });

    editor.addEventListener('submit', event => event.preventDefault());

    // перед переходом записывает готовые вопросы в викторину
    document.addEventListener('click', async event => {
        const link = event.target.closest('a[href]');
        if (!link || !dirty || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        await saveQuestions();
        location.assign(link.href);
    });

    const logout = document.querySelector('.creator-menu form');
    logout.addEventListener('submit', async event => {
        if (!dirty) return;
        event.preventDefault();
        await saveQuestions();
        logout.submit();
    });

    window.addEventListener('beforeunload', event => {
        if (pending) {
            event.preventDefault();
            event.returnValue = '';
        }
    });
    window.addEventListener('online', saveQuestions);
}

// сохраняет после паузы во вводе
async function saveQuestions() {
    clearTimeout(timer);
    if (pending) await pending;
    if (pending) return saveQuestions();
    if (!dirty) return;
    if (!editor.checkValidity()) {
        errorMessage.textContent = 'Черновик. Заполните обязательные поля для автосохранения.';
        return;
    }
    const number = editNumber;
    const cards = Array.from(list.children);
    const data = new URLSearchParams();
    data.set('csrf_token', editor.elements.csrf_token.value);
    data.set('revision', revision);
    data.set('count', cards.length);
    cards.forEach((card, index) => {
        data.append('question_id', card.dataset.id);
        for (const field of card.querySelectorAll('[name]')) {
            if (field.disabled || (field.type === 'checkbox' && !field.checked)) continue;
            data.append(`${index}.${field.name}`, field.value);
        }
    });

    pending = (async () => {
        try {
            const response = await fetch(location.pathname, {method: 'POST', body: data});
            const result = await response.json();
            if (!response.ok || !result.saved) {
                throw new Error(result.error || 'Не удалось сохранить вопросы.');
            }
            revision = result.revision;
            cards.forEach((card, index) => { card.dataset.id = result.ids[index]; });
            if (number === editNumber) {
                dirty = false;
                sessionStorage.removeItem(editor.dataset.key);
                errorMessage.textContent = 'Вопросы сохранены';
            } else {
                rememberCards();
            }
        } catch (error) {
            errorMessage.textContent = error instanceof SyntaxError
                ? 'Не удалось сохранить вопросы. Проверьте вход в аккаунт.'
                : error.message;
        } finally {
            pending = null;
        }
    })();
    await pending;
    if (number !== editNumber) return saveQuestions();
}
