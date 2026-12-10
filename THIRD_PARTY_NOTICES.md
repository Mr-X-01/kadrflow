# Сторонние компоненты

KadrFlow использует следующие открытые компоненты. Их лицензии сохраняются за
авторами; приложение не меняет условия этих лицензий.

| Компонент | Назначение | Лицензия |
|---|---|---|
| Python 3.12 | среда выполнения | PSF License |
| FastAPI / Uvicorn | локальный HTTP API | MIT / BSD |
| yt-dlp | скачивание видео | Unlicense |
| bgutil-ytdlp-pot-provider 2.0.2 | локальная генерация PO-token | GPL-3.0-only; assets/licenses/bgutil-GPL3, исходники/lockfile в комплекте pot |
| Node.js 24.24.0 и npm-пакеты провайдера | локальная среда YouTube | MIT и лицензии зависимостей; Node-LICENSE и лицензии пакетов в vendor.tar.gz |
| yt-dlp-ejs | решение JS-задач YouTube | Unlicense / MIT / ISC |
| ffmpeg (imageio-ffmpeg build) | рендер, склейка, ASS | LGPL/GPL (сборка включает libx264 — GPL) |
| faster-whisper / CTranslate2 | распознавание речи | MIT |
| whisper.cpp / GGML | нативное распознавание Metal/Vulkan/CPU | MIT, полный текст в assets/licenses/whisper-cpp-LICENSE |
| Vulkan-Loader / Vulkan-Headers / SPIRV-Headers | нативная Windows-сборка Vulkan | Apache-2.0 / MIT, тексты из закреплённых исходников включаются в комплект движка |
| Whisper GGML models | модели нативного распознавания | MIT, полный текст в assets/licenses/whisper-model-LICENSE |
| Whisper Small (Systran/faster-whisper-small) | модель речи | MIT |
| OpenCV + YuNet | поиск лиц | Apache-2.0 / MIT |
| pywebview | окно macOS | BSD-3-Clause |
| Pillow, NumPy, onnxruntime | обработка | HPND / BSD / MIT |
| Шрифты в `assets/fonts` | субтитры | SIL Open Font License 1.1 |

FFmpeg собран с компонентами GPL (libx264). Исходники FFmpeg и скрипты сборки
доступны в репозитории; при распространении бинарной сборки действуют условия
GPL для соответствующих компонентов.

Шрифты распространяются по SIL OFL 1.1: их можно использовать и встраивать в
видео, но нельзя продавать отдельно как шрифты.

Geologica Bold (статический экземпляр оси wght=700), IBM Plex Sans Condensed
SemiBold и Rubik Mono One получены из Google Fonts, ревизия
`0971bed9ebd93c249db44ee5a31ec097da47fe24`. Их полные лицензии с указанием авторов
находятся в `assets/licenses/*-OFL.txt`. IBM Plex Sans Condensed не содержит
кириллицу и обозначен в списке как шрифт для латиницы.
