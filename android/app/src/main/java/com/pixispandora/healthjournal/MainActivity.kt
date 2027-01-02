package com.pixispandora.healthjournal

import android.os.Bundle
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.WebResourceRequest
import android.app.DatePickerDialog
import android.app.TimePickerDialog
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.TextButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.unit.dp
import com.pixispandora.healthjournal.data.JournalRepository
import com.pixispandora.healthjournal.data.auth.AccountBootstrapper
import com.pixispandora.healthjournal.data.remote.HealthJournalApi
import com.pixispandora.healthjournal.data.remote.TelegramLoginConfig
import com.pixispandora.healthjournal.data.sync.SyncScheduler
import com.pixispandora.healthjournal.data.local.HealthJournalDatabase
import com.pixispandora.healthjournal.data.local.MedicationEntity
import com.pixispandora.healthjournal.data.local.MedicationEntryEntity
import com.pixispandora.healthjournal.data.reports.XlsxReportWriter
import kotlinx.coroutines.launch
import java.util.UUID
import org.json.JSONObject
import com.pixispandora.healthjournal.data.remote.TelegramLoginData

private val sections = listOf("Главная", "Давление", "Глюкоза", "Медикаменты", "Отчёты")
private val sectionGlyphs = listOf("⌂", "♥", "◉", "✚", "▤")

private val HealthJournalLightColors = lightColorScheme(
    primary = Color(0xFF087F76),
    onPrimary = Color(0xFFFFFFFF),
    secondary = Color(0xFF397E79),
    onSecondary = Color(0xFFFFFFFF),
    background = Color(0xFFF3F6F8),
    onBackground = Color(0xFF18323F),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF18323F),
    surfaceVariant = Color(0xFFE5ECEF),
    onSurfaceVariant = Color(0xFF60747E),
)

private val HealthJournalDarkColors = darkColorScheme(
    primary = Color(0xFF69D5C5),
    onPrimary = Color(0xFF062C2A),
    secondary = Color(0xFF8ACFC5),
    onSecondary = Color(0xFF102E2B),
    background = Color(0xFF111820),
    onBackground = Color(0xFFEAF1F5),
    surface = Color(0xFF202B35),
    onSurface = Color(0xFFEAF1F5),
    surfaceVariant = Color(0xFF2B3945),
    onSurfaceVariant = Color(0xFFB2C0CA),
)
private val glucoseContexts = listOf(
    null to "Не указано",
    "fasting" to "Натощак",
    "before_meal" to "До еды",
    "after_meal" to "После еды",
    "two_hours_after_meal" to "Через 2 часа после еды",
    "before_sleep" to "Перед сном",
    "other" to "Другое",
)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { HealthJournalApp() }
    }
}

