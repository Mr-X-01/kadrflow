# KadrFlow на Windows

## Локальный сайт в браузере

Установите Python 3.12 x64. Скачайте исходники KadrFlow, распакуйте архив,
откройте PowerShell в папке проекта и выполните:

```powershell
py -3.12 run_web.py
```

Первый запуск создаст `.venv-web`, установит зависимости и откроет
`http://127.0.0.1:8765/`. Для другого порта используйте
`py -3.12 run_web.py --port 8770`. Терминал нужно оставить открытым;
остановка — Ctrl+C. Проекты, клипы и модель хранятся в `data` или в папке,
заданной через `KADRFLOW_DATA`.

Этот режим не требует BAT-файла, EXE приложения и WebView2. Нужны Python,
FFmpeg (предоставляется Python-пакетом) и соединение с интернетом для установки
зависимостей, поиска видео и загрузки модели речи. Проверка на реальном Windows
ещё не проводилась.

## Настольная сборка

Для обычной установки скачайте `KadrFlow-0.2.0-Setup-windows-x64.exe` из
[Releases](https://github.com/Mr-X-01/kadrflow/releases). Установщик включает
Python, FFmpeg и модели Small, создаёт ярлык на рабочем столе. Интернет нужен
для установки отсутствующего WebView2 и сетевых функций. Отдельный Python не нужен.
Переносимый ZIP распаковывайте целиком: EXE зависит от содержимого `_internal`.

Исходники также содержат сценарий сборки отдельного окна:

```powershell
powershell -ExecutionPolicy Bypass -File build_windows.ps1
```

Сценарий создаёт `dist\KadrFlow\KadrFlow.exe`. Для этого режима может
потребоваться WebView2 Runtime. GitHub Actions собирает Windows ZIP и проверяет
локальный HTTP API. Готовые сборки публикуются отдельно в Releases после проверки.

Данные настольной сборки: `%APPDATA%\KadrFlow`; скачанные клипы по умолчанию:
`%USERPROFILE%\Downloads\KadrFlow`.

## Нативный движок из исходников

Готовый установщик уже содержит движок. Для собственной сборки с whisper.cpp
перед PyInstaller выполните `python tools/build_whisper_cpp.py` в окружении
с зависимостями проекта. Нужны Git, CMake, Visual Studio Build Tools с C++ x64
и официальный Vulkan SDK с `glslc.exe`; переменная `VULKAN_SDK` указывает на SDK.
Скрипт собирает закреплённые версии whisper.cpp, Vulkan-Loader, Vulkan-Headers
и SPIRV-Headers, скачивает GGML Small с проверкой SHA256. Проверка речи:
`python tools/whisper_cpp_smoke.py`. После упаковки:
`python tools/check_speech_bundle.py dist/KadrFlow`.

Обычный `build_windows.ps1` без этого шага создаёт вариант с faster-whisper.
Полный порядок для установщиков записан в `.github/workflows/build.yml`.

Для полного комплекта YouTube перед PyInstaller также выполните
`python tools/build_youtube_bundle.py` и `python tools/youtube_bundle_smoke.py`.
Скрипт скачивает закреплённый Node.js с проверкой SHA256 и собирает локальный
PO-провайдер из закреплённого коммита и npm-lockfile. Node/npm нужны только
внутри подготовленного комплекта; пользователю установщика ставить их отдельно не нужно.
