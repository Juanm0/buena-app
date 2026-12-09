<?php
declare(strict_types=1);

const EDITOR_PASSWORD_SHA256 = '5c670b3aa4b59380e42d3266a63464b7eac708578441308b456f455ac135c6af';
const MAX_PLAYLIST_BYTES = 524288;

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store, no-cache, must-revalidate, max-age=0');
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: same-origin');

$https = isset($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== '' && strtolower((string) $_SERVER['HTTPS']) !== 'off';
session_name('xuper_editor');
session_set_cookie_params([
    'lifetime' => 0,
    'path' => '/',
    'secure' => $https,
    'httponly' => true,
    'samesite' => 'Strict',
]);
session_start();

function respond(int $status, array $body): never
{
    http_response_code($status);
    echo json_encode($body, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function require_same_origin(): void
{
    $origin = $_SERVER['HTTP_ORIGIN'] ?? '';
    if ($origin === '') {
        return;
    }
    $originHost = parse_url($origin, PHP_URL_HOST);
    $requestHost = explode(':', (string) ($_SERVER['HTTP_HOST'] ?? ''), 2)[0];
    if (!is_string($originHost) || !hash_equals(strtolower($requestHost), strtolower($originHost))) {
        respond(403, ['error' => 'Origen no permitido.']);
    }
}

function read_json_body(): array
{
    $raw = file_get_contents('php://input', false, null, 0, MAX_PLAYLIST_BYTES + 8192);
    if ($raw === false || strlen($raw) > MAX_PLAYLIST_BYTES + 8192) {
        respond(413, ['error' => 'La solicitud es demasiado grande.']);
    }
    $data = json_decode($raw, true);
    if (!is_array($data)) {
        respond(400, ['error' => 'Solicitud JSON inválida.']);
    }
    return $data;
}

$action = (string) ($_GET['action'] ?? '');
$method = strtoupper((string) ($_SERVER['REQUEST_METHOD'] ?? 'GET'));
$playlistPath = __DIR__ . DIRECTORY_SEPARATOR . 'argentina.txt';

if ($action === 'login') {
    if ($method !== 'POST') {
        respond(405, ['error' => 'Método no permitido.']);
    }
    require_same_origin();
    $data = read_json_body();
    $password = $data['password'] ?? null;
    if (!is_string($password) || !hash_equals(EDITOR_PASSWORD_SHA256, hash('sha256', $password))) {
        usleep(350000);
        respond(401, ['error' => 'Contraseña incorrecta.']);
    }
    session_regenerate_id(true);
    $_SESSION['editor_authenticated'] = true;
    $_SESSION['editor_last_activity'] = time();
    respond(200, ['ok' => true]);
}

if ($action === 'logout') {
    if ($method !== 'POST') {
        respond(405, ['error' => 'Método no permitido.']);
    }
    require_same_origin();
    $_SESSION = [];
    if (ini_get('session.use_cookies')) {
        $params = session_get_cookie_params();
        setcookie(session_name(), '', [
            'expires' => time() - 42000,
            'path' => $params['path'],
            'domain' => $params['domain'],
            'secure' => $params['secure'],
            'httponly' => $params['httponly'],
            'samesite' => $params['samesite'] ?? 'Strict',
        ]);
    }
    session_destroy();
    respond(200, ['ok' => true]);
}

if (empty($_SESSION['editor_authenticated'])) {
    respond(401, ['error' => 'Iniciá sesión para acceder al editor.']);
}
if (time() - (int) ($_SESSION['editor_last_activity'] ?? 0) > 7200) {
    $_SESSION = [];
    session_destroy();
    respond(401, ['error' => 'La sesión venció. Volvé a ingresar.']);
}
$_SESSION['editor_last_activity'] = time();

if ($action === 'read') {
    if ($method !== 'GET') {
        respond(405, ['error' => 'Método no permitido.']);
    }
    $content = @file_get_contents($playlistPath);
    if ($content === false) {
        respond(500, ['error' => 'No se pudo leer argentina.txt.']);
    }
    respond(200, ['content' => $content]);
}

if ($action === 'save') {
    if ($method !== 'POST') {
        respond(405, ['error' => 'Método no permitido.']);
    }
    require_same_origin();
    $data = read_json_body();
    $content = $data['content'] ?? null;
    if (!is_string($content) || strlen($content) > MAX_PLAYLIST_BYTES) {
        respond(413, ['error' => 'La lista debe pesar menos de 512 KB.']);
    }
    $content = preg_replace("/^\xEF\xBB\xBF/", '', $content) ?? $content;
    $content = str_replace(["\r\n", "\r"], "\n", $content);
    if (!preg_match('/\A#EXTM3U(?:\n|\z)/', $content) || !preg_match_all('/^#EXTINF:/m', $content, $matches)) {
        respond(422, ['error' => 'La lista debe comenzar con #EXTM3U y contener al menos un canal #EXTINF.']);
    }
    if (count($matches[0]) < 1) {
        respond(422, ['error' => 'La lista no contiene canales.']);
    }
    $content = rtrim($content, "\n") . "\n";
    $tempPath = tempnam(__DIR__, '.argentina-');
    if ($tempPath === false) {
        respond(500, ['error' => 'No se pudo preparar el archivo para guardar.']);
    }
    $written = @file_put_contents($tempPath, $content, LOCK_EX);
    if ($written !== strlen($content)) {
        @unlink($tempPath);
        respond(500, ['error' => 'No se pudo escribir el archivo temporal.']);
    }
    @chmod($tempPath, 0644);
    if (!@rename($tempPath, $playlistPath)) {
        @unlink($tempPath);
        respond(500, ['error' => 'No se pudo actualizar argentina.txt.']);
    }
    @chmod($playlistPath, 0644);
    respond(200, ['ok' => true, 'channels' => count($matches[0])]);
}

respond(404, ['error' => 'Acción desconocida.']);