@Composable
private fun HealthJournalApp() {
    val context = LocalContext.current
    val database = remember { HealthJournalDatabase.get(context) }
    val repository = remember { JournalRepository(database.journalDao(), context) }
    var selected by remember { mutableIntStateOf(0) }
    var darkTheme by remember {
        mutableStateOf(context.getSharedPreferences("healthjournal_ui", android.content.Context.MODE_PRIVATE)
            .getBoolean("dark_theme", true))
    }
    var accountStatus by remember { mutableStateOf("Локальный режим") }

    LaunchedEffect(Unit) {
        if (BuildConfig.API_BASE_URL.isNotBlank()) {
            accountStatus = "Подключение к облаку…"
            accountStatus = runCatching {
                val api = HealthJournalApi.create(BuildConfig.API_BASE_URL)
                val session = AccountBootstrapper(context, api).ensureAnonymousAccount()
                SyncScheduler.schedule(context)
                "Облачный аккаунт: ${session.accountId.take(8)}"
            }.getOrElse { "Облако недоступно — записи сохраняются локально" }
        }
    }

    MaterialTheme(colorScheme = if (darkTheme) HealthJournalDarkColors else HealthJournalLightColors) {
        Scaffold(
            containerColor = MaterialTheme.colorScheme.background,
            topBar = {
                Surface(color = MaterialTheme.colorScheme.surface) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                            Text("HealthJournal", style = MaterialTheme.typography.titleLarge)
                            Text("Личный дневник здоровья", style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        TextButton(onClick = { selected = 5 }) { Text("Аккаунт") }
                        TextButton(onClick = {
                            darkTheme = !darkTheme
                            context.getSharedPreferences("healthjournal_ui", android.content.Context.MODE_PRIVATE)
                                .edit().putBoolean("dark_theme", darkTheme).apply()
                        }) {
                            Text(if (darkTheme) "☼ Светлая" else "◐ Тёмная")
                        }
                    }
                }
            },
            bottomBar = {
                NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                    sections.forEachIndexed { index, title ->
                        NavigationBarItem(
                            selected = selected == index,
                            onClick = { selected = index },
                            icon = { Text(sectionGlyphs[index], style = MaterialTheme.typography.titleMedium) },
                            label = { Text(title) },
                        )
                    }
                }
            },
        ) { padding ->
            Surface(
                modifier = Modifier.fillMaxSize().padding(padding),
                color = MaterialTheme.colorScheme.background,
            ) {
                when (selected) {
                    0 -> HomeScreen(repository, accountStatus)
                    1 -> PressureScreen(repository)
                    2 -> GlucoseScreen(repository)
                    3 -> MedicationScreen(repository)
                    4 -> ReportsScreen(repository)
                    else -> AccountScreen(accountStatus) { accountStatus = it }
                }
            }
        }
    }
}


