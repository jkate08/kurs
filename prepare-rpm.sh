#!/usr/bin/env bash
set -euo pipefail

# проверяем сборщик и папку проекта
rpmbuild --version
project_dir="${1:-$HOME/kurs}"
if [[ ! -d "$project_dir/my_quiz" || ! -f "$project_dir/requirements.txt" ]]; then
    echo "В папке $project_dir должны находиться my_quiz и requirements.txt." >&2
    exit 1
fi

# создаём папки для сборки
topdir="$(rpm --eval '%{_topdir}')"
mkdir -p "$topdir"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}

# собираем исходники викторины
archive="$topdir/SOURCES/my-quiz-1.0.tar.gz"
temp_archive="$(mktemp "$topdir/SOURCES/.my-quiz-XXXXXX")"
trap 'rm -f -- "$temp_archive"' EXIT
tar -czf "$temp_archive" \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --transform='s,^,my-quiz-1.0/,' \
    -C "$project_dir" my_quiz requirements.txt packaging/myquiz-schema.sql

# проверяем архив и показываем первые десять путей
tar -tzf "$temp_archive" | sed -n '1,10p'
mv -f -- "$temp_archive" "$archive"
echo "Архив исходников готов: $archive"
