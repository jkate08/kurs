Name:           my-quiz
Version:        1.0
Release:        3%{?dist}
Summary:        Приложение для создания и проведения викторин
License:        LicenseRef-Unspecified
Source0:        %{name}-%{version}.tar.gz
Source1:        fdb-2.0.4-py2.py3-none-any.whl
BuildRequires:  python3
Provides:       bundled(python3dist(fdb)) = 2.0.4
BuildArch:      noarch
Requires:       python3
Requires:       python3dist(flask)
Requires:       python3dist(werkzeug)
Requires:       libfbclient
Requires:       python3dist(pillow)
Requires:       python3dist(qrcode)
Requires:       python3dist(gunicorn)

%description
Веб-приложение для создания вопросов, проведения викторин и просмотра
результатов. Для работы требуется настроенная база Firebird и её клиентская
библиотека. Путь к рабочему каталогу задаётся через MYQUIZ_INSTANCE_PATH.

%prep
%setup -q

%build

%install
install -D -m 0644 packaging/myquiz-schema.sql "%{buildroot}%{_datadir}/%{name}/myquiz-schema.sql"
install -d "%{buildroot}%{_datadir}/%{name}"
# распаковывает драйвер вместе с его лицензией в каталог приложения
python3 -m zipfile -e "%{SOURCE1}" "%{buildroot}%{_datadir}/%{name}/vendor"
cp -R my_quiz "%{buildroot}%{_datadir}/%{name}/"
install -m 0644 requirements.txt "%{buildroot}%{_datadir}/%{name}/"
install -d "%{buildroot}%{_bindir}"

# запускает приложение с настройками пользователя
cat > "%{buildroot}%{_bindir}/%{name}" <<'LAUNCH'
#!/bin/sh
set -eu
export MYQUIZ_INSTANCE_PATH="${MYQUIZ_INSTANCE_PATH:-${XDG_DATA_HOME:-$HOME/.local/share}/my-quiz}"
if [ ! -r "${MYQUIZ_CONFIG:-$MYQUIZ_INSTANCE_PATH/config.py}" ]; then
    echo "Укажите каталог с config.py в переменной MYQUIZ_INSTANCE_PATH." >&2
    exit 1
fi
cd "%{_datadir}/%{name}"
export PYTHONPATH="%{_datadir}/%{name}/vendor${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -m gunicorn --bind 127.0.0.1:5000 'my_quiz:create_app()' "$@"
LAUNCH
chmod 0755 "%{buildroot}%{_bindir}/%{name}"

%check
# проверяет версию и путь к драйверу до установки
vendor="%{buildroot}%{_datadir}/%{name}/vendor"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$vendor" python3 - "$vendor" <<'PYTEST'
import sys
from importlib.metadata import version
from pathlib import Path
import fdb
assert Path(fdb.__file__).resolve().parent == Path(sys.argv[1]).resolve() / 'fdb'
assert version('fdb') == '2.0.4'
PYTEST
test -f "%{buildroot}%{_datadir}/%{name}/my_quiz/__init__.py"
test -f "%{buildroot}%{_datadir}/%{name}/my_quiz/templates/quiz/index.html"
test -f "%{buildroot}%{_datadir}/%{name}/my_quiz/static/questions.js"
sh -n "%{buildroot}%{_bindir}/%{name}"

%files
%{_bindir}/%{name}
%{_datadir}/%{name}/
