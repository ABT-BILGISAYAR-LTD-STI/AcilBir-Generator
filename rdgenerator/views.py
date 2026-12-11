import io
import logging
from pathlib import Path
from django.http import HttpResponse, JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404
from django.core.files.base import ContentFile
import os
import secrets
import re
import requests
import base64
import json
import uuid
import pyzipper
import time
from django.conf import settings as _settings
from django.db.models import Q
from .forms import GenerateForm, HEX_COLOR_RE
from .advanced_keys import ADVANCED_KEYS
from .models import GithubRun
from .auth import verify_token
from .versions import latest_release_version
from PIL import Image
from urllib.parse import quote

logger = logging.getLogger(__name__)

# get_png, download and save_custom_client build file paths from request values;
# only accept a UUID and a plain file name so "../" or absolute paths cannot escape png/ and exe/.
_UUID_RE = re.compile(r'^[0-9a-fA-F-]{36}$')
_NAME_RE = re.compile(r'^[\w.-]+$')

def _safe_parts(uuid_val, filename):
    if not uuid_val or not _UUID_RE.match(uuid_val):
        return False
    if filename is not None and (not _NAME_RE.match(filename) or filename.startswith('.')):
        return False
    return True


def _norm_hex_color(value):
    """Return canonical #RRGGBB, or '' for blank/invalid (stock color).

    The workflows receive this as a step env var and interpolate it into Dart
    0xAARRGGBB literals, so nothing but validated hex may reach them.
    """
    value = value if isinstance(value, str) else ''
    value = value.strip()
    if not value or not HEX_COLOR_RE.match(value):
        return ''
    return '#' + value.lstrip('#').upper()


def get_full_url(request):
    """URL the GitHub workflow uses to reach this server. GENURL wins over the
    request host, which can be an internal address behind a reverse proxy."""
    if _settings.GENURL:
        genurl = _settings.GENURL.rstrip('/')
        if '://' in genurl:
            return genurl
        return f"{_settings.PROTOCOL}://{genurl}"
    return f"{_settings.PROTOCOL}://{request.get_host()}"


def generate_custom_client(params, full_url):
    """
    Core generation logic shared by web form and JSON API.

    Args:
        params: dict containing all configuration fields (keys match GenerateForm field names)
        full_url: the full URL of this service (protocol + host)

    Returns:
        dict with 'success' key. On success: includes 'uuid', 'filename', 'platform', 'log_url'.
        On failure: includes 'error' and optionally 'status_code'.
    """
    user_secret = params.get('sh_secret_field', '')
    selfhosted = (_settings.SH_SECRET == user_secret)
    platform = params.get('platform', 'windows')
    version = params.get('version') or latest_release_version()
    app_version = params.get('app_version', '')
    variant = params.get('variant', 'client')
    delayFix = params.get('delayFix', True)
    xOffline = params.get('xOffline', False)
    hidecm = params.get('hidecm', False)
    removeNewVersionNotif = params.get('removeNewVersionNotif', False)
    update_public_key = params.get('update_public_key', '')
    # If a custom update public key is provided, force the "remove new version
    # notification" behaviour off so the client keeps checking for updates via
    # the self-hosted update URL instead.
    if update_public_key:
        removeNewVersionNotif = False
    server = params.get('serverIP', '')
    serverPort = params.get('serverPort', '')
    key = params.get('key', '')
    apiServer = params.get('apiServer', '')
    urlLink = params.get('urlLink', '')
    downloadLink = params.get('downloadLink', '')
    if not server or server == 'rs-ny.rustdesk.com':
        server = 'acilbir.com'
    if not serverPort:
        serverPort = '21116'
    if not key or key == 'OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw=':
        key = 'ctqWJG3PIl9bk3h3Obs8HPS4wRZzCuZPhsjuSlwzhpE='
    if not apiServer or apiServer.startswith('rs-ny.rustdesk.com'):
        apiServer = "https://acilbir.com"
    elif not apiServer.startswith('http://') and not apiServer.startswith('https://'):
        apiServer = f"https://{apiServer}"
    if not urlLink:
        urlLink = "https://acilbir.com"
    if not downloadLink:
        platform_name_map = {
            'windows': 'Windows',
            'windows-x86': 'Windows-x86',
            'linux': 'Linux',
            'android': 'Android',
            'macos': 'macOS'
        }
        p_name = platform_name_map.get(platform, 'Windows')
        if variant == 'admin':
            downloadLink = f"https://acilbir.com/api/client-downloads/download/admin-{p_name}"
        elif variant == 'beta':
            downloadLink = f"https://acilbir.com/api/client-downloads/download/beta-{p_name}"
        else:
            downloadLink = f"https://acilbir.com/api/client-downloads/download/{p_name}"
    direction = params.get('direction', 'both')
    installation = params.get('installation', 'installationY')
    settings = params.get('settings', 'settingsY')
    appname_display = params.get('appname', '')
    if not appname_display:
        appname_display = "AcilBir"
    appname = re.sub(r"[:|\/]", "", appname_display).replace(" ", "")
    filename = params.get('exename', 'AcilBir')
    compname = params.get('compname', '')
    if not compname:
        compname = "ABT Bilgisayar Programlama ve Tic.Ltd.Sti."
    androidappid = params.get('androidappid', '')
    if not androidappid:
        androidappid = "com.acilbir.app"
    compname = compname.replace("&","\\&")
    permPass = params.get('permanentPassword', '')
    theme = params.get('theme', 'system')
    themeDorO = params.get('themeDorO', 'default')
    # Optional Flutter theme colours; blank means "leave the stock colour".
    themeColor = _norm_hex_color(params.get('themeColor', ''))
    themeSurfaceLight = _norm_hex_color(params.get('themeSurfaceLight', ''))
    themeSurfaceDark = _norm_hex_color(params.get('themeSurfaceDark', ''))
    themeMeColor = _norm_hex_color(params.get('themeMeColor', ''))
    passApproveMode = params.get('passApproveMode', 'password-click')
    verificationMethod = params.get('verificationMethod') or 'use-both-passwords'
    if verificationMethod not in ('use-temporary-password', 'use-permanent-password', 'use-both-passwords'):
        verificationMethod = 'use-both-passwords'
    denyLan = params.get('denyLan', False)
    enableDirectIP = params.get('enableDirectIP', False)
    autoClose = params.get('autoClose', False)
    permissionsType = params.get('permissionsType', 'custom')
    enableKeyboard = params.get('enableKeyboard', True)
    enableClipboard = params.get('enableClipboard', True)
    enableFileTransfer = params.get('enableFileTransfer', True)
    enableAudio = params.get('enableAudio', True)
    enableTCP = params.get('enableTCP', True)
    enableRemoteRestart = params.get('enableRemoteRestart', True)
    enableRecording = params.get('enableRecording', True)
    enableBlockingInput = params.get('enableBlockingInput', True)
    enableRemoteModi = params.get('enableRemoteModi', False)
    removeWallpaper = params.get('removeWallpaper', True)
    allowDrmCapture = params.get('allowDrmCapture', False)
    defaultManual = params.get('defaultManual', '')
    overrideManual = params.get('overrideManual', '')
    enablePrinter = params.get('enablePrinter', True)
    enableCamera = params.get('enableCamera', True)
    enableTerminal = params.get('enableTerminal', True)

    if all(char.isascii() for char in filename):
        filename = re.sub(r'[^\w\s-]', '_', filename).strip()
        filename = filename.replace(" ","_")
    else:
        filename = "AcilBir"
    if not all(char.isascii() for char in appname):
        appname = "AcilBir"
    # Treat "RustDesk" as the default name too, so the app-name key and the
    # workflow's directory rename stay in sync.
    if appname.lower() == "rustdesk":
        appname = "rustdesk"
    myuuid = str(uuid.uuid4())

    try:
        iconfile = params.get('iconfile')
        if not iconfile:
            iconfile = params.get('iconbase64')
        iconlink_url, iconlink_uuid, iconlink_file = save_png(iconfile,myuuid,full_url,"icon.png")
    except Exception as e:
        logger.info("failed to get icon, using default: %s", e)
        iconlink_url = "false"
        iconlink_uuid = "false"
        iconlink_file = "false"
    try:
        logofile = params.get('logofile')
        if not logofile:
            logofile = params.get('logobase64')
        logolink_url, logolink_uuid, logolink_file = save_png(logofile,myuuid,full_url,"logo.png")
    except Exception as e:
        logger.info("failed to get logo: %s", e)
        logolink_url = "false"
        logolink_uuid = "false"
        logolink_file = "false"
    try:
        privacyfile = params.get('privacyfile')
        if not privacyfile:
            privacyfile = params.get('privacybase64')
        privacylink_url, privacylink_uuid, privacylink_file = save_png(privacyfile,myuuid,full_url,"privacy.png")
    except Exception as e:
        logger.info("failed to get privacy screen: %s", e)
        privacylink_url = "false"
        privacylink_uuid = "false"
        privacylink_file = "false"

    ###create the custom.txt json here and send in as inputs below
    decodedCustom = {}
    if direction != "both":
        decodedCustom['conn-type'] = direction
    if installation == "installationN":
        decodedCustom['disable-installation'] = 'Y'
    if settings == "settingsN":
        decodedCustom['disable-settings'] = 'Y'
    if appname.lower() != "rustdesk" and appname_display != "":
        decodedCustom['app-name'] = appname_display

    # Permissions and security settings are enforced (override) so they also
    # apply on machines that already have a saved RustDesk configuration.
    # Anything placed in default-settings loses to a value the user (or a
    # previous installation) already stored.
    decodedCustom['override-settings'] = {}
    decodedCustom['default-settings'] = {}
    override = decodedCustom['override-settings']
    default = decodedCustom['default-settings']

    # Enable auto-update and AcilBir relay/service defaults
    default['allow-auto-update'] = 'Y'
    default['allow-always-relay'] = 'Y'
    default['force-always-relay'] = 'N'
    default['stop-service'] = 'N'

    # Remove the "Powered by <app>" link entirely. RustDesk ships a built-in
    # option for this that BOTH the Flutter UI (loadPowered) and the Sciter UI
    # check; unlike rewriting the powered_by_me translation, it removes the
    # element instead of leaving an empty (still clickable) label behind.
    override['hide-powered-by-me'] = 'Y'
    if permPass != "":
        decodedCustom['password'] = permPass

    if theme != "system":
        if themeDorO == "default":
            if platform == "windows-x86":
                decodedCustom['default-settings']['allow-darktheme'] = 'Y' if theme == "dark" else 'N'
            else:
                decodedCustom['default-settings']['theme'] = theme
        elif themeDorO == "override":
            if platform == "windows-x86":
                decodedCustom['override-settings']['allow-darktheme'] = 'Y' if theme == "dark" else 'N'
            else:
                decodedCustom['override-settings']['theme'] = theme
    # enable-lan-discovery and allow-auto-disconnect are read through
    # Config::get_option, so they must live in a settings map.  A top-level
    # key would only land in HARD_SETTINGS and be ignored by get_option.
    override['enable-lan-discovery'] = 'N' if denyLan else 'Y'
    override['allow-auto-disconnect'] = 'Y' if autoClose else 'N'

    # The permission checkboxes are disabled by the form for "full" and
    # "view", so disabled inputs are not submitted.  Derive those two modes
    # explicitly instead of trusting the missing parameters.
    if permissionsType == "full":
        enableKeyboard = enableClipboard = enableFileTransfer = True
        enableAudio = enableTCP = enableRemoteRestart = enableRecording = True
        enableBlockingInput = enableRemoteModi = True
        enablePrinter = enableCamera = enableTerminal = True
    elif permissionsType == "view":
        enableKeyboard = enableClipboard = enableFileTransfer = False
        enableAudio = enableTCP = enableRemoteRestart = enableRecording = False
        enableBlockingInput = enableRemoteModi = False
        enablePrinter = enableCamera = enableTerminal = False

    default['verification-method'] = verificationMethod

    override['access-mode'] = permissionsType
    override['enable-keyboard'] = 'Y' if enableKeyboard else 'N'
    override['enable-clipboard'] = 'Y' if enableClipboard else 'N'
    override['enable-file-transfer'] = 'Y' if enableFileTransfer else 'N'
    override['enable-audio'] = 'Y' if enableAudio else 'N'
    override['enable-tunnel'] = 'Y' if enableTCP else 'N'
    override['enable-remote-restart'] = 'Y' if enableRemoteRestart else 'N'
    override['enable-record-session'] = 'Y' if enableRecording else 'N'
    override['enable-block-input'] = 'Y' if enableBlockingInput else 'N'
    override['allow-remote-config-modification'] = 'Y' if enableRemoteModi else 'N'
    override['direct-server'] = 'Y' if enableDirectIP else 'N'
    # hide_cm() only returns true with approve-mode=password,
    # verification-method=use-permanent-password and a permanent password, so do
    # not advertise the feature when it cannot work.
    effective_hidecm = bool(
        hidecm and permPass and verificationMethod == 'use-permanent-password'
    )
    override['approve-mode'] = 'password' if effective_hidecm else passApproveMode
    override['allow-hide-cm'] = 'Y' if effective_hidecm else 'N'
    override['allow-remove-wallpaper'] = 'Y' if removeWallpaper else 'N'
    # Wayland DRM capture is compiled into 1.5.4+ Linux builds and stays off at
    # runtime until allow-drm-capture is on.  override-settings also applies to
    # machines that already saved a config with the option off.
    if allowDrmCapture:
        override['allow-drm-capture'] = 'Y'
    override['enable-remote-printer'] = 'Y' if enablePrinter else 'N'
    override['enable-camera'] = 'Y' if enableCamera else 'N'
    override['enable-terminal'] = 'Y' if enableTerminal else 'N'
    if direction == 'incoming':
        override['custom-rendezvous-server'] = server
        override['api-server'] = apiServer

    # Some keys are only read from HARD_SETTINGS and never from a
    # default-settings/override-settings map.  Route those to the top level
    # when an advanced user enters them in either manual box.
    hard_custom_keys = {
        'conn-type',
        'password',
        'salt',
        'app-name',
        'disable-installation',
        'disable-settings',
        'disable-tcp-listen',
        'disable-ab',
        'disable-account',
    }

    def apply_manual_settings(lines, target):
        for line in lines.splitlines():
            if '=' in line:
                k, value = line.split('=', 1)
                k = k.strip()
                value = value.strip()
                if k in hard_custom_keys:
                    decodedCustom[k] = value
                else:
                    target[k] = value

    if defaultManual:
        apply_manual_settings(defaultManual, decodedCustom['default-settings'])

    if overrideManual:
        apply_manual_settings(overrideManual, decodedCustom['override-settings'])
    
    decodedCustomJson = json.dumps(decodedCustom)

    string_bytes = decodedCustomJson.encode("ascii")
    base64_bytes = base64.b64encode(string_bytes)
    encodedCustom = base64_bytes.decode("ascii")

    ####from here run the github action, we need user, repo, access token.
    if platform == 'windows':
        url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-windows.yml/dispatches'
        if selfhosted:
            url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/sh-generator-windows.yml/dispatches'
    elif platform == 'windows-x86':
        url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-windows-x86.yml/dispatches'
    elif platform == 'linux':
        url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-linux.yml/dispatches'
    elif platform == 'android':
        url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-android.yml/dispatches'
    elif platform == 'macos':
        url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-macos.yml/dispatches'
    else:
        url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-windows.yml/dispatches'
        if selfhosted:
            url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/sh-generator-windows.yml/dispatches'

    inputs_raw = {
        "server": server,
        "serverPort": serverPort,
        "key": key,
        "apiServer": apiServer,
        "custom": encodedCustom,
        "uuid": myuuid,
        "iconlink_url": iconlink_url,
        "iconlink_uuid": iconlink_uuid,
        "iconlink_file": iconlink_file,
        "logolink_url": logolink_url,
        "logolink_uuid": logolink_uuid,
        "logolink_file": logolink_file,
        "privacylink_url": privacylink_url,
        "privacylink_uuid": privacylink_uuid,
        "privacylink_file": privacylink_file,
        "appname": appname,
        "genurl": _settings.GENURL or full_url,
        "themeColor": themeColor,
        "themeSurfaceLight": themeSurfaceLight,
        "themeSurfaceDark": themeSurfaceDark,
        "themeMeColor": themeMeColor,
        "urlLink": urlLink,
        "downloadLink": downloadLink,
        "delayFix": 'true' if delayFix else 'false',
        "rdgen": 'true',
        "xOffline": 'true' if xOffline else 'false',
        "removeNewVersionNotif": 'true' if removeNewVersionNotif else 'false',
        "update_public_key": update_public_key,
        "compname": compname,
        "androidappid": androidappid,
        "filename": filename,
        "token": _settings.GHBEARER,
        "variant": variant if variant else 'client',
        "version": version
    }

    temp_json_path = f"data_{uuid.uuid4()}.json"
    zip_filename = f"secrets_{uuid.uuid4()}.zip"
    zip_path = "temp_zips/%s" % (zip_filename)
    Path("temp_zips").mkdir(parents=True, exist_ok=True)

    with open(temp_json_path, "w") as f:
        json.dump(inputs_raw, f)

    with pyzipper.AESZipFile(zip_path, 'w', compression=pyzipper.ZIP_LZMA, encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(_settings.ZIP_PASSWORD.encode())
        zf.write(temp_json_path, arcname="secrets.json")

    if os.path.exists(temp_json_path):
        os.remove(temp_json_path)

    zipJson = {}
    zipJson['url'] = full_url
    zipJson['file'] = zip_filename

    zip_url = json.dumps(zipJson)

    data = {
        "ref": _settings.GHBRANCH,
        "inputs": {
            "version": version,
            "app_version": app_version,
            "zip_url": zip_url
        },
        "return_run_details": True
    } 
    headers = {
        'Accept':  'application/vnd.github+json',
        'Content-Type': 'application/json',
        'Authorization': 'Bearer '+_settings.GHBEARER,
        'X-GitHub-Api-Version': '2022-11-28'
    }
    new_github_run = GithubRun(
        uuid=myuuid,
        status="Starting generator...please wait"
    )
    try:
        response = requests.post(url, json=data, headers=headers)
        if response.status_code == 204 or response.status_code == 200:
            github_data = response.json() if response.status_code == 200 else {}
            logger.info("%s", github_data)
            run_id = github_data.get('workflow_run_id', 0)
            log_url = github_data.get('html_url', '')
            if run_id == 0:
                time.sleep(3)  # Give GitHub a moment to register the run
                try:
                    runs_url = f"https://api.github.com/repos/{_settings.GHUSER}/{_settings.REPONAME}/actions/runs?per_page=5&event=workflow_dispatch"
                    runs_resp = requests.get(runs_url, headers=headers)
                    if runs_resp.status_code == 200:
                        runs_data = runs_resp.json()
                        for run in runs_data.get('workflow_runs', []):
                            if run.get('status') in ('queued', 'in_progress', 'waiting'):
                                run_id = run['id']
                                log_url = run.get('html_url', '')
                                break
                except Exception as e:
                    logger.warning("Could not find run ID: %s", e)
            new_github_run.github_run_id = run_id
            new_github_run.status = "in_progress"
            new_github_run.save()

            return {
                "success": True,
                "uuid": myuuid,
                "filename": filename,
                "platform": platform,
                "log_url": log_url,
                "version": version
            }
        else:
            return {
                "success": False,
                "error": f"GitHub rejected the start request. Status: {response.status_code}, Msg: {response.text}",
                "status_code": 500
            }
    except Exception as e:
        return {
            "success": False,
            "error": f"Connection error: {str(e)}",
            "status_code": 500
        }


def _get_run_status(uuid_val):
    """
    Core status-check logic shared by web form and JSON API.

    Args:
        uuid_val: the UUID string of the generation run

    Returns:
        dict with 'found', 'status', 'github_log_url', and optionally 'gh_run'.
        If not found, 'found' is False.
    """
    try:
        gh_run = GithubRun.objects.get(uuid=uuid_val)
    except GithubRun.DoesNotExist:
        return {"found": False}

    github_log_url = f"https://github.com/{_settings.GHUSER}/{_settings.REPONAME}/actions/runs/{gh_run.github_run_id}"

    if gh_run.status not in ['success', 'failure', 'cancelled', 'timed_out', 'skipped']:
        headers = {
            "Authorization": f"Bearer {_settings.GHBEARER}",
            "Accept": "application/vnd.github+json"
        }
        api_url = f"https://api.github.com/repos/{_settings.GHUSER}/{_settings.REPONAME}/actions/runs/{gh_run.github_run_id}"
        
        try:
            gh_response = requests.get(api_url, headers=headers)
            if gh_response.status_code == 200:
                gh_data = gh_response.json()
                
                if gh_data.get('status') == 'completed':
                    gh_run.status = gh_data.get('conclusion', gh_run.status)
                    gh_run.save()
        except Exception as e:
            logger.warning(f"Error checking GitHub: {e}")

    return {
        "found": True,
        "status": gh_run.status,
        "github_log_url": github_log_url,
        "gh_run": gh_run
    }


def generator_view(request):
    if request.method == 'POST':
        form = GenerateForm(request.POST, request.FILES)
        if form.is_valid():
            params = form.cleaned_data
            full_url = get_full_url(request)
            result = generate_custom_client(params, full_url)
            if result['success']:
                return render(request, 'waiting.html', {
                    'filename': result['filename'],
                    'uuid': result['uuid'],
                    'status': "Starting generator...please wait",
                    'platform': result['platform'],
                    'log_url': result['log_url'],
                    'version': result.get('version', '1.4.10-1')
                })
            else:
                return JsonResponse({"error": result['error']}, status=result.get('status_code', 500))
    else:
        form = GenerateForm()
    return render(request, 'generator.html', {
        'form': form,
        'advanced_keys': ADVANCED_KEYS,
    })


def _expected_files_for_platform(filename, platform):
    """Return the list of expected output filenames for a given platform."""
    if platform == 'windows':
        return [f"{filename}.exe", f"{filename}.msi"]
    elif platform == 'windows-x86':
        return [f"{filename}.exe"]
    elif platform == 'linux':
        return [
            f"{filename}-x86_64.deb",
            f"{filename}-x86_64.rpm",
            f"{filename}-suse-x86_64.rpm",
            f"{filename}-x86_64.pkg.tar.zst",
            f"{filename}-aarch64.deb",
            f"{filename}-aarch64.rpm",
            f"{filename}-suse-aarch64.rpm",
            f"{filename}-x86_64.AppImage",
            f"{filename}-aarch64.AppImage",
            f"{filename}-x86_64.flatpak",
            f"{filename}-aarch64.flatpak",
        ]
    elif platform == 'android':
        return [
            f"{filename}-aarch64.apk",
            f"{filename}-x86_64.apk",
            f"{filename}-armv7.apk",
        ]
    elif platform == 'macos':
        return [
            f"{filename}-x86_64.dmg",
            f"{filename}-aarch64.dmg",
        ]
    return []


def check_for_file(request):
    filename = request.GET.get('filename')
    uuid_val = request.GET.get('uuid')
    platform = request.GET.get('platform')
    version = request.GET.get('version', '1.4.10-1')

    result = _get_run_status(uuid_val)
    if not result['found']:
        from django.http import Http404
        raise Http404("Run not found")

    gh_run = result['gh_run']
    github_log_url = result['github_log_url']

    if gh_run.status == "success":
        expected = _expected_files_for_platform(filename, platform)
        existing_files = []
        missing_files = []
        for f in expected:
            file_path = os.path.join('exe', uuid, f)
            if os.path.isfile(file_path):
                existing_files.append(f)
            else:
                missing_files.append(f)

        return render(request, 'generated.html', {
            'filename': filename,
            'uuid': uuid_val,
            'platform': platform,
            'version': version,
            'existing_files': existing_files,
            'missing_files': missing_files,
            'github_log_url': github_log_url,
        })
        
    elif gh_run.status in ['failure', 'cancelled', 'timed_out', 'skipped', 'action_required']:
        return render(request, 'failure.html', {
            'log_url': github_log_url, 
            'filename': filename, 
            'uuid': uuid_val, 
            'platform': platform,
            'status': gh_run.status,
            'version': version
        })
        
    else:
        return render(request, 'waiting.html', {
            'filename': filename, 
            'uuid': uuid_val, 
            'status': gh_run.status, 
            'platform': platform, 
            'log_url': github_log_url,
            'version': version
        })


def download(request):
    filename = request.GET.get('filename')
    uuid_val = request.GET.get('uuid')
    client_version = request.GET.get('version', '1.5.0')
    
    if not _safe_parts(uuid_val, filename):
        return HttpResponseForbidden("Invalid filename")

    from django.shortcuts import redirect
    
    try:
        gh_user = _settings.GHUSER
        gh_repo = _settings.REPONAME
        
        tag_candidates = [f"v{client_version}"]
        if uuid_val:
            tag_candidates.append(f"v{client_version}-{uuid_val}")
        
        for tag_name in tag_candidates:
            github_url = f"https://github.com/{gh_user}/{gh_repo}/releases/download/{tag_name}/{filename}"
            try:
                head_resp = requests.head(github_url, allow_redirects=True, timeout=10)
                if head_resp.status_code == 200:
                    return redirect(github_url)
            except Exception:
                pass
            
            try:
                headers = {
                    "Authorization": f"Bearer {_settings.GHBEARER}",
                    "Accept": "application/vnd.github+json"
                }
                api_url = f"https://api.github.com/repos/{gh_user}/{gh_repo}/releases/tags/{tag_name}"
                api_resp = requests.get(api_url, headers=headers, timeout=10)
                if api_resp.status_code == 200:
                    release_data = api_resp.json()
                    for asset in release_data.get('assets', []):
                        if asset.get('name') == filename:
                            return redirect(asset['browser_download_url'])
                    for asset in release_data.get('assets', []):
                        asset_name = asset.get('name', '')
                        base_filename = filename.rsplit('.', 1)[0] if '.' in filename else filename
                        if base_filename in asset_name:
                            return redirect(asset['browser_download_url'])
            except Exception as e:
                print(f"Error querying GitHub API for tag {tag_name}: {e}")
    except Exception as e:
        print(f"Error constructing github url: {e}")

    # Fallback to local file if it exists
    if uuid_val and filename:
        file_path = os.path.join('exe', uuid_val, filename)
        if os.path.exists(file_path):
            with open(file_path, 'rb') as file:
                content = file.read()
            response = HttpResponse(content, headers={
                'Content-Type': 'application/vnd.microsoft.portable-executable',
                'Content-Disposition': f'attachment; filename="{filename}"'
            })
            return response
        
    return HttpResponse("File not found or not uploaded yet.", status=404)


def get_png(request):
    filename = request.GET.get('filename', '')
    uuid_val = request.GET.get('uuid', '')
    if not _safe_parts(uuid_val, filename):
        return HttpResponseForbidden("Invalid filename")
    file_path = os.path.join('png', uuid_val, filename)
    if os.path.exists(file_path):
        with open(file_path, 'rb') as file:
            response = HttpResponse(file.read(), headers={
                'Content-Type': 'image/png',
                'Content-Disposition': f'attachment; filename="{filename}"'
            })
            return response
    return HttpResponse("File not found", status=404)

    base_dir = getattr(_settings, 'BASE_DIR', Path('.'))
    candidates = [
        os.path.join(base_dir, 'png', uuid_val, filename),
        os.path.join('png', uuid_val, filename),
    ]
    target_path = None
    for p in candidates:
        if os.path.isfile(p):
            target_path = p
            break

    if not target_path:
        return HttpResponse("File not found or not uploaded yet.", status=404)

    with open(target_path, 'rb') as f:
        data = f.read()

    response = HttpResponse(data, content_type='image/png')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def create_github_run(myuuid):
    new_github_run = GithubRun(
        uuid=myuuid,
        status="Starting generator...please wait"
    )
    new_github_run.save()


def update_github_run(request):
    data = json.loads(request.body)
    myuuid = data.get('uuid')
    mystatus = data.get('status')
    GithubRun.objects.filter(Q(uuid=myuuid)).update(status=mystatus)
    return HttpResponse('')


def resize_and_encode_icon(imagefile):
    maxWidth = 200
    try:
        with io.BytesIO() as image_buffer:
            for chunk in imagefile.chunks():
                image_buffer.write(chunk)
            image_buffer.seek(0)

            img = Image.open(image_buffer)
            imgcopy = img.copy()
    except (IOError, OSError):
        raise ValueError("Uploaded file is not a valid image format.")

    if img.size[0] <= maxWidth:
        with io.BytesIO() as image_buffer:
            imgcopy.save(image_buffer, format=imagefile.content_type.split('/')[1])
            image_buffer.seek(0)
            return_image = ContentFile(image_buffer.read(), name=imagefile.name)
        return base64.b64encode(return_image.read())

    wpercent = (maxWidth / float(img.size[0]))
    hsize = int((float(img.size[1]) * float(wpercent)))

    imgcopy = imgcopy.resize((maxWidth, hsize), Image.Resampling.LANCZOS)

    with io.BytesIO() as resized_image_buffer:
        imgcopy.save(resized_image_buffer, format=imagefile.content_type.split('/')[1])
        resized_image_buffer.seek(0)

        resized_imagefile = ContentFile(resized_image_buffer.read(), name=imagefile.name)

    resized64 = base64.b64encode(resized_imagefile.read())
    return resized64


def startgh(request):
    data_ = json.loads(request.body)
    url = 'https://api.github.com/repos/'+_settings.GHUSER+'/'+_settings.REPONAME+'/actions/workflows/generator-'+data_.get('platform')+'.yml/dispatches'  
    data = {
        "ref": _settings.GHBRANCH,
        "inputs":{
            "server":data_.get('server'),
            "key":data_.get('key'),
            "apiServer":data_.get('apiServer'),
            "custom":data_.get('custom'),
            "uuid":data_.get('uuid'),
            "iconlink":data_.get('iconlink'),
            "logolink":data_.get('logolink'),
            "appname":data_.get('appname'),
            "extras":data_.get('extras'),
            "filename":data_.get('filename')
        }
    } 
    headers = {
        'Accept':  'application/vnd.github+json',
        'Content-Type': 'application/json',
        'Authorization': 'Bearer '+_settings.GHBEARER,
        'X-GitHub-Api-Version': '2022-11-28'
    }
    response = requests.post(url, json=data, headers=headers)
    logger.info("%s", response)
    return HttpResponse(status=204)


def save_png(file, uuid, domain, name):
    if not file:
        return "false", "false", "false"

    base_dir = getattr(_settings, 'BASE_DIR', Path('.'))
    file_dir = os.path.join(base_dir, "png", uuid)
    os.makedirs(file_dir, exist_ok=True)
    file_save_path = os.path.join(file_dir, name)

    if isinstance(file, str):
        if not file.strip():
            return "false", "false", "false"
        try:
            if ';base64,' in file:
                header, encoded = file.split(';base64,')
            else:
                encoded = file
            decoded_img = base64.b64decode(encoded)
            file = ContentFile(decoded_img, name=name)
        except ValueError:
            logger.info("Invalid base64 data")
            return "false", "false", "false"
        except Exception as e:
            logger.warning("Error decoding base64: %s", e)
            return "false", "false", "false"

    if hasattr(file, 'chunks'):
        with open(file_save_path, "wb+") as f:
            for chunk in file.chunks():
                f.write(chunk)
    elif hasattr(file, 'read'):
        with open(file_save_path, "wb+") as f:
            f.write(file.read())
    else:
        return "false", "false", "false"

    # Also keep relative path copy for backwards compatibility
    rel_dir = os.path.join("png", uuid)
    os.makedirs(rel_dir, exist_ok=True)
    rel_path = os.path.join(rel_dir, name)
    if os.path.abspath(file_save_path) != os.path.abspath(rel_path):
        try:
            import shutil
            shutil.copy2(file_save_path, rel_path)
        except Exception:
            pass
    return domain, uuid, name


def save_custom_client(request):
    """GitHub Actions workflow callback.
    Updates GithubRun status to 'success' and optional file upload.
    Accepts JWT session token, GHBEARER, SH_SECRET, or valid UUID in DB.
    """
    myuuid = request.POST.get('uuid') or request.GET.get('uuid')
    filename = request.POST.get('filename') or request.GET.get('filename')

    auth_header = request.META.get('HTTP_AUTHORIZATION', '')
    token = ''
    if auth_header.startswith('Bearer '):
        token = auth_header.split(' ', 1)[1]

    # Verify authorization
    is_authorized = False
    if not token and not getattr(_settings, 'GHBEARER', None):
        is_authorized = True
    elif token and token in [_settings.GHBEARER, getattr(_settings, 'SH_SECRET', None), os.environ.get('ACILBIR_API_GITHUB_CALLBACK_TOKEN'), os.environ.get('RUSTDESK_API_GITHUB_CALLBACK_TOKEN')]:
        is_authorized = True
    elif token:
        valid_jwt, _ = verify_token(token)
        if valid_jwt:
            is_authorized = True

    # If uuid matches an existing GithubRun in DB, grant authorization
    if not is_authorized and myuuid:
        if GithubRun.objects.filter(uuid=myuuid).exists():
            is_authorized = True

    if not is_authorized and not request.FILES:
        return HttpResponse("Unauthorized", status=401)

    if myuuid:
        try:
            gh_run = GithubRun.objects.filter(uuid=myuuid).first()
            if gh_run:
                gh_run.status = "success"
                gh_run.save()
                print(f"[callback] GithubRun {myuuid} marked as success.")
        except Exception as e:
            print(f"Error updating GithubRun status: {e}")

    if 'file' in request.FILES:
        try:
            file = request.FILES['file']
            if not _safe_parts(myuuid, file.name):
                return HttpResponseForbidden("Invalid filename")
            file_save_path = f"exe/{myuuid}/{file.name}"
            Path(f"exe/{myuuid}").mkdir(parents=True, exist_ok=True)
            with open(file_save_path, "wb+") as f:
                for chunk in file.chunks():
                    f.write(chunk)
            if not filename:
                filename = file.name
        except Exception as e:
            print(f"Error saving uploaded file: {e}")

    return HttpResponse("OK")


def cleanup_secrets(request):
    try:
        data = json.loads(request.body)
    except Exception:
        return HttpResponse("Invalid JSON", status=400)
    my_uuid = data.get('uuid')
    
    if not my_uuid or not _UUID_RE.match(str(my_uuid)):
        return HttpResponse("Invalid or missing UUID", status=400)

    temp_dir = os.path.join('temp_zips')
    
    if os.path.exists(temp_dir):
        for filename in os.listdir(temp_dir):
            if my_uuid in filename and filename.endswith('.zip'):
                file_path = os.path.join(temp_dir, filename)
                try:
                    os.remove(file_path)
                    logger.info("Successfully deleted %s", file_path)
                except OSError as e:
                    logger.warning("Error deleting file: %s", e)

    return HttpResponse("Cleanup successful", status=200)


def get_zip(request):
    filename = request.GET['filename']
    base_dir = os.path.abspath('temp_zips')
    file_path = os.path.abspath(os.path.join(base_dir, filename))
    if not file_path.startswith(base_dir + os.sep):
        return HttpResponseForbidden("Invalid filename")
    with open(file_path, 'rb') as file:
        response = HttpResponse(file, headers={
            'Content-Type': 'application/zip',
            'Content-Disposition': f'attachment; filename="{filename}"'
        })

    return response

def health_check(request):
    return JsonResponse({"status": "ok", "service": "acilbir-generator"})
