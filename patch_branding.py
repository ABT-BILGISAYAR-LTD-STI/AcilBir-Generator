#!/usr/bin/env python3
import os
import re
import sys
import glob
import shutil
import argparse
import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def sanitize_identifier(name):
    # alphanumeric only, lowercase
    clean = re.sub(r'[^a-zA-Z0-9]', '', name).lower()
    return clean if clean else "app"

def replace_in_file(path, pattern, replacement, count=0):
    if not os.path.exists(path):
        return False
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        new_content = re.sub(pattern, replacement, content, count=count)
        if new_content != content:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            print(f"[patch_branding] Updated regex in: {path}")
            return True
    except Exception as e:
        print(f"[patch_branding] Warning: Could not update {path}: {e}")
    return False

def replace_exact(path, old_str, new_str):
    if not os.path.exists(path):
        return False
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        if old_str in content:
            new_content = content.replace(old_str, new_str)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            print(f"[patch_branding] Replaced in {path}")
            return True
    except Exception as e:
        print(f"[patch_branding] Warning: Could not replace in {path}: {e}")
    return False

def main():
    parser = argparse.ArgumentParser(description="Universal Branding & Update Patch")
    parser.add_argument("--root", default=".", help="Root directory of repository")
    parser.add_argument("--appname", default=None, help="Application name")
    parser.add_argument("--compname", default=None, help="Company name")
    parser.add_argument("--server-host", "--server", dest="server_host", default=None, help="Server host")
    parser.add_argument("--key", default=None, help="Server public key")
    parser.add_argument("--api-server", dest="api_server", default=None, help="API server URL")
    parser.add_argument("--url-link", dest="url_link", default=None, help="Website URL")
    parser.add_argument("--download-link", dest="download_link", default=None, help="Client download link")
    parser.add_argument("--variant", default=None, help="Build variant (client, admin, beta)")
    parser.add_argument("--version", dest="version", default=None, help="Version string")
    parser.add_argument("--androidappid", default=None, help="Android application ID")
    args, _ = parser.parse_known_args()

    if args.root and args.root != ".":
        try:
            os.chdir(args.root)
            print(f"[patch_branding] Changed directory to: {args.root}")
        except Exception as e:
            print(f"[patch_branding] Warning changing dir to {args.root}: {e}")

    raw_ver = (args.version or os.environ.get("VERSION", "")).strip()
    clean_ver = re.sub(r'^[vV]', '', raw_ver).strip()
    if not clean_ver or clean_ver in ("master", "nightly"):
        clean_ver = "1.5.5"

    appname = (args.appname or os.environ.get("appname", "")).strip()
    if not appname:
        appname = "AcilBir"

    compname = (args.compname or os.environ.get("compname", "")).strip()
    if not compname:
        compname = "ABT Bilgisayar Programlama ve Tic.Ltd.Sti."

    url_link = (args.url_link or os.environ.get("urlLink", "")).strip()
    if not url_link:
        url_link = "https://acilbir.com"

    server_host = (args.server_host or os.environ.get("server", "")).strip()
    if not server_host or server_host == "rs-ny.rustdesk.com":
        server_host = "acilbir.com"

    server_key = (args.key or os.environ.get("key", "")).strip()
    if not server_key or server_key == "OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw=":
        server_key = "ctqWJG3PIl9bk3h3Obs8HPS4wRZzCuZPhsjuSlwzhpE="

    api_server = (args.api_server or os.environ.get("apiServer", "")).strip()
    if not api_server or api_server.startswith("rs-ny.rustdesk.com"):
        api_server = f"https://{server_host}"
    elif not api_server.startswith("http://") and not api_server.startswith("https://"):
        api_server = f"https://{api_server}"

    update_base_host = api_server.replace(":21114", "")
    if not update_base_host.startswith("http://") and not update_base_host.startswith("https://"):
        update_base_host = f"https://{update_base_host}"
    update_base_host = update_base_host.rstrip('/')

    download_link = (args.download_link or os.environ.get("downloadLink", "")).strip()
    if not download_link:
        download_link = f"https://{server_host}/api/client-downloads/download/Windows"

    variant = (args.variant or os.environ.get("variant", "client")).strip()

    android_app_id = (args.androidappid or os.environ.get("androidappid", "")).strip()
    clean_id = sanitize_identifier(appname)
    if not android_app_id or android_app_id == "com.carriez.flutter_hbb":
        android_app_id = f"com.{clean_id}.app"

    bundle_id = f"com.{clean_id}.app"

    print(f"[patch_branding] ======================================")
    print(f"[patch_branding] Applying Universal Branding & Update Patch:")
    print(f"[patch_branding]   Version:         {clean_ver}")
    print(f"[patch_branding]   App Name:        {appname}")
    print(f"[patch_branding]   Company Name:    {compname}")
    print(f"[patch_branding]   Bundle / App ID: {bundle_id}")
    print(f"[patch_branding]   Android App ID:  {android_app_id}")
    print(f"[patch_branding]   Server Host:     {server_host}")
    print(f"[patch_branding]   API Server:      {api_server}")
    print(f"[patch_branding]   URL Link:        {url_link}")
    print(f"[patch_branding]   Download Link:   {download_link}")
    print(f"[patch_branding]   Variant:         {variant}")
    print(f"[patch_branding] ======================================")

    # -------------------------------------------------------------
    # 1. CORE MANIFESTS & DYNAMIC VERSIONING
    # -------------------------------------------------------------
    replace_in_file("Cargo.toml", r'(?m)^version\s*=\s*"[^"]+"', f'version = "{clean_ver}"', count=1)
    replace_in_file("Cargo.toml", r'identifier\s*=\s*"[^"]+"', f'identifier = "{bundle_id}"')
    replace_in_file("Cargo.toml", r'name\s*=\s*"RustDesk"', f'name = "{appname}"')
    replace_in_file("Cargo.toml", r'ProductName\s*=\s*"[^"]+"', f'ProductName = "{appname}"')
    replace_in_file("Cargo.toml", r'FileDescription\s*=\s*"[^"]+"', f'FileDescription = "{appname} Remote Desktop"')
    replace_in_file("Cargo.toml", r'OriginalFilename\s*=\s*"[^"]+"', f'OriginalFilename = "{appname}.exe"')
    replace_in_file("Cargo.toml", r'description\s*=\s*"[^"]+"', f'description = "{appname} Remote Desktop"')

    replace_in_file("libs/portable/Cargo.toml", r'(?m)^version\s*=\s*"[^"]+"', f'version = "{clean_ver}"', count=1)
    replace_in_file("libs/portable/Cargo.toml", r'ProductName\s*=\s*"[^"]+"', f'ProductName = "{appname}"')
    replace_in_file("libs/portable/Cargo.toml", r'FileDescription\s*=\s*"[^"]+"', f'FileDescription = "{appname} Remote Desktop"')
    replace_in_file("libs/portable/Cargo.toml", r'OriginalFilename\s*=\s*"[^"]+"', f'OriginalFilename = "{appname}.exe"')
    replace_in_file("libs/portable/Cargo.toml", r'description\s*=\s*"[^"]+"', f'description = "{appname} Remote Desktop"')

    current_year = datetime.datetime.now().year
    for toml_f in ["Cargo.toml", "libs/portable/Cargo.toml"]:
        if os.path.exists(toml_f):
            with open(toml_f, 'r', encoding='utf-8') as f:
                c_content = f.read()
            if "CompanyName" in c_content:
                replace_in_file(toml_f, r'(?m)^CompanyName\s*=\s*"[^"]*"', f'CompanyName = "{compname}"')
            else:
                replace_exact(toml_f, "[package.metadata.winres]", f'[package.metadata.winres]\nCompanyName = "{compname}"')

            if "LegalCopyright" in c_content:
                replace_in_file(toml_f, r'(?m)^LegalCopyright\s*=\s*"[^"]*"', f'LegalCopyright = "Copyright © {current_year} {compname}. All rights reserved."')
            else:
                replace_exact(toml_f, "[package.metadata.winres]", f'[package.metadata.winres]\nLegalCopyright = "Copyright © {current_year} {compname}. All rights reserved."')

    replace_in_file("Cargo.lock", r'(?m)(name\s*=\s*"rustdesk"\s*\r?\nversion\s*=\s*)"[^"]+"', rf'\g<1>"{clean_ver}"', count=1)
    replace_in_file("Cargo.lock", r'(?m)(name\s*=\s*"rustdesk-portable-packer"\s*\r?\nversion\s*=\s*)"[^"]+"', rf'\g<1>"{clean_ver}"', count=1)
    
    # Flutter pubspec.yaml version
    if '+' in clean_ver:
        pubspec_ver = clean_ver
    else:
        pubspec_ver = f"{clean_ver}+1"
    replace_in_file("flutter/pubspec.yaml", r'(?m)^version:\s*.*', f'version: {pubspec_ver}')

    # -------------------------------------------------------------
    # 2. EMBEDDED SERVER & AUTO-UPDATE CONFIGURATION
    # -------------------------------------------------------------
    if server_host:
        replace_exact("libs/hbb_common/src/config.rs", "rs-ny.rustdesk.com", server_host)
        replace_exact("libs/hbb_common/src/config.rs", "rustdesk.com", server_host)
        replace_in_file("libs/hbb_common/src/config.rs", r'pub const RENDEZVOUS_SERVERS: &\[&str\] = &\["[^"]+"\];', f'pub const RENDEZVOUS_SERVERS: &[&str] = &["{server_host}"];')
    if server_key:
        replace_exact("libs/hbb_common/src/config.rs", "OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw=", server_key)
        replace_in_file("libs/hbb_common/src/config.rs", r'pub const RS_PUB_KEY: &str = "[^"]+";', f'pub const RS_PUB_KEY: &str = "{server_key}";')

    release_suffix = ""
    if variant == "admin":
        release_suffix = "/admin"
    elif variant == "beta":
        release_suffix = "/beta"

    update_base_host = update_base_host.rstrip('/')
    update_api_url = f"{update_base_host}/api/software/releases/latest{release_suffix}"

    print(f"[patch_branding]   Update API URL:  {update_api_url}")
    print(f"[patch_branding]   Channel Suffix:  '{release_suffix}' (variant={variant})")

    # --- Rust hbb_common/src/lib.rs: Auto-update URL patching ---
    # Try stock RustDesk URL first, then AcilBir URL (source may already be patched)
    if not replace_exact("libs/hbb_common/src/lib.rs", "https://api.rustdesk.com/version/latest", update_api_url):
        # Source already has AcilBir URL — use regex to replace any existing channel variant
        replace_in_file("libs/hbb_common/src/lib.rs",
            r'https://[^"]+/api/software/releases/latest(?:/(?:admin|beta))?',
            update_api_url)
    replace_exact("libs/hbb_common/src/lib.rs", "https://acilbir.com/api/software/releases/latest", update_api_url)
    
    # Patch get_version_number in hbb_common to support 'v' prefix and patch numbers during CI
    stock_get_ver = "pub fn get_version_number(v: &str) -> i64 {\n    let mut versions = v.split('-');"
    patched_get_ver = "pub fn get_version_number(v: &str) -> i64 {\n    let clean_v = v.trim().trim_start_matches(|c| c == 'v' || c == 'V');\n    let mut versions = clean_v.split('-');"
    replace_exact("libs/hbb_common/src/lib.rs", stock_get_ver, patched_get_ver)

    stock_patch_part = "    if let Some(v) = versions.next() {\n        n += v.parse::<i64>().unwrap_or(0);\n    }"
    patched_patch_part = "    if let Some(patch_part) = versions.next() {\n        let num_str: String = patch_part.chars().take_while(|c| c.is_ascii_digit()).collect();\n        if let Ok(patch_num) = num_str.parse::<i64>() {\n            n += patch_num;\n        }\n    }"
    replace_exact("libs/hbb_common/src/lib.rs", stock_patch_part, patched_patch_part)

    # --- Flutter common.dart: Auto-update URL patching ---
    if not replace_exact("flutter/lib/common.dart", "https://api.rustdesk.com/version/latest", update_api_url):
        replace_in_file("flutter/lib/common.dart",
            r"https://[^'\"]+/api/software/releases/latest(?:/(?:admin|beta))?",
            update_api_url)
    replace_exact("flutter/lib/common.dart", "https://acilbir.com/api/software/releases/latest", update_api_url)
    replace_exact("src/common.rs", 'name != "RustDesk" && name != "AcilBir"', f'name != "RustDesk" && name != "{appname}"')
    replace_exact("src/common.rs", 'name.eq("RustDesk") || name.eq("AcilBir")', f'name.eq("RustDesk") || name.eq("{appname}")')

    replace_exact("flutter/lib/desktop/pages/desktop_home_page.dart", "https://rustdesk.com/download", download_link)
    replace_exact("flutter/lib/mobile/pages/connection_page.dart", "https://rustdesk.com/download", download_link)
    replace_exact("src/ui/index.tis", "https://rustdesk.com/download", download_link)

    # -------------------------------------------------------------
    # 3. WINDOWS PLATFORM (RC, MSI, Windows Service, Registry)
    # -------------------------------------------------------------
    nums = re.findall(r'\d+', clean_ver)
    while len(nums) < 4:
        nums.append('0')
    win_ver_comma = ",".join(nums[:4])

    rc_file = "flutter/windows/runner/Runner.rc"
    if os.path.exists(rc_file):
        replace_in_file(rc_file, r'PRODUCT_VERSION\s+[0-9,]+', f'PRODUCT_VERSION {win_ver_comma}')
        replace_in_file(rc_file, r'FILE_VERSION\s+[0-9,]+', f'FILE_VERSION {win_ver_comma}')
        replace_in_file(rc_file, r'VALUE "CompanyName",\s*"[^"]*"', f'VALUE "CompanyName", "{compname}"')
        replace_in_file(rc_file, r'VALUE "LegalCopyright",\s*"[^"]*"', f'VALUE "LegalCopyright", "Copyright © {current_year} {compname}. All rights reserved."')
        replace_in_file(rc_file, r'VALUE "ProductName",\s*"[^"]*"', f'VALUE "ProductName", "{appname}"')
        replace_in_file(rc_file, r'VALUE "FileDescription",\s*"[^"]*"', f'VALUE "FileDescription", "{appname} Remote Desktop"')
        replace_in_file(rc_file, r'VALUE "InternalName",\s*"[^"]*"', f'VALUE "InternalName", "{clean_id}"')
        replace_in_file(rc_file, r'VALUE "OriginalFilename",\s*"[^"]*"', f'VALUE "OriginalFilename", "{appname}.exe"')
        replace_exact(rc_file, '"Purslane Tech Pte. Ltd."', f'"{compname}"')
        replace_exact(rc_file, '"Purslane Ltd."', f'"{compname}"')
        replace_exact(rc_file, '"RustDesk Remote Desktop"', f'"{appname} Remote Desktop"')
        replace_exact(rc_file, '"RustDesk"', f'"{appname}"')
        replace_exact(rc_file, '"rustdesk.exe"', f'"{appname}.exe"')
        replace_exact(rc_file, '"rustdesk"', f'"{clean_id}"')

    replace_in_file("res/msi/preprocess.py", r'default="Purslane Tech Pte\. Ltd\."', f'default="{compname}"')
    replace_in_file("res/msi/preprocess.py", r'default="ABT Bilgisayar Programlama ve Tic\.Ltd\.Sti\."', f'default="{compname}"')

    replace_exact("src/platform/windows.rs", 'const SERVICE_NAME: &str = "RustDesk";', f'const SERVICE_NAME: &str = "{appname}";')
    replace_exact("src/platform/windows.rs", 'const SERVICE_NAME: &str = "rustdesk";', f'const SERVICE_NAME: &str = "{clean_id}";')
    replace_exact("libs/portable/src/main.rs", 'const APP_PREFIX: &str = "rustdesk";', f'const APP_PREFIX: &str = "{appname}";')

    replace_exact("res/msi/Package/License.rtf", "Purslane Tech Pte. Ltd.", compname)
    replace_exact("res/msi/Package/License.rtf", "Purslane Ltd", compname)
    replace_exact("res/msi/Package/License.rtf", "RustDesk", appname)
    replace_exact("res/msi/Package/License.rtf", "rustdesk.com", url_link)

    # -------------------------------------------------------------
    # 4. ANDROID PLATFORM
    # -------------------------------------------------------------
    replace_in_file("flutter/android/app/build.gradle", r'applicationId\s+"[^"]+"', f'applicationId "{android_app_id}"')
    replace_in_file("flutter/android/app/build.gradle", r'versionName\s+"[^"]+"', f'versionName "{clean_ver}"')
    
    replace_exact("flutter/android/app/src/main/res/values/strings.xml", 'RustDesk', appname)
    replace_exact("flutter/android/app/src/main/AndroidManifest.xml", 'android:label="RustDesk"', f'android:label="{appname}"')
    replace_exact("flutter/android/app/src/main/AndroidManifest.xml", 'android:label="RustDesk Input"', f'android:label="{appname} Input"')
    
    for kt in glob.glob("flutter/android/app/src/main/kotlin/**/*.kt", recursive=True):
        replace_exact(kt, "RustDesk is Open", f"{appname} is Open")
        replace_exact(kt, "Show Rustdesk", f"Show {appname}")
        replace_exact(kt, '"RustDesk Service"', f'"{appname} Service"')
        replace_exact(kt, '"RustDesk"', f'"{appname}"')

    # -------------------------------------------------------------
    # 5. MACOS & IOS PLATFORM
    # -------------------------------------------------------------
    pbx = "flutter/macos/Runner.xcodeproj/project.pbxproj"
    replace_in_file(pbx, r'PRODUCT_BUNDLE_IDENTIFIER\s*=\s*[^;]+;', f'PRODUCT_BUNDLE_IDENTIFIER = {bundle_id};')
    replace_in_file(pbx, r'PRODUCT_NAME\s*=\s*"?[^";]+"?;', f'PRODUCT_NAME = "{appname}";')
    replace_exact(pbx, '/* RustDesk.app */', f'/* {appname}.app */')
    replace_exact(pbx, 'path = RustDesk.app;', f'path = {appname}.app;')

    xcconfig = "flutter/macos/Runner/Configs/AppInfo.xcconfig"
    replace_in_file(xcconfig, r'PRODUCT_NAME\s*=\s*.*', f'PRODUCT_NAME = {appname}')
    replace_in_file(xcconfig, r'PRODUCT_BUNDLE_IDENTIFIER\s*=\s*.*', f'PRODUCT_BUNDLE_IDENTIFIER = {bundle_id}')
    replace_exact(xcconfig, 'Purslane Tech Pte. Ltd.', compname)
    replace_exact(xcconfig, 'Purslane Ltd.', compname)

    info_plist = "flutter/macos/Runner/Info.plist"
    replace_in_file(info_plist, r'(<key>CFBundleName</key>\s*<string>)[^<]*(</string>)', rf'\g<1>{appname}\g<2>')
    replace_in_file(info_plist, r'(<key>CFBundleDisplayName</key>\s*<string>)[^<]*(</string>)', rf'\g<1>{appname}\g<2>')
    replace_in_file(info_plist, r'(<key>CFBundleIdentifier</key>\s*<string>)[^<]*(</string>)', rf'\g<1>{bundle_id}\g<2>')
    replace_exact(info_plist, 'com.carriez.rustdesk', bundle_id)
    replace_exact(info_plist, 'rustdesk', clean_id)

    xib = "flutter/macos/Runner/Base.lproj/MainMenu.xib"
    replace_exact(xib, 'title="APP_NAME"', f'title="{appname}"')
    replace_exact(xib, 'title="About APP_NAME"', f'title="About {appname}"')
    replace_exact(xib, 'title="Hide APP_NAME"', f'title="Hide {appname}"')
    replace_exact(xib, 'title="Quit APP_NAME"', f'title="Quit {appname}"')
    replace_exact(xib, 'customModule="RustDesk"', f'customModule="{appname}"')

    replace_in_file("flutter/macos/CMakeLists.txt", r'set\(BINARY_NAME\s+"[^"]+"\)', f'set(BINARY_NAME "{appname}")')
    replace_exact("src/platform/privileges_scripts/agent.plist", "com.carriez.rustdesk", bundle_id)
    replace_exact("src/platform/privileges_scripts/daemon.plist", "com.carriez.rustdesk", bundle_id)
    replace_exact("libs/hbb_common/src/config.rs", 'com.carriez', f'com.{clean_id}')

    # -------------------------------------------------------------
    # 6. LINUX PLATFORM
    # -------------------------------------------------------------
    for dt in ["res/rustdesk.desktop", "res/rustdesk-link.desktop"]:
        replace_in_file(dt, r'(?m)^Name\s*=.*', f'Name={appname}')
        replace_in_file(dt, r'(?m)^GenericName\s*=.*', f'GenericName={appname}')
        replace_in_file(dt, r'(?m)^Comment\s*=.*', f'Comment={appname} Remote Desktop')
        replace_in_file(dt, r'(?m)^Exec\s*=(/usr/bin/)?rustdesk', f'Exec={clean_id}')
        replace_in_file(dt, r'(?m)^Icon\s*=.*', f'Icon={clean_id}')
        replace_in_file(dt, r'(?m)^StartupWMClass\s*=.*', f'StartupWMClass={clean_id}')

    replace_in_file("res/rustdesk.service", r'Description\s*=.*', f'Description={appname} Remote Desktop Service')
    replace_in_file("res/rustdesk.service", r'ExecStart\s*=(/usr/bin/)?rustdesk\s+--service', f'ExecStart=/usr/bin/{clean_id} --service')

    linux_cmake = "flutter/linux/CMakeLists.txt"
    if os.path.exists(linux_cmake):
        replace_exact(linux_cmake, 'set(APPLICATION_ID "com.carriez.flutter_hbb")', f'set(APPLICATION_ID "{bundle_id}")')

    replace_in_file("res/PKGBUILD", r'pkgver=.*', f'pkgver={clean_ver}')
    replace_in_file("res/rpm.spec", r'Version:\s*.*', f'Version:    {clean_ver}')
    replace_in_file("res/rpm-suse.spec", r'Version:\s*.*', f'Version:    {clean_ver}')

    # -------------------------------------------------------------
    # 7. UNIVERSAL APP STRINGS, COMPANY & LANGUAGE FILES
    # -------------------------------------------------------------
    replace_exact("src/main.rs", "Purslane Tech Pte. Ltd.", compname)
    replace_exact("src/main.rs", "Purslane Ltd.", compname)
    replace_exact("src/main.rs", "Purslane Ltd", compname)

    replace_exact("flutter/lib/main.dart", "title: 'RustDesk'", f"title: '{appname}'")
    replace_exact("flutter/lib/desktop/widgets/tabbar_widget.dart", '"RustDesk"', f'"{appname}"')
    replace_exact("flutter/lib/web/bridge.dart", "return 'RustDesk';", f"return '{appname}';")
    replace_exact("flutter/lib/web/bridge.dart", 'name != "RustDesk" && name != "AcilBir"', f'name != "RustDesk" && name != "{appname}"')
    replace_in_file("flutter/lib/desktop/pages/desktop_setting_page.dart",
        r'Copyright © \$\{DateTime\.now\(\)\.toString\(\)\.substring\(0, 4\)\} [^\n\\]+',
        f'Copyright © ${{DateTime.now().toString().substring(0, 4)}} {compname}')
    replace_exact("flutter/lib/desktop/pages/desktop_setting_page.dart", "Purslane Tech Pte. Ltd.", compname)
    replace_exact("flutter/lib/desktop/pages/desktop_setting_page.dart", "Purslane Ltd.", compname)

    for lang_file in glob.glob("src/lang/*.rs"):
        replace_exact(lang_file, "RustDesk", appname)

    replace_exact("build.py", "https://rustdesk.com", url_link)
    replace_exact("flutter/lib/common.dart", "https://rustdesk.com", url_link)
    replace_exact("flutter/lib/desktop/pages/desktop_setting_page.dart", "https://rustdesk.com", url_link)
    replace_exact("flutter/lib/mobile/pages/settings_page.dart", "https://rustdesk.com", url_link)
    replace_exact("flutter/lib/desktop/pages/install_page.dart", "https://rustdesk.com", url_link)

    # -------------------------------------------------------------
    # 8. CUSTOM SSO PROVIDER LOGOS (Herofis, PenCAD, GlassCAD, ABT)
    # -------------------------------------------------------------
    sso_logo_names = ["herofis.svg", "pencad.svg", "glasscad.svg", "abt.svg"]
    candidate_asset_dirs = [
        os.path.join(SCRIPT_DIR, "assets"),
        os.path.join(SCRIPT_DIR, ".github", "patches", "assets"),
        os.path.join(os.environ.get("GITHUB_WORKSPACE", "."), ".github", "patches", "assets"),
    ]
    source_assets_dir = next((d for d in candidate_asset_dirs if os.path.isdir(d)), None)
    flutter_assets_dir = os.path.join("flutter", "assets")

    if source_assets_dir and os.path.isdir("flutter"):
        os.makedirs(flutter_assets_dir, exist_ok=True)
        for logo_name in sso_logo_names:
            src_logo = os.path.join(source_assets_dir, logo_name)
            if os.path.isfile(src_logo):
                shutil.copy2(src_logo, os.path.join(flutter_assets_dir, logo_name))
                print(f"[patch_branding] Copied SSO logo asset: {logo_name}")
    else:
        print("[patch_branding] Note: Flutter directory or SSO logo assets not found; skipping asset copy.")

    # Inject native icon asset mappings in RustDesk Flutter login widgets when standard provider switch is present
    sso_dart_candidates = [
        "flutter/lib/common/widgets/login.dart",
        "flutter/lib/common.dart",
    ]
    custom_cases = (
        '      case "herofis":\n'
        '        return "assets/herofis.svg";\n'
        '      case "pencad":\n'
        '        return "assets/pencad.svg";\n'
        '      case "glasscad":\n'
        '        return "assets/glasscad.svg";\n'
        '      case "abt":\n'
        '      case "abtyonetim":\n'
        '      case "abt yönetim":\n'
        '        return "assets/abt.svg";\n'
    )
    injected_icon_mapping = False
    for dart_file in sso_dart_candidates:
        if not os.path.isfile(dart_file):
            continue
        try:
            with open(dart_file, "r", encoding="utf-8", errors="ignore") as df:
                dart_content = df.read()
            if 'assets/herofis.svg' in dart_content:
                injected_icon_mapping = True
                continue
            m = re.search(r'([ \t]*case\s+[\'"]github[\'"]\s*:\s*\n\s*return\s+[\'"]assets/github\.svg[\'"]\s*;)', dart_content)
            if m:
                new_dart = dart_content[:m.end()] + "\n" + custom_cases + dart_content[m.end():]
                with open(dart_file, "w", encoding="utf-8") as df:
                    df.write(new_dart)
                print(f"[patch_branding] Injected custom SSO icon mapping in {dart_file}")
                injected_icon_mapping = True
        except Exception as e:
            print(f"[patch_branding] Warning inspecting {dart_file}: {e}")
    if not injected_icon_mapping:
        print("[patch_branding] Custom SSO icon mapping pattern not matched in Dart files (skipping safely).")

    print("[patch_branding] ======================================")
    print("[patch_branding] Universal Branding Patch Completed Successfully!")
    print("[patch_branding] ======================================")

if __name__ == "__main__":
    main()
