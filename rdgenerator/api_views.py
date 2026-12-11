import json
import base64
import os
import re
from django.http import JsonResponse
from django.conf import settings as _settings
from .forms import HEX_COLOR_RE
from .views import generate_custom_client, get_full_url, _get_run_status, _UUID_RE
from .versions import is_supported_version, latest_release_version


# Field validation constraints (mirrored from GenerateForm)
PLATFORM_CHOICES = ['windows', 'windows-x86', 'linux', 'android', 'macos']
DIRECTION_CHOICES = ['incoming', 'outgoing', 'both']
INSTALLATION_CHOICES = ['installationY', 'installationN']
SETTINGS_CHOICES = ['settingsY', 'settingsN']
THEME_CHOICES = ['light', 'dark', 'system']
THEME_DORO_CHOICES = ['default', 'override']
PASS_APPROVE_MODE_CHOICES = ['password', 'click', 'password-click']
VERIFICATION_METHOD_CHOICES = ['use-temporary-password', 'use-permanent-password', 'use-both-passwords']
PERMISSIONS_TYPE_CHOICES = ['custom', 'full', 'view']

# Boolean fields
BOOL_FIELDS = [
    'delayFix', 'xOffline', 'hidecm', 'removeNewVersionNotif',
    'denyLan', 'enableDirectIP', 'autoClose',
    'enableKeyboard', 'enableClipboard', 'enableFileTransfer', 'enableAudio',
    'enableTCP', 'enableRemoteRestart', 'enableRecording', 'enableBlockingInput',
    'enableRemoteModi', 'removeWallpaper', 'enablePrinter', 'enableCamera', 'enableTerminal',
    'allowDrmCapture',
]

# Optional string fields (no validation needed, just accept as-is)
OPTIONAL_STR_FIELDS = [
    'sh_secret_field', 'serverIP', 'serverPort', 'key', 'apiServer', 'urlLink', 'downloadLink',
    'appname', 'compname', 'androidappid', 'permanentPassword',
    'defaultManual', 'overrideManual',
    'iconbase64', 'logobase64', 'privacybase64', 'variant',
    'update_public_key',
    'app_version',
    'themeColor', 'themeSurfaceLight', 'themeSurfaceDark', 'themeMeColor',
]


def validate_generate_params(data):
    """
    Validate JSON API parameters against the same constraints as GenerateForm.

    Returns:
        tuple: (cleaned_data dict, errors dict)
        If errors is non-empty, validation failed.
    """
    errors = {}
    cleaned = {}

    # Required string field
    exename = data.get('exename', '')
    if not exename:
        errors['exename'] = 'This field is required.'
    else:
        cleaned['exename'] = exename

    # Choice fields
    choice_validations = {
        'platform': (PLATFORM_CHOICES, 'windows'),
        'direction': (DIRECTION_CHOICES, 'both'),
        'installation': (INSTALLATION_CHOICES, 'installationY'),
        'settings': (SETTINGS_CHOICES, 'settingsY'),
        'theme': (THEME_CHOICES, 'system'),
        'themeDorO': (THEME_DORO_CHOICES, 'default'),
        'passApproveMode': (PASS_APPROVE_MODE_CHOICES, 'password-click'),
        'verificationMethod': (VERIFICATION_METHOD_CHOICES, 'use-both-passwords'),
        # permissionsDorO is no longer used: permissions are always written to
        # override-settings so they apply to existing installations.  The old
        # field is still accepted in incoming JSON and simply ignored.
        'permissionsType': (PERMISSIONS_TYPE_CHOICES, 'custom'),
    }
    for field, (choices, default) in choice_validations.items():
        value = data.get(field, default)
        if value not in choices:
            errors[field] = f'Invalid choice. Must be one of: {choices}'
        else:
            cleaned[field] = value

    # Versions come from the official RustDesk releases.  Accept master or any
    # release tag of 1.5.0 or newer; default to the newest stable release.
    version = data.get('version') or latest_release_version()
    if not is_supported_version(version):
        errors['version'] = (
            "Invalid version. Use 'master' or an official RustDesk release "
            "tag of 1.5.0 or newer."
        )
    else:
        cleaned['version'] = version

    # Boolean fields (support native bool and string representations from web forms/JSON like 'on', 'true', '1')
    for field in BOOL_FIELDS:
        value = data.get(field, False)
        if isinstance(value, str):
            value = value.lower() in ('true', '1', 'on', 'yes')
        elif not isinstance(value, bool):
            value = bool(value)
        cleaned[field] = value

    # Optional string fields
    for field in OPTIONAL_STR_FIELDS:
        cleaned[field] = data.get(field, '')

    # Free-text names flow into single/double-quoted bash sed scripts
    # (same rule as GenerateForm.clean_appname/clean_compname).
    for field in ('appname', 'compname'):
        value = cleaned.get(field, '')
        if isinstance(value, str) and re.search(r'[&\\|\'"$`\r\n]', value):
            errors[field] = (
                'Contains characters unsupported in build scripts '
                '(& \\ | \' " $ `, newlines).'
            )

    # Theme colors flow into Dart 0xAARRGGBB literals in the workflow patch.
    # Accept #RRGGBB/RRGGBB and store the canonical form; blank = stock.
    for field in ('themeColor', 'themeSurfaceLight', 'themeSurfaceDark', 'themeMeColor'):
        value = cleaned.get(field, '')
        if not value:
            continue
        if not isinstance(value, str) or not HEX_COLOR_RE.match(value.strip()):
            errors[field] = (
                'Must be a 6-digit hex color such as #0071FF, or blank for the '
                'stock RustDesk color.'
            )
        else:
            cleaned[field] = '#' + value.strip().lstrip('#').upper()

    # File fields are not used in API mode (base64 fields are used instead)
    cleaned['iconfile'] = None
    cleaned['logofile'] = None
    cleaned['privacyfile'] = None

    return cleaned, errors


def api_generate(request):
    """
    POST /api/generate

    Accepts a JSON body with client configuration parameters and triggers
    the custom client generation process via GitHub Actions.

    Returns JSON with success status, uuid, filename, platform, and log_url.
    """
    if request.method != 'POST':
        return JsonResponse({"success": False, "error": "Method not allowed. Use POST."}, status=405)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError) as e:
        return JsonResponse({"success": False, "error": f"Invalid JSON: {str(e)}"}, status=400)

    # Optional platform override: allows the caller to overwrite the
    # "platform" key carried in the JSON body (e.g. when the saved config
    # says "windows" but the build should run as "linux"/"android"). The
    # override may be supplied as a query parameter or as an additional
    # field in the request body.
    PLATFORM_OVERRIDE_KEYS = (
        'platform', 'set_platform', 'setPlatform', 'platform_override',
        'override_platform', 'platformOverride', 'overridePlatform',
        'platform_setting', 'platformSetting',
    )
    override_platform = None
    for key in PLATFORM_OVERRIDE_KEYS:
        value = request.GET.get(key)
        if value is not None and value != '':
            override_platform = value
            break
    # Also accept any query parameter whose value is a valid platform choice.
    if override_platform is None:
        for key, value in request.GET.items():
            if isinstance(value, str) and value in PLATFORM_CHOICES:
                override_platform = value
                break
    if override_platform is None and isinstance(data, dict):
        for key in PLATFORM_OVERRIDE_KEYS:
            if key in data and data.get(key) not in (None, ''):
                if key != 'platform':
                    override_platform = data.get(key)
                    break
    # Fall back to a generic scan: any body field (other than "platform")
    # whose value is a valid platform choice also acts as an override.
    if override_platform is None and isinstance(data, dict):
        for key, value in data.items():
            if key == 'platform':
                continue
            key_l = str(key).lower()
            if not isinstance(value, str) or value not in PLATFORM_CHOICES:
                continue
            # Only treat a field as a platform override when its name suggests
            # that intent, to avoid misreading ordinary fields (e.g. appname)
            # whose value happens to be a platform name.
            if ('platform' in key_l or 'override' in key_l or 'set' in key_l
                    or key_l in ('os', 'target', 'targetos')):
                override_platform = value
                break

    if override_platform is not None:
        if override_platform not in PLATFORM_CHOICES:
            return JsonResponse({
                "success": False,
                "error": "Validation errors",
                "details": {"platform": f"Invalid choice. Must be one of: {PLATFORM_CHOICES}"}
            }, status=400)
        # Make validation + generation honour the override instead of (or
        # in addition to) the platform already present in the JSON body.
        if isinstance(data, dict):
            data = dict(data)
            data['platform'] = override_platform

    # Optional version override, mirroring the optional platform override.
    # Any value must be master or a release tag of 1.5.0 or newer.
    VERSION_OVERRIDE_KEYS = (
        'version', 'set_version', 'setVersion', 'version_override',
        'override_version', 'versionOverride', 'overrideVersion',
        'version_setting', 'versionSetting',
    )
    override_version = None
    for key in VERSION_OVERRIDE_KEYS:
        value = request.GET.get(key)
        if value is not None and value != '':
            override_version = value
            break
    if override_version is None:
        for key, value in request.GET.items():
            if is_supported_version(value):
                override_version = value
                break
    if override_version is None and isinstance(data, dict):
        for key in VERSION_OVERRIDE_KEYS:
            if key in data and data.get(key) not in (None, ''):
                if key != 'version':
                    override_version = data.get(key)
                    break
    if override_version is None and isinstance(data, dict):
        for key, value in data.items():
            if key == 'version':
                continue
            if not is_supported_version(value):
                continue
            key_l = str(key).lower()
            if not ('version' in key_l or 'ver' in key_l or 'set' in key_l
                    or 'override' in key_l or 'release' in key_l):
                continue
            override_version = value
            break

    if override_version is not None:
        if not is_supported_version(override_version):
            return JsonResponse({
                "success": False,
                "error": "Validation errors",
                "details": {"version": (
                    "Invalid version. Use 'master' or an official RustDesk "
                    "release tag of 1.5.0 or newer."
                )}
            }, status=400)
        if isinstance(data, dict):
            data = dict(data)
            data['version'] = override_version

    cleaned, errors = validate_generate_params(data)
    if errors:
        return JsonResponse({
            "success": False,
            "error": "Validation errors",
            "details": errors
        }, status=400)

    # Build full_url the same way as generator_view
    full_url = get_full_url(request)

    result = generate_custom_client(cleaned, full_url)

    if result['success']:
        # Add convenience URLs for the API consumer
        result['status_url'] = f"/api/status?uuid={result['uuid']}&platform={result['platform']}&filename={result['filename']}"
        result['code'] = 0
        return JsonResponse(result)
    else:
        return JsonResponse({"code": 1, "success": False, "error": result['error']}, status=result.get('status_code', 500))


def api_status(request):
    """
    GET /api/status

    Checks the generation status for a given UUID.
    Returns JSON with status, uuid, and optional log_url/filename/platform.
    On a success status, also returns "files": a list of filenames that were
    created/saved for this run.
    """
    if request.method != 'GET':
        return JsonResponse({"code": 1, "success": False, "error": "Method not allowed. Use GET."}, status=405)

    uuid_val = request.GET.get('uuid')
    if not uuid_val:
        return JsonResponse({"code": 1, "error": "Missing required parameter: uuid"}, status=400)

    filename = request.GET.get('filename', '')
    platform = request.GET.get('platform', '')

    result = _get_run_status(uuid_val)

    if not result['found']:
        return JsonResponse({"code": 1, "error": "Run not found"}, status=404)

    response_data = {
        "code": 0,
        "success": True,
        "status": result['status'],
        "uuid": uuid_val,
        "log_url": result['github_log_url'],
    }
    if filename:
        response_data['filename'] = filename
    if platform:
        response_data['platform'] = platform

    # Expose the filenames that were actually uploaded/saved for this run so
    # API consumers can download them. The directory is scanned regardless of
    # the run status so that any (possibly partial) files are still reported,
    # including on failure.
    created_files = []
    if _UUID_RE.match(uuid_val or ''):
        run_dir = os.path.join('exe', uuid_val)
        if os.path.isdir(run_dir):
            for name in sorted(os.listdir(run_dir)):
                full_path = os.path.join(run_dir, name)
                if os.path.isfile(full_path):
                    created_files.append(name)
    response_data['files'] = created_files

    return JsonResponse(response_data)


from .models import ClientProfile

def profile_to_dict(profile, request=None):
    base_url = ""
    if request:
        base_url = f"{_settings.PROTOCOL}://{request.get_host()}"
    return {
        "id": profile.id,
        "name": profile.name,
        "variant": profile.variant,
        "exename": profile.exename,
        "appname": profile.appname,
        "compname": profile.compname,
        "androidappid": profile.androidappid,
        "serverIP": profile.serverIP,
        "key": profile.key,
        "apiServer": profile.apiServer,
        "urlLink": profile.urlLink,
        "downloadLink": profile.downloadLink,
        "icon_url": f"{base_url}{profile.icon_image.url}" if profile.icon_image else "",
        "logo_url": f"{base_url}{profile.logo_image.url}" if profile.logo_image else "",
        "privacy_url": f"{base_url}{profile.privacy_image.url}" if profile.privacy_image else "",
        "iconbase64": profile.iconbase64 or "",
        "logobase64": profile.logobase64 or "",
        "privacybase64": profile.privacybase64 or "",
        "config_data": profile.config_data or {},
        "created_at": profile.created_at.isoformat() if profile.created_at else None,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }


def api_profiles_list_create(request):
    """
    GET /api/profiles - List all saved client profiles
    POST /api/profiles - Create a new client profile
    """
    if request.method == 'GET':
        profiles = ClientProfile.objects.all().order_by('-updated_at')
        return JsonResponse({"code": 0, "success": True, "profiles": [profile_to_dict(p, request) for p in profiles]})

    elif request.method == 'POST':
        try:
            if request.content_type and 'application/json' in request.content_type:
                data = json.loads(request.body)
            else:
                data = request.POST.dict()
        except Exception as e:
            return JsonResponse({"code": 1, "success": False, "error": f"Invalid payload: {str(e)}"}, status=400)

        name = data.get('name')
        if not name:
            return JsonResponse({"code": 1, "success": False, "error": "Profile name is required."}, status=400)

        profile = ClientProfile(
            name=name,
            variant=data.get('variant', 'client'),
            exename=data.get('exename', 'rustdesk'),
            appname=data.get('appname', 'rustdesk'),
            compname=data.get('compname', 'Purslane Ltd'),
            androidappid=data.get('androidappid', 'com.carriez.flutter_hbb'),
            serverIP=data.get('serverIP', ''),
            key=data.get('key', ''),
            apiServer=data.get('apiServer', ''),
            urlLink=data.get('urlLink', ''),
            downloadLink=data.get('downloadLink', ''),
            iconbase64=data.get('iconbase64', ''),
            logobase64=data.get('logobase64', ''),
            privacybase64=data.get('privacybase64', ''),
            config_data=data.get('config_data', {}) if isinstance(data.get('config_data'), dict) else {}
        )

        if 'iconfile' in request.FILES:
            f = request.FILES['iconfile']
            profile.icon_image = f
            try:
                profile.iconbase64 = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
                f.seek(0)
            except Exception:
                pass
        if 'logofile' in request.FILES:
            f = request.FILES['logofile']
            profile.logo_image = f
            try:
                profile.logobase64 = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
                f.seek(0)
            except Exception:
                pass
        if 'privacyfile' in request.FILES:
            f = request.FILES['privacyfile']
            profile.privacy_image = f
            try:
                profile.privacybase64 = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
                f.seek(0)
            except Exception:
                pass

        profile.save()
        return JsonResponse({"code": 0, "success": True, "profile": profile_to_dict(profile, request)}, status=201)

    return JsonResponse({"code": 1, "error": "Method not allowed"}, status=405)


def api_profile_detail_update_delete(request, profile_id):
    """
    GET /api/profiles/<id> - Fetch profile
    POST/PUT /api/profiles/<id> - Update profile
    DELETE /api/profiles/<id> - Delete profile
    """
    try:
        profile = ClientProfile.objects.get(id=profile_id)
    except ClientProfile.DoesNotExist:
        return JsonResponse({"code": 1, "success": False, "error": "Profile not found"}, status=404)

    if request.method == 'GET':
        return JsonResponse({"code": 0, "success": True, "profile": profile_to_dict(profile, request)})

    elif request.method in ['POST', 'PUT']:
        try:
            if request.content_type and 'application/json' in request.content_type:
                data = json.loads(request.body)
            else:
                data = request.POST.dict()
        except Exception as e:
            return JsonResponse({"code": 1, "success": False, "error": f"Invalid payload: {str(e)}"}, status=400)

        for field in ['name', 'variant', 'exename', 'appname', 'compname', 'androidappid',
                      'serverIP', 'key', 'apiServer', 'urlLink', 'downloadLink',
                      'iconbase64', 'logobase64', 'privacybase64']:
            if field in data:
                setattr(profile, field, data[field])

        if 'config_data' in data and isinstance(data['config_data'], dict):
            profile.config_data = data['config_data']

        if 'iconfile' in request.FILES:
            f = request.FILES['iconfile']
            profile.icon_image = f
            try:
                profile.iconbase64 = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
                f.seek(0)
            except Exception:
                pass
        if 'logofile' in request.FILES:
            f = request.FILES['logofile']
            profile.logo_image = f
            try:
                profile.logobase64 = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
                f.seek(0)
            except Exception:
                pass
        if 'privacyfile' in request.FILES:
            f = request.FILES['privacyfile']
            profile.privacy_image = f
            try:
                profile.privacybase64 = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
                f.seek(0)
            except Exception:
                pass

        profile.save()
        return JsonResponse({"code": 0, "success": True, "profile": profile_to_dict(profile, request)})

    elif request.method == 'DELETE':
        profile.delete()
        return JsonResponse({"code": 0, "success": True, "message": "Profile deleted"})

    return JsonResponse({"code": 1, "error": "Method not allowed"}, status=405)


def api_profile_build(request, profile_id):
    """
    POST /api/profiles/<id>/build
    Triggers build using profile's stored settings and images.
    Accepts optional overrides in JSON payload (e.g. platform, version).
    """
    if request.method != 'POST':
        return JsonResponse({"success": False, "error": "Method not allowed. Use POST."}, status=405)

    try:
        profile = ClientProfile.objects.get(id=profile_id)
    except ClientProfile.DoesNotExist:
        return JsonResponse({"success": False, "error": "Profile not found"}, status=404)

    overrides = {}
    if request.body:
        try:
            overrides = json.loads(request.body)
        except Exception:
            pass

    icon_b64 = profile.iconbase64 or ''
    if not icon_b64 and profile.icon_image:
        try:
            with profile.icon_image.open('rb') as img_f:
                icon_b64 = 'data:image/png;base64,' + base64.b64encode(img_f.read()).decode('ascii')
        except Exception:
            pass

    logo_b64 = profile.logobase64 or ''
    if not logo_b64 and profile.logo_image:
        try:
            with profile.logo_image.open('rb') as img_f:
                logo_b64 = 'data:image/png;base64,' + base64.b64encode(img_f.read()).decode('ascii')
        except Exception:
            pass

    privacy_b64 = profile.privacybase64 or ''
    if not privacy_b64 and profile.privacy_image:
        try:
            with profile.privacy_image.open('rb') as img_f:
                privacy_b64 = 'data:image/png;base64,' + base64.b64encode(img_f.read()).decode('ascii')
        except Exception:
            pass

    # Merge profile fields + config_data + overrides
    params = {
        'sh_secret_field': _settings.SH_SECRET,
        'platform': overrides.get('platform', 'windows'),
        'version': overrides.get('version') or latest_release_version(),
        'variant': profile.variant or 'client',
        'exename': profile.exename or 'AcilBir',
        'appname': profile.appname or 'AcilBir',
        'compname': profile.compname or 'ABT Bilgisayar Programlama ve Tic.Ltd.Sti.',
        'androidappid': profile.androidappid or 'com.acilbir.app',
        'serverIP': profile.serverIP or '',
        'key': profile.key or '',
        'apiServer': profile.apiServer or '',
        'urlLink': profile.urlLink or '',
        'downloadLink': profile.downloadLink or '',
        'iconbase64': icon_b64,
        'logobase64': logo_b64,
        'privacybase64': privacy_b64,
    }

    if profile.config_data and isinstance(profile.config_data, dict):
        params.update(profile.config_data)

    params.update(overrides)

    cleaned, errors = validate_generate_params(params)
    if errors:
        return JsonResponse({"code": 1, "success": False, "error": "Validation errors", "details": errors}, status=400)

    full_url = get_full_url(request)

    result = generate_custom_client(cleaned, full_url)

    if result['success']:
        result['status_url'] = f"/api/status?uuid={result['uuid']}&platform={result['platform']}&filename={result['filename']}"
        result['profile_id'] = profile.id
        result['profile_name'] = profile.name
        result['code'] = 0
        return JsonResponse(result)
    else:
        return JsonResponse({"code": 1, "success": False, "error": result['error']}, status=result.get('status_code', 500))

