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

for (const form of document.querySelectorAll('.question-form')) {
    // отмечает изменение данных
    form.addEventListener('input', function () {
        form.dataset.changed = 'yes';
    });

    // обрабатывает выбор в форме
    form.addEventListener('change', function (event) {
        form.dataset.changed = 'yes';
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
        form.dataset.changed = 'yes';

        updateAnswers(form);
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

        form.dataset.changed = 'yes';
        updateAnswers(form);
    });

    updateAnswers(form);
}

// несохранённые изменения

// предупреждает о несохранённых изменениях
window.addEventListener('beforeunload', function (event) {
    if (document.querySelector('.question-form[data-changed="yes"]')) {
        event.preventDefault();
        event.returnValue = '';
    }
});

// обрабатывает отправку формы
document.addEventListener('submit', function (event) {
    const changed = document.querySelectorAll('.question-form[data-changed="yes"]');
    let otherChanges = false;
    for (const form of changed) {
        if (form !== event.target) {
            otherChanges = true;
            break;
        }
    }

    if (
        otherChanges &&
        !confirm(
            'В других вопросах есть несохранённые изменения. ' +
            'Продолжить без их сохранения?'
        )
    ) {
        event.preventDefault();
        return;
    }

    for (const form of changed) {
        delete form.dataset.changed;
    }
});