@Composable
private fun AccountScreen(accountStatus: String, onStatusChange: (String) -> Unit) {
    val context = LocalContext.current
    val api = remember { runCatching { HealthJournalApi.create(BuildConfig.API_BASE_URL) }.getOrNull() }
    val bootstrapper = remember(api) { api?.let { AccountBootstrapper(context, it) } }
    val scope = rememberCoroutineScope()
    var config by remember { mutableStateOf<TelegramLoginConfig?>(null) }
    var loading by remember { mutableStateOf(false) }
    var showLogin by remember { mutableStateOf(false) }
    var loginPurpose by remember { mutableStateOf("link") }
    var message by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(api) {
        if (api != null) {
            loading = true
            config = runCatching { api.telegramLoginConfig() }.getOrNull()
            loading = false
        }
    }

    Page("Аккаунт и восстановление") {
        Text(accountStatus, style = MaterialTheme.typography.bodyMedium)
        Text("Привяжите Telegram к текущему аккаунту или восстановите на этом устройстве другой аккаунт.")
        if (loading) {
            Text("Проверяем настройки Telegram…")
        } else if (config?.enabled != true) {
            Text("Telegram Login пока не настроен на сервере. Бот: @pressureJournal_bot.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            Button(
                onClick = { loginPurpose = "link"; showLogin = true },
                enabled = !loading,
            ) { Text("Привязать Telegram к этому аккаунту") }
            Button(
                onClick = { loginPurpose = "recover"; showLogin = true },
                enabled = !loading,
            ) { Text("Восстановить другой аккаунт") }
            TextButton(onClick = {
                SyncScheduler.enqueue(context)
                message = "Синхронизация текущего аккаунта запущена. Дождитесь её завершения перед восстановлением."
            }, enabled = !loading) { Text("Синхронизировать текущий аккаунт") }
        }
        message?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
        Text(
            "При восстановлении приложение сначала проверяет очередь и конфликты синхронизации. Если остались несохранённые данные, переключение будет остановлено. После успешной проверки локальный кэш заменится историей выбранного аккаунта; данные старого аккаунта останутся в облаке.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }

    if (loading) {
        AlertDialog(
            onDismissRequest = {},
            title = { Text("Обработка аккаунта") },
            text = { Text("Дождитесь завершения операции. Не закрывайте приложение.") },
            confirmButton = {},
        )
    }

    if (showLogin && config?.botUsername != null && bootstrapper != null) {
        TelegramLoginDialog(
            botUsername = config!!.botUsername!!,
            onDismiss = { showLogin = false },
            onAuthenticated = { loginData ->
                showLogin = false
                scope.launch {
                    loading = true
                    message = null
                    if (loginPurpose == "recover") {
                        runCatching { bootstrapper.recoverWithTelegram(loginData) }
                            .onSuccess { session ->
                                onStatusChange("Восстановлен аккаунт · " + session.accountId.take(8))
                                SyncScheduler.enqueue(context)
                                message = "Аккаунт восстановлен. Загружаем его историю из облака."
                            }
                            .onFailure { error ->
                                message = error.message ?: "Не удалось восстановить аккаунт."
                            }
                    } else {
                        runCatching { bootstrapper.linkTelegramIdentity(loginData) }
                            .onSuccess {
                                val session = bootstrapper.ensureAnonymousAccount()
                                onStatusChange("Telegram привязан · " + session.accountId.take(8))
                                message = "Telegram успешно привязан к этому аккаунту."
                            }
                            .onFailure { message = it.message ?: "Не удалось привязать Telegram." }
                    }
                    loading = false
                }
            },
        )
    }
}

@Composable
private fun TelegramLoginDialog(
    botUsername: String,
    onDismiss: () -> Unit,
    onAuthenticated: (TelegramLoginData) -> Unit,
) {
    var handled by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Подтверждение Telegram") },
        text = {
            AndroidView(
                modifier = Modifier.fillMaxWidth().height(180.dp),
                factory = { context ->
                    WebView(context).apply {
                        settings.javaScriptEnabled = true
                        settings.domStorageEnabled = false
                        isVerticalScrollBarEnabled = false
                        webViewClient = object : WebViewClient() {
                            override fun shouldOverrideUrlLoading(
                                view: WebView?,
                                request: WebResourceRequest?,
                            ): Boolean {
                                val uri = request?.url ?: return true
                                if (uri.scheme == "healthjournal" && uri.host == "telegram-auth") {
                                    if (!handled) {
                                        val raw = uri.getQueryParameter("payload")
                                        if (raw != null) {
                                            handled = true
                                            runCatching {
                                                val json = JSONObject(raw)
                                                TelegramLoginData(
                                                    id = json.getLong("id"),
                                                    firstName = json.getString("first_name"),
                                                    lastName = json.optString("last_name").takeIf { it.isNotBlank() },
                                                    username = json.optString("username").takeIf { it.isNotBlank() },
                                                    photoUrl = json.optString("photo_url").takeIf { it.isNotBlank() },
                                                    authDate = json.getLong("auth_date"),
                                                    hash = json.getString("hash"),
                                                )
                                            }.onSuccess(onAuthenticated)
                                        }
                                    }
                                    return true
                                }
                                val host = uri.host.orEmpty()
                                return !(uri.scheme == "https" &&
                                    (host == "telegram.org" || host == "oauth.telegram.org" || host.endsWith(".telegram.org")))
                            }
                        }
                        val safeUsername = botUsername.filter { it.isLetterOrDigit() || it == '_' }
                        val html = """
                            <!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
                            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' https://telegram.org; style-src 'unsafe-inline'; frame-src https://oauth.telegram.org; img-src data: https://*.telegram.org">
                            <style>body{font-family:sans-serif;background:transparent;color:#eaf1f5;margin:12px;display:flex;justify-content:center}</style>
                            </head><body><div id="telegram-login"></div>
                            <script>window.onTelegramAuth=function(user){window.location.href='healthjournal://telegram-auth?payload='+encodeURIComponent(JSON.stringify(user));};</script>
                            <script async src="https://telegram.org/js/telegram-widget.js?22" data-telegram-login="$safeUsername" data-size="large" data-userpic="false" data-onauth="onTelegramAuth(user)"></script>
                            </body></html>
                        """.trimIndent()
                        loadDataWithBaseURL("https://journal.pixispandora.xyz/", html, "text/html", "UTF-8", null)
                    }
                },
            )
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text("Закрыть") }
        },
    )
}

