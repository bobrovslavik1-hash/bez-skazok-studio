# Сервер монтажа «Без сказок»: FFmpeg + Chromium (Playwright) + Python
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core fonts-noto-core tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
# шрифты графики (OFL, с кириллицей): Montserrat — карточки и заставки, Fira Sans Extra Condensed — обложка выпуска
COPY fonts/ /usr/share/fonts/truetype/bez/
RUN fc-cache -f
WORKDIR /app
# 25.12 (задача 84): точные версии с отпечатками — requirements.lock (как обновить — в его шапке)
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY app.py gfx.py stinger.py hop.py places.py mix.py sceny.py multicam.py keyguard.py asr_local.py vertical.py plan.py steps.py ear.py ear_lab.py rehearse.py live.py subfix.py takes.py mat.py lips.py icons.json ./
# короткие новости 9:16 (18.12): пресет по умолчанию
COPY vertical_assets/ ./vertical_assets/
# «Автоматизация» (02.01.2027, задача 102): сцены-вставки, экраны Студии, сборка ролика с двух телефонов
COPY avto/ ./avto/
COPY data/ ./data/
# 27.12 (задача 91): «Перелёт» и сцены — свои программы на C и готовая планета. Собираются здесь, на этом же сервере (под его процессор);
# компилятор ставится на время сборки и убирается ровно то, что было поставлено; в образе остаётся только итог (≈ 17 МБ)
COPY scenes/ ./scenes/
RUN set -e; dpkg-query -W -f '${Package}\n' | sort -u > /tmp/was; apt-get update; apt-get install -y --no-install-recommends gcc libc6-dev; \
    python3 scenes/make.py /app/scenes/bin; dpkg-query -W -f '${Package}\n' | sort -u > /tmp/now; apt-get purge -y $(comm -13 /tmp/was /tmp/now); \
    rm -rf /var/lib/apt/lists/* /tmp/was /tmp/now
# детектор лиц для обложки (YuNet, MIT)
COPY models/ ./models/
ENV MEDIA_DIR=/data/media STATE_DIR=/data/state PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
