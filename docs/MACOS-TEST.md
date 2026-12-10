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