@Composable
private fun Page(title: String, content: @Composable () -> Unit) {
    Column(
        modifier = Modifier.fillMaxSize().padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text(title, style = MaterialTheme.typography.headlineMedium)
        content()
    }
}

@Composable
private fun Field(value: String, label: String, onValue: (String) -> Unit) {
    OutlinedTextField(
        value = value,
        onValueChange = onValue,
        label = { Text(label) },
        modifier = Modifier.fillMaxWidth(),
        singleLine = true,
    )
}

@Composable
private fun DateTimeField(value: Long, onChange: (Long) -> Unit) {
    val context = LocalContext.current
    Button(onClick = {
        val selected = java.util.Calendar.getInstance().apply { timeInMillis = value }
        DatePickerDialog(
            context,
            { _, year, month, day ->
                selected.set(java.util.Calendar.YEAR, year)
                selected.set(java.util.Calendar.MONTH, month)
                selected.set(java.util.Calendar.DAY_OF_MONTH, day)
                TimePickerDialog(
                    context,
                    { _, hour, minute ->
                        selected.set(java.util.Calendar.HOUR_OF_DAY, hour)
                        selected.set(java.util.Calendar.MINUTE, minute)
                        selected.set(java.util.Calendar.SECOND, 0)
                        selected.set(java.util.Calendar.MILLISECOND, 0)
                        onChange(selected.timeInMillis)
                    },
                    selected.get(java.util.Calendar.HOUR_OF_DAY),
                    selected.get(java.util.Calendar.MINUTE),
                    true,
                ).show()
            },
            selected.get(java.util.Calendar.YEAR),
            selected.get(java.util.Calendar.MONTH),
            selected.get(java.util.Calendar.DAY_OF_MONTH),
        ).show()
    }) {
        Text("Дата и время: " + java.text.DateFormat.getDateTimeInstance().format(java.util.Date(value)))
    }
}

@Composable
private fun HomeScreen(repository: JournalRepository, accountStatus: String) {
    val measurements by repository.measurements().collectAsState(initial = emptyList())
    val entries by repository.medicationEntries().collectAsState(initial = emptyList())
    val conflicts by repository.syncConflicts().collectAsState(initial = emptyList())
    val scope = rememberCoroutineScope()
    var conflictMessage by remember { mutableStateOf<String?>(null) }
    Page("Журнал здоровья") {
        Text(accountStatus, style = MaterialTheme.typography.bodySmall)
        if (conflicts.isNotEmpty()) {
            Text("Требуют решения конфликты синхронизации: ${conflicts.size}",
                style = MaterialTheme.typography.titleMedium)
            conflicts.forEach { conflict ->
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            when (conflict.entityType) {
                                "measurement" -> "Измерение"
                                "medication" -> "Карточка медикамента"
                                else -> "Запись о приёме медикамента"
                            } + " · ${conflict.entityId.take(8)}"
                        )
                        Text("На устройстве: ${conflictSummary(conflict.entityType, conflict.clientPayloadJson)}")
                        Text("На сервере: ${conflictSummary(conflict.entityType, conflict.serverPayloadJson)}")
                        Text("Выберите, какую версию оставить.")
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            TextButton(onClick = {
                                scope.launch {
                                    runCatching { repository.resolveSyncConflict(conflict, "keep_server") }
                                        .onSuccess { conflictMessage = "Оставлена версия с сервера" }
                                        .onFailure { conflictMessage = it.message ?: "Не удалось разрешить конфликт" }
                                }
                            }) { Text("Версия сервера") }
                            TextButton(onClick = {
                                scope.launch {
                                    runCatching { repository.resolveSyncConflict(conflict, "keep_client") }
                                        .onSuccess { conflictMessage = "Оставлена версия устройства" }
                                        .onFailure { conflictMessage = it.message ?: "Не удалось разрешить конфликт" }
                                }
                            }) { Text("Моя версия") }
                        }
                    }
                }
            }
        }
        conflictMessage?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
        Text("Измерений: ${measurements.size}")
        Text("Записей о приёме медикаментов: ${entries.size}")
        Text("Последние записи", style = MaterialTheme.typography.titleMedium)
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(measurements.take(8), key = { it.id }) { item ->
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text(if (item.kind == "pressure") "Давление" else "Глюкоза")
                        Text(
                            if (item.kind == "pressure") "${item.systolic ?: "—"}/${item.diastolic ?: "—"} мм рт. ст."
                            else "${item.glucoseValue ?: "—"} ${item.glucoseUnit ?: ""}"
                        )
                        Text(java.text.DateFormat.getDateTimeInstance().format(java.util.Date(item.measuredAt)))
                    }
                }
            }
        }
    }
}

