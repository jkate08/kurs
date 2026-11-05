// вид вопроса и варианты

function updateAnswers(form) {
    const kind = form.querySelector('[name="question_type"]').value;
    const opened = kind === 'Открытый';
    const poll = kind === 'Голосование';

    const area = form.querySelector('.answers-area');
    const points = form.querySelector('[name="points"]');

    area.hidden = opened;

    area.querySelectorAll('input, textarea, button').forEach(field => {
        field.disabled = opened;
    });

    points.readOnly = poll;

    if (poll) {
        points.value = 0;
    }

    let selected = false;

    form.querySelectorAll('.answer-row').forEach((row, index) => {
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
    });
}

// кнопки редактора

document.querySelectorAll('.question-form').forEach(form => {
    form.addEventListener('input', () => {
        form.dataset.changed = 'yes';
    });

    form.addEventListener('change', event => {
        form.dataset.changed = 'yes';
        // в обычном вопросе выбирается только один правильный ответ
        if (
            event.target.name === 'correct' && event.target.checked &&
            form.querySelector('[name="question_type"]').value === 'Обычный'
        ) {
            form.querySelectorAll('[name="correct"]').forEach(field => {
                if (field !== event.target) {
                    field.checked = false;
                }
            });
        }
    });

    form.querySelector('[name="question_type"]').addEventListener(
        'change',
        () => updateAnswers(form)
    );

    form.querySelector('.add-answer').addEventListener('click', () => {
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

    form.querySelector('.answers-list').addEventListener('click', event => {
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
});

// несохранённые изменения

window.addEventListener('beforeunload', event => {
    if (document.querySelector('.question-form[data-changed="yes"]')) {
        event.preventDefault();
        event.returnValue = '';
    }
});

document.addEventListener('submit', event => {
    const changed = [
        ...document.querySelectorAll('.question-form[data-changed="yes"]')
    ];

    const otherChanges = changed.some(form => form !== event.target);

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

    changed.forEach(form => {
        delete form.dataset.changed;
    });
});