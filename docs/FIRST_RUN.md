# 首次使用须知 / First-run notes

## 简体中文

**macOS**
1. 打开 `.dmg`，把 **LUMIX LUT Manager.app** 拖到「应用程序 (Applications)」。首次打开请**右键点击 App → 打开**。若系统提示「已损坏 / 无法验证开发者」，在终端执行：
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. 首次启动若弹出「允许 LUMIX LUT Manager 查找本地网络上的设备」，请点**允许**——程序只在 `127.0.0.1` 起本机服务承载界面，不会扫描局域网。
3. 首次读写 SD 卡时弹出的「允许访问可移动卷宗」也请点**允许**，否则无法写入 LUT / `_MAP.TXT`。
4. macOS 版隐藏「安装与维护」页（依赖 Windows WinUSB 驱动，仅 Windows 可用）；社区浏览下载、S5L 烘焙、本地 LUT 管理、SD 卡装机与备份转移均可用。

**Windows**
- 安装版双击 `setup.exe` 即可（当前用户安装，无需管理员）；便携版解压后直接运行 `LUMIX LUT Manager.exe`。需要 Microsoft Edge WebView2 运行时（Win11 自带，Win10 一般随 Edge 已装）。
- 配置、目录库与预览图缓存统一保存在 `%LOCALAPPDATA%\LuminolAssistant`，升级或卸载不会删除你自己 LUT 目录里的文件。

**首次同步**：首次进入「LUMIX 社区」会自动拉取目录（也可点「同步索引」）；预览图按本地缓存优先，只有新条目或来源换图才联网下载。

---

## 繁體中文

**macOS**
1. 開啟 `.dmg`，將 **LUMIX LUT Manager.app** 拖到「應用程式 (Applications)」。首次開啟請**右鍵點選 App → 開啟**。若系統提示「已損毀 / 無法驗證開發者」，在終端機執行：
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. 首次啟動若彈出「允許 LUMIX LUT Manager 尋找本機網路上的裝置」，請點**允許**——程式只在 `127.0.0.1` 啟動本機服務，不會掃描區域網路。
3. 首次讀寫 SD 卡時彈出的「允許存取可移除磁碟區」也請點**允許**，否則無法寫入 LUT / `_MAP.TXT`。
4. macOS 版隱藏「安裝與維護」頁（依賴 Windows WinUSB 驅動，僅 Windows 提供）；社群瀏覽下載、S5L 烘焙、本機 LUT 管理、SD 卡裝機與備份轉移均可用。

**Windows**
- 安裝版雙擊 `setup.exe` 即可（目前使用者安裝，無需管理員）；可攜版解壓後直接執行 `LUMIX LUT Manager.exe`。需要 Microsoft Edge WebView2 執行階段（Win11 內建）。
- 設定、目錄庫與預覽圖快取統一儲存在 `%LOCALAPPDATA%\LuminolAssistant`，升級或解除安裝不會刪除你自己 LUT 目錄裡的檔案。

**首次同步**：首次進入「LUMIX 社群」會自動拉取目錄（也可點「同步索引」）；預覽圖以本機快取優先。

---

## 中文（粤语）

**macOS**
1. 開 `.dmg`，將 **LUMIX LUT Manager.app** 拖去「應用程式 (Applications)」。第一次開請**右鍵撳 App → 開啟**。如果系統話「已損毀 / 無法驗證開發者」，喺終端機打：
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. 第一次啟動彈「允許 LUMIX LUT Manager 搵本機網路上嘅裝置」，撳**允許**——程式只係喺 `127.0.0.1` 起本機服務，唔會掃描區域網路。
3. 讀寫 SD 卡時彈「允許存取可移除卷宗」都要撳**允許**，否則寫唔到 LUT / `_MAP.TXT`。
4. macOS 版收埋「安裝與維護」頁（要 Windows WinUSB 驅動，得 Windows 有用）；社群瀏覽下載、S5L 烘焙、本機 LUT 管理、SD 卡裝機同備份轉移都可用。

**Windows**
- 安裝版雙擊 `setup.exe` 就得（目前用戶安裝，唔使管理員）；便攜版解壓直接行 `LUMIX LUT Manager.exe`。需要 Microsoft Edge WebView2 執行階段（Win11 內建）。
- 設定、目錄庫同預覽圖快取統一放喺 `%LOCALAPPDATA%\LuminolAssistant`，升級或者解除安裝都唔會刪走你自己 LUT 目錄嘅檔案。

**首次同步**：第一次入「LUMIX 社群」會自動拉目錄（亦可撳「同步索引」）；預覽圖優先讀本機快取。

---

## English

**macOS**
1. Open the `.dmg` and drag **LUMIX LUT Manager.app** to Applications. On first launch, **right-click the app → Open**. If macOS reports "damaged / cannot be verified", run in Terminal:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. Allow the "find devices on local networks" prompt on first launch — the app only runs a local service on `127.0.0.1` and does not scan your LAN.
3. Allow the "removable volumes" prompt when reading/writing an SD card; otherwise LUT / `_MAP.TXT` writes will fail.
4. The "Installation and maintenance" tab is hidden on macOS (depends on the Windows WinUSB driver). Community browsing/downloading, S5L baking, local LUT management, SD card install and backup transfer all work.

**Windows**
- Run `setup.exe` (per-user install, no admin needed) or unzip the portable build and launch `LUMIX LUT Manager.exe`. Requires Microsoft Edge WebView2 Runtime (bundled with Windows 11).
- Settings, catalog and preview cache live in `%LOCALAPPDATA%\LuminolAssistant`; upgrades and uninstall never touch your own LUT folders.

**First sync**: the LUMIX Community tab fetches the index on first open (or click "Sync index"); preview images are cache-first.

---

## 日本語

**macOS**
1. `.dmg` を開き、**LUMIX LUT Manager.app** を「アプリケーション」へドラッグします。初回起動は**アプリを右クリック →「開く」**。「破損している／確認できない」と表示される場合はターミナルで以下を実行してください：
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. 初回起動の「ローカルネットワーク上のデバイスを検索」確認は**許可**してください（`127.0.0.1` のローカルサービスのみで、LAN スキャンは行いません）。
3. SD カードの読み書き時に出る「リムーバブルボリュームへのアクセス」も**許可**してください。許可しないと LUT / `_MAP.TXT` を書き込めません。
4. 「インストールとメンテナンス」は Windows の WinUSB ドライバーに依存するため macOS では非表示です。コミュニティ閲覧・ダウンロード、S5L 書き出し、ローカル LUT 管理、SD カード導入・バックアップ転送は利用できます。

**Windows**
- `setup.exe` を実行（ユーザー単位インストール、管理者権限不要）、またはポータブル版を解凍して `LUMIX LUT Manager.exe` を起動します。Microsoft Edge **WebView2 ランタイム**が必要です（Windows 11 標準搭載）。
- 設定・カタログ・プレビューキャッシュは `%LOCALAPPDATA%\LuminolAssistant` に保存され、更新・アンインストールでも自身の LUT フォルダーは削除しません。

**初回同期**：「LUMIX コミュニティ」を開くと自動でディレクトリを取得します（「インデックス同期」でも可）。プレビュー画像はローカルキャッシュを優先します。

---

## 한국어

**macOS**
1. `.dmg`를 열고 **LUMIX LUT Manager.app**을「응용 프로그램(Applications)」으로 드래그하세요. 첫 실행 시 **앱을 마우스 오른쪽 클릭 → 열기**를 선택합니다. "손상되었거나 확인할 수 없음"이 표시되면 터미널에서 다음을 실행하세요:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. 첫 실행 시 "로컬 네트워크의 기기를 찾을 수 있게 허용하시겠습니까?"가 뜨면 **허용**을 누르세요. 프로그램은 `127.0.0.1` 로컬 서비스만 사용하며 LAN을 검색하지 않습니다.
3. SD 카드를 읽고 쓸 때 "이동식 볼륨 접근 허용"도 **허용**해야 LUT / `_MAP.TXT`를 기록할 수 있습니다.
4. "설치 및 유지보수" 탭은 Windows WinUSB 드라이버에 의존하므로 macOS에서는 숨겨집니다. 커뮤니티 탐색·다운로드, S5L 베이킹, 로컬 LUT 관리, SD 카드 설치 및 백업 전송은 모두 사용할 수 있습니다.

**Windows**
- `setup.exe`를 실행(현재 사용자 설치, 관리자 권한 불필요)하거나 휴대용 버전의 압축을 풀어 `LUMIX LUT Manager.exe`를 실행하세요. Microsoft Edge **WebView2 런타임**이 필요합니다(Windows 11 기본 포함).
- 설정·카탈로그·미리보기 캐시는 `%LOCALAPPDATA%\LuminolAssistant`에 저장되며, 업그레이드나 제거 시에도 사용자 자신의 LUT 폴더는 삭제하지 않습니다.

**첫 동기화**: "LUMIX 커뮤니티"를 처음 열면 자동으로 인덱스를 가져옵니다("인덱스 동기화" 버튼도 가능). 미리보기 이미지는 로컬 캐시를 우선 사용합니다.

---

## Español

**macOS**
1. Abra el `.dmg` y arrastre **LUMIX LUT Manager.app** a Aplicaciones. En el primer inicio, **haga clic derecho sobre la app → Abrir**. Si aparece "dañada / no se puede verificar", ejecute en Terminal:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. Si se muestra el aviso "permitir que encuentre dispositivos en la red local", pulse **Permitir**: el programa solo usa un servicio local en `127.0.0.1` y no escanea la LAN.
3. Al leer/escribir una tarjeta SD, permita también el acceso a **volúmenes extraíbles**; de lo contrario no podrá escribir LUT / `_MAP.TXT`.
4. La pestaña "Instalación y mantenimiento" está oculta en macOS (depende del controlador WinUSB de Windows). La navegación y descarga de la comunidad, el horneado S5L, la gestión local de LUT, la instalación en tarjeta SD y la transferencia de copias de seguridad sí funcionan.

**Windows**
- Ejecute `setup.exe` (instalación por usuario, sin administrador) o descomprima la versión portátil y ejecute `LUMIX LUT Manager.exe`. Requiere **WebView2 Runtime** de Microsoft Edge (incluido en Windows 11).
- Ajustes, catálogo y caché de miniaturas se guardan en `%LOCALAPPDATA%\LuminolAssistant`; las actualizaciones y la desinstalación nunca borran sus propias carpetas de LUT.

**Primera sincronización**: al abrir "Comunidad LUMIX" por primera vez se descarga el índice automáticamente (o pulse "Sincronizar índice"). Las miniaturas priorizan la caché local.

---

## Русский

**macOS**
1. Откройте `.dmg` и перетащите **LUMIX LUT Manager.app** в «Программы». При первом запуске **щёлкните правой кнопкой по приложению → «Открыть»**. Если появится сообщение «повреждено / не удалось проверить», выполните в Терминале:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. При запросе «разрешить поиск устройств в локальной сети» нажмите **Разрешить** — программа запускает только локальный сервис на `127.0.0.1` и не сканирует LAN.
3. При чтении/записи SD-карты также разрешите доступ к **съёмным томам**, иначе запись LUT / `_MAP.TXT` не удастся.
4. Вкладка «Установка и обслуживание» скрыта в macOS (зависит от драйвера WinUSB для Windows). Просмотр и загрузка сообщества, запекание S5L, управление локальными LUT, установка на SD-карту и перенос резервных копий работают полностью.

**Windows**
- Запустите `setup.exe` (установка для текущего пользователя, без прав администратора) или распакуйте портативную сборку и запустите `LUMIX LUT Manager.exe`. Требуется **WebView2 Runtime** (встроен в Windows 11).
- Настройки, каталог и кэш миниатюр хранятся в `%LOCALAPPDATA%\LuminolAssistant`; обновление и удаление не затрагивают ваши папки с LUT.

**Первая синхронизация**: при первом открытии «Сообщество LUMIX» индекс загружается автоматически (или нажмите «Синхронизировать индекс»). Миниатюры берутся из локального кэша в первую очередь.

---

## العربية

**macOS**
1. افتح ملف `.dmg` واسحب **LUMIX LUT Manager.app** إلى مجلد «التطبيقات (Applications)». عند التشغيل الأول، **انقر بزر الفأرة الأيمن على التطبيق ← فتح**. إذا ظهرت رسالة «تالف / تعذّر التحقق»، نفّذ في الطرفية:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. عند ظهور طلب «السماح بالعثور على الأجهزة على الشبكة المحلية»، اختر **سماح**؛ البرنامج يشغّل خدمة محلية على `127.0.0.1` فقط ولا يفحص الشبكة المحلية.
3. عند قراءة/كتابة بطاقة SD، اسمح أيضاً بالوصول إلى **وحدات التخزين القابلة للإزالة**، وإلا لن يتمكن من كتابة LUT / `_MAP.TXT`.
4. تبويب «التثبيت والصيانة» مخفي في macOS (يعتمد على برنامج WinUSB الخاص بنظام Windows). التصفح والتنزيل من المجتمع، وخبز S5L، وإدارة LUT المحلية، والتثبيت على بطاقة SD، ونقل النسخ الاحتياطية تعمل بشكل كامل.

**Windows**
- شغّل `setup.exe` (تثبيت للمستخدم الحالي دون صلاحيات مدير) أو فك ضغط النسخة المحمولة وشغّل `LUMIX LUT Manager.exe`. يتطلب **WebView2 Runtime** من Microsoft Edge (مضمّن في Windows 11).
- تُحفظ الإعدادات والفهرس وذاكرة الصور المصغرة في `%LOCALAPPDATA%\LuminolAssistant`، ولا يمسح التحديث أو إلغاء التثبيت مجلدات LUT الخاصة بك.

**المزامنة الأولى**: عند فتح «مجتمع LUMIX» لأول مرة يُجلب الفهرس تلقائياً (أو اضغط «مزامنة الفهرس»). الصور المصغرة تُقرأ من الذاكرة المحلية أولاً.

---

## Bahasa Indonesia

**macOS**
1. Buka `.dmg` dan seret **LUMIX LUT Manager.app** ke folder Aplikasi (Applications). Saat pertama kali dibuka, **klik kanan aplikasi → Buka**. Jika muncul pesan "rusak / tidak dapat diverifikasi", jalankan di Terminal:
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. Saat muncul permintaan "izinkan mencari perangkat di jaringan lokal", pilih **Izinkan** — aplikasi hanya menjalankan layanan lokal di `127.0.0.1` dan tidak memindai jaringan LAN.
3. Saat membaca/menulis kartu SD, izinkan juga akses ke **volume yang dapat dilepas**, jika tidak penulisan LUT / `_MAP.TXT` akan gagal.
4. Tab "Instalasi & Pemeliharaan" disembunyikan di macOS (bergantung pada driver WinUSB Windows). Penelusuran & unduhan komunitas, baking S5L, pengelolaan LUT lokal, pemasangan ke kartu SD, dan transfer cadangan tetap berfungsi penuh.

**Windows**
- Jalankan `setup.exe` (instalasi untuk pengguna saat ini, tanpa admin) atau ekstrak versi portabel dan jalankan `LUMIX LUT Manager.exe`. Membutuhkan **WebView2 Runtime** Microsoft Edge (tertanam di Windows 11).
- Pengaturan, katalog, dan cache pratinjau disimpan di `%LOCALAPPDATA%\LuminolAssistant`; pembaruan atau pencopotan tidak pernah menghapus folder LUT milik Anda.

**Sinkronisasi pertama**: saat pertama membuka "Komunitas LUMIX", indeks diambil otomatis (atau klik "Sinkronkan indeks"). Gambar pratinjau mengutamakan cache lokal.