@Composable
private fun PressureScreen(repository: JournalRepository) {
    val records by repository.pressureMeasurements().collectAsState(initial = emptyList())
    val scope = rememberCoroutineScope()
    var systolic by remember { mutableStateOf("") }
    var diastolic by remember { mutableStateOf("") }
    var pulse by remember { mutableStateOf("") }
    var comment by remember { mutableStateOf("") }
    var measuredAt by remember { mutableStateOf(System.currentTimeMillis()) }
    Page("Давление") {
        Field(systolic, "Верхнее давление", { systolic = it })
        Field(diastolic, "Нижнее давление", { diastolic = it })
        Field(pulse, "Пульс (необязательно)", { pulse = it })
        OutlinedTextField(comment, { comment = it }, label = { Text("Комментарий") }, modifier = Modifier.fillMaxWidth())
        DateTimeField(measuredAt) { measuredAt = it }
        val top = systolic.toIntOrNull()
        val bottom = diastolic.toIntOrNull()
        val heartRate = pulse.toIntOrNull()
        val pressureValid = top != null && top in 40..300 &&
            bottom != null && bottom in 20..200 && top > bottom &&
            (pulse.isBlank() || (heartRate != null && heartRate in 20..250))
        Button(onClick = {
            if (pressureValid && top != null && bottom != null) {
                scope.launch {
                    repository.savePressure(systolic = top, diastolic = bottom, pulse = heartRate,
                        measuredAt = measuredAt, comment = comment.ifBlank { null })
                    systolic = ""; diastolic = ""; pulse = ""; comment = ""
                    measuredAt = System.currentTimeMillis()
                }
            }
        }, enabled = pressureValid) { Text("Сохранить") }
        Text("История", style = MaterialTheme.typography.titleMedium)
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(records, key = { it.id }) { item ->
                Row(horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
                    Text("${item.systolic}/${item.diastolic} мм рт. ст. · пульс ${item.pulse ?: "—"}")
                    TextButton(onClick = { scope.launch { repository.deleteMeasurement(item.id) } }) {
                        Text("Удалить")
                    }
                }
            }
        }
    }
}

@Composable
private fun GlucoseScreen(repository: JournalRepository) {
    val records by repository.glucoseMeasurements().collectAsState(initial = emptyList())
    val scope = rememberCoroutineScope()
    var value by remember { mutableStateOf("") }
    var unit by remember { mutableStateOf("mmol_l") }
    var context by remember { mutableStateOf<String?>(null) }
    var contextExpanded by remember { mutableStateOf(false) }
    var comment by remember { mutableStateOf("") }
    var measuredAt by remember { mutableStateOf(System.currentTimeMillis()) }
    Page("Глюкоза") {
        Field(value, "Показатель", { value = it })
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { unit = "mmol_l" }, enabled = unit != "mmol_l") { Text("ммоль/л") }
            Button(onClick = { unit = "mg_dl" }, enabled = unit != "mg_dl") { Text("мг/дл") }
        }
        Box {
            Button(onClick = { contextExpanded = true }) {
                Text(glucoseContexts.first { it.first == context }.second)
            }
            DropdownMenu(expanded = contextExpanded, onDismissRequest = { contextExpanded = false }) {
                glucoseContexts.forEach { option ->
                    DropdownMenuItem(
                        text = { Text(option.second) },
                        onClick = { context = option.first; contextExpanded = false },
                    )
                }
            }
        }
        OutlinedTextField(comment, { comment = it }, label = { Text("Комментарий") }, modifier = Modifier.fillMaxWidth())
        DateTimeField(measuredAt) { measuredAt = it }
        val glucoseNumber = value.replace(',', '.').toDoubleOrNull()
        val glucoseValid = glucoseNumber != null && glucoseNumber.isFinite() &&
            glucoseNumber > 0 && glucoseNumber <= 2000
        Button(onClick = {
            val number = glucoseNumber
            if (number != null && glucoseValid) {
                scope.launch {
                    repository.saveGlucose(value = number, unit = unit, measuredAt = measuredAt,
                        context = context, comment = comment.ifBlank { null })
                    value = ""; context = null; comment = ""
                    measuredAt = System.currentTimeMillis()
                }
            }
        }, enabled = glucoseValid) { Text("Сохранить") }
        Text("История", style = MaterialTheme.typography.titleMedium)
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(records, key = { it.id }) { item ->
                Row(horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
                    Text("${item.glucoseValue} ${if (item.glucoseUnit == "mmol_l") "ммоль/л" else "мг/дл"}")
                    TextButton(onClick = { scope.launch { repository.deleteMeasurement(item.id) } }) {
                        Text("Удалить")
                    }
                }
            }
        }
    }
}

@Composable
private fun MedicationScreen(repository: JournalRepository) {
    val catalog by repository.medications().collectAsState(initial = emptyList())
    val entries by repository.medicationEntries().collectAsState(initial = emptyList())
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf("") }
    var dose by remember { mutableStateOf("") }
    var doseUnit by remember { mutableStateOf("") }
    var comment by remember { mutableStateOf("") }
    var takenAt by remember { mutableStateOf(System.currentTimeMillis()) }
    Page("Медикаменты") {
        Field(name, "Название препарата", { name = it })
        Field(dose, "Доза (необязательно)", { dose = it })
        Field(doseUnit, "Единица дозы (мг, мл, ед.)", { doseUnit = it })
        OutlinedTextField(comment, { comment = it }, label = { Text("Комментарий") }, modifier = Modifier.fillMaxWidth())
        DateTimeField(takenAt) { takenAt = it }
        val parsedDose = dose.replace(',', '.').toDoubleOrNull()
        val doseValid = dose.isBlank() || (parsedDose != null && parsedDose.isFinite() && parsedDose > 0)
        Button(onClick = {
            if (name.isNotBlank() && doseValid) {
                scope.launch {
                    val medication = catalog.firstOrNull { it.name.equals(name.trim(), ignoreCase = true) }
                        ?: MedicationEntity(UUID.randomUUID().toString(), name.trim(), null, doseUnit.ifBlank { null }, null)
                            .also { repository.saveMedication(it) }
                    repository.saveMedicationEntry(
                        MedicationEntryEntity(
                            id = UUID.randomUUID().toString(),
                            medicationId = medication.id,
                            medicationNameSnapshot = medication.name,
                            dose = parsedDose,
                            doseUnit = doseUnit.ifBlank { null },
                            takenAt = takenAt,
                            comment = comment.ifBlank { null },
                        )
                    )
                    name = ""; dose = ""; comment = ""
                    takenAt = System.currentTimeMillis()
                }
            }
        }, enabled = name.isNotBlank() && doseValid) { Text("Записать приём") }
        Text("История приёма", style = MaterialTheme.typography.titleMedium)
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(entries, key = { it.id }) { item ->
                Row(horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.weight(1f)) {
                        Text("${item.medicationNameSnapshot} · ${item.dose ?: "—"} ${item.doseUnit ?: ""}")
                        if (!item.comment.isNullOrBlank()) Text(item.comment)
                    }
                    TextButton(onClick = { scope.launch { repository.deleteMedicationEntry(item.id) } }) {
                        Text("Удалить")
                    }
                }
            }
        }
    }
}

