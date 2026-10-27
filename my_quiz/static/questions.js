function updateAnswers(form) {
    const kind = form.querySelector('[name="question_type"]').value;
    const opened = kind === 'Открытый';
    const poll = kind === 'Голосование';
    const area = form.querySelector('.answers-area');

    area.hidden = opened;

    area.querySelectorAll('input, textarea, button').forEach(field => {
        field.disabled = opened;
    });

    const points = form.querySelector('[name="points"]');
    points.readOnly = poll;

    if (poll) {
        points.value = 0;
    }

    let selected = false;

    form.querySelectorAll('.answer-row').forEach((row, index) => {
        row.querySelector('.answer-number').textContent =
            `Вариант ${index + 1}`;

        const correct = row.querySelector('[name="correct"]');

        correct.type = kind === 'Обычный' ? 'radio' : 'checkbox';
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

document.querySelectorAll('.question-form').forEach(form => {
    form.addEventListener('input', () => {
        form.dataset.changed = 'yes';
    });

    form.addEventListener('change', () => {
        form.dataset.changed = 'yes';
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

        form.dataset.changed = 'yes';

        const row = document.getElementById('answer-template')
            .content.cloneNode(true);

        form.querySelector('.answers-list').append(row);
        updateAnswers(form);
    });

    form.querySelector('.answers-list').addEventListener('click', event => {
        const row = event.target.closest('.answer-row');

        if (!row || event.target.tagName !== 'BUTTON') {
            return;
        }

        if (event.target.classList.contains('remove-answer')) {
            row.remove();
        } else if (
            event.target.classList.contains('move-up') &&
            row.previousElementSibling
        ) {
            row.parentNode.insertBefore(
                row,
                row.previousElementSibling
            );
        } else if (
            event.target.classList.contains('move-down') &&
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