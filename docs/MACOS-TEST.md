# Установка KadrFlow на Mac

Для версии 0.2.0 требуется macOS 13 или новее. Используйте `macOS-arm64.dmg`
на Apple Silicon и `macOS-x86_64.dmg` на Intel. Small-модели включены в приложение;
Metal используется на Apple Silicon, CPU — на Intel. Дополнительные модели можно
скачать в настройках. ZIP нужно распаковывать целиком.

Перетащите `KadrFlow.app` в папку `Applications` и откройте приложение.

Сборка подписана временной подписью без нотариального заверения Apple. Если macOS
блокирует первый запуск, откройте «Системные настройки» → «Конфиденциальность и
безопасность» и разрешите запуск KadrFlow.

Если окно не появилось, запустите приложение из Terminal:

```sh
/Applications/KadrFlow.app/Contents/MacOS/KadrFlow
```

Диагностический журнал находится в `~/Library/Application Support/KadrFlow/app.log`.

Для собственной сборки с нативным движком установите зависимости проекта, CMake
и Xcode Command Line Tools, выполните `python tools/build_whisper_cpp.py`, затем
`python tools/whisper_cpp_smoke.py` и `bash build_app.sh`. Скрипт выбирает Metal
на arm64 и CPU на x86_64; скачанная GGML Small проверяется SHA256. После сборки
`python tools/check_speech_bundle.py dist/KadrFlow.app` проверяет комплект.

Перед упаковкой полного комплекта YouTube также выполните
`python tools/build_youtube_bundle.py` и `python tools/youtube_bundle_smoke.py`.
Node.js, локальный PO-провайдер и JS-solver включаются в приложение под его архитектуру.