@Composable
private fun ReportsScreen(repository: JournalRepository) {
    val context = LocalContext.current
    val pressure by repository.pressureMeasurements().collectAsState(initial = emptyList())
    val glucose by repository.glucoseMeasurements().collectAsState(initial = emptyList())
    val medicationEntries by repository.medicationEntries().collectAsState(initial = emptyList())
    var periodDays by remember { mutableIntStateOf(30) }
    var exportMessage by remember { mutableStateOf<String?>(null) }
    val now = System.currentTimeMillis()
    val cutoff = if (periodDays == 0) 0L else now - periodDays * 24L * 60L * 60L * 1000L
    val filteredPressure = pressure.filter { it.measuredAt >= cutoff }
    val filteredGlucose = glucose.filter { it.measuredAt >= cutoff }
    val filteredMedication = medicationEntries.filter { it.takenAt >= cutoff }
    val dateFormatter = remember { java.text.DateFormat.getDateTimeInstance() }
    val spreadsheetRows = buildList {
        add(listOf("Тип", "Дата", "Значение", "Единица", "Пульс", "Комментарий"))
        filteredPressure.forEach {
            add(listOf(
                "Давление",
                dateFormatter.format(java.util.Date(it.measuredAt)),
                "${it.systolic}/${it.diastolic}",
                "мм рт. ст.",
                it.pulse?.toString().orEmpty(),
                it.comment.orEmpty(),
            ))
        }
        filteredGlucose.forEach {
            add(listOf(
                "Глюкоза",
                dateFormatter.format(java.util.Date(it.measuredAt)),
                it.glucoseValue?.toString().orEmpty(),
                it.glucoseUnit.orEmpty(),
                "",
                it.comment.orEmpty(),
            ))
        }
        filteredMedication.forEach {
            add(listOf(
                "Медикамент",
                dateFormatter.format(java.util.Date(it.takenAt)),
                "${it.medicationNameSnapshot} ${it.dose ?: ""}",
                it.doseUnit.orEmpty(),
                "",
                it.comment.orEmpty(),
            ))
        }
    }
    val reportLines = buildList {
        add("HealthJournal — отчёт")
        add("Период: " + if (periodDays == 0) "вся история" else "последние $periodDays дней")
        add("")
        add("ДАВЛЕНИЕ")
        filteredPressure.forEach {
            add("${dateFormatter.format(java.util.Date(it.measuredAt))}: ${it.systolic}/${it.diastolic} мм рт. ст.; пульс ${it.pulse ?: "—"}; ${it.comment.orEmpty()}")
        }
        add("")
        add("ГЛЮКОЗА")
        filteredGlucose.forEach {
            add("${dateFormatter.format(java.util.Date(it.measuredAt))}: ${it.glucoseValue ?: "—"} ${it.glucoseUnit.orEmpty()}; ${it.comment.orEmpty()}")
        }
        add("")
        add("МЕДИКАМЕНТЫ")
        filteredMedication.forEach {
            add("${dateFormatter.format(java.util.Date(it.takenAt))}: ${it.medicationNameSnapshot} ${it.dose ?: ""} ${it.doseUnit.orEmpty()}; ${it.comment.orEmpty()}")
        }
    }

    val exportLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("text/csv"),
    ) { uri ->
        if (uri != null) {
            val csv = spreadsheetRows.joinToString("\r\n") { row ->
                row.joinToString(",") { field -> csvEscape(field) }
            }
            runCatching {
                context.contentResolver.openOutputStream(uri)?.bufferedWriter(Charsets.UTF_8)?.use {
                    it.write("\uFEFF")
                    it.write(csv)
                } ?: error("Не удалось открыть файл для записи")
            }.onSuccess {
                exportMessage = "CSV сохранён"
            }.onFailure {
                exportMessage = it.message ?: "Не удалось создать CSV"
            }
        }
    }

    val pdfLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/pdf"),
    ) { uri ->
        if (uri != null) {
            runCatching { writeReportPdf(context, uri, reportLines) }
                .onSuccess { exportMessage = "PDF сохранён" }
                .onFailure { exportMessage = it.message ?: "Не удалось создать PDF" }
        }
    }

    val xlsxLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
    ) { uri ->
        if (uri != null) {
            runCatching { XlsxReportWriter.write(context, uri, spreadsheetRows) }
                .onSuccess { exportMessage = "Excel-файл сохранён" }
                .onFailure { exportMessage = it.message ?: "Не удалось создать Excel-файл" }
        }
    }

    Page("Отчёты") {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(7, 30, 90, 0).forEach { days ->
                Button(onClick = { periodDays = days }, enabled = periodDays != days) {
                    Text(if (days == 0) "Всё" else "$days дн.")
                }
            }
        }
        Text("Давление: ${filteredPressure.size} записей")
        Text("Глюкоза: ${filteredGlucose.size} записей")
        Text("Приём медикаментов: ${filteredMedication.size} записей")
        Button(onClick = {
            val suffix = if (periodDays == 0) "all" else "${periodDays}d"
            exportLauncher.launch("healthjournal-$suffix.csv")
        }) {
            Text("Экспортировать CSV")
        }
        Button(onClick = {
            val suffix = if (periodDays == 0) "all" else "${periodDays}d"
            pdfLauncher.launch("healthjournal-$suffix.pdf")
        }) {
            Text("Экспортировать PDF")
        }
        Button(onClick = {
            val suffix = if (periodDays == 0) "all" else "${periodDays}d"
            xlsxLauncher.launch("healthjournal-$suffix.xlsx")
        }) {
            Text("Экспортировать Excel")
        }
        exportMessage?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
    }
}

private fun writeReportPdf(
    context: android.content.Context,
    uri: android.net.Uri,
    lines: List<String>,
) {
    val document = android.graphics.pdf.PdfDocument()
    val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
    var pageNumber = 1
    var page = document.startPage(
        android.graphics.pdf.PdfDocument.PageInfo.Builder(595, 842, pageNumber).create()
    )
    var y = 52f
    try {
        lines.forEachIndexed { index, line ->
            val size = if (index == 0) 18f else 11f
            paint.textSize = size
            val chunks = if (line.isBlank()) listOf("") else line.chunked(82)
            chunks.forEach { chunk ->
                if (y > 800f) {
                    document.finishPage(page)
                    pageNumber += 1
                    page = document.startPage(
                        android.graphics.pdf.PdfDocument.PageInfo.Builder(595, 842, pageNumber).create()
                    )
                    y = 52f
                }
                if (chunk.isNotEmpty()) page.canvas.drawText(chunk, 40f, y, paint)
                y += if (index == 0) 28f else 18f
            }
        }
        document.finishPage(page)
        context.contentResolver.openOutputStream(uri)?.use { document.writeTo(it) }
            ?: error("Не удалось открыть файл для записи")
    } finally {
        document.close()
    }
}

private fun csvEscape(value: String): String =
    "\"" + value.replace("\"", "\"\"") + "\""


private fun conflictSummary(entityType: String, json: String): String {
    val data = runCatching { JSONObject(json) }.getOrNull() ?: return "Данные недоступны"
    return when (entityType) {
        "measurement" -> {
            if (data.optString("kind") == "pressure") {
                "${data.optString("systolic", "—")}/${data.optString("diastolic", "—")} мм рт. ст."
            } else {
                "${data.optString("value", "—")} ${data.optString("unit", "")}"
            }
        }
        "medication" -> data.optString("name", "Медикамент")
        else -> {
            val name = data.optString("medication_name_snapshot", "Приём медикамента")
            val dose = data.optString("dose", "")
            val unit = data.optString("dose_unit", "")
            listOf(name, dose, unit).filter { it.isNotBlank() }.joinToString(" ")
        }
    }
}
