#!/bin/bash
# Builds ocr and JarvisOrb.app, only when their Swift source changed: rebuilding can reset the microphone permission.
# Usage: ./build.sh            build here
#        ./build.sh launcher   also build Jarvis.app here (copy it to the Desktop yourself)
set -euo pipefail
cd "$(dirname "$0")"; chmod +x build.sh mc.py sign-in-claude.command; HERE="$PWD"; T="$(uname -m)-apple-macos14.0"
ID="${JARVIS_SIGN_ID:--}"   # set to a signing certificate name to keep permissions across rebuilds
plist() { cat <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>$1</string><key>CFBundleIdentifier</key><string>$2</string><key>CFBundleName</key><string>$1</string>
<key>CFBundleIconFile</key><string>Jarvis</string><key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>8.0</string>
<key>LSUIElement</key><true/><key>LSMinimumSystemVersion</key><string>14.0</string><key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>Jarvis listens for your spoken commands.</string>
<key>NSSpeechRecognitionUsageDescription</key><string>Jarvis turns your speech into commands using macOS speech recognition.</string>
</dict></plist>
P
}
bundle() { # name id  -> staged bundle dir on stdout
  local d; d="$(mktemp -d)/$1.app"; mkdir -p "$d/Contents/MacOS" "$d/Contents/Resources"
  plist "$1" "$2" > "$d/Contents/Info.plist"; cp Jarvis.icns "$d/Contents/Resources/"; echo "$d"; }
install_app() { xattr -cr "$1"; codesign --force --sign "$ID" "$1" 2>/dev/null; codesign --verify --strict "$1"; rm -rf "$HERE/$(basename "$1")"; ditto "$1" "$HERE/$(basename "$1")"; }

if [ ! -x ocr ] || [ ocr.swift -nt ocr ]; then swiftc -O -target "$T" ocr.swift -o ocr; echo "built ocr"; fi
if [ ! -x overlay ] || [ overlay.swift -nt overlay ]; then swiftc -O -target "$T" overlay.swift -o overlay; echo "built overlay"; fi
if [ ! -x JarvisOrb.app/Contents/MacOS/JarvisOrb ] || [ orb.swift -nt JarvisOrb.app/Contents/MacOS/JarvisOrb ] || [ ear.swift -nt JarvisOrb.app/Contents/MacOS/JarvisOrb ] || [ look.swift -nt JarvisOrb.app/Contents/MacOS/JarvisOrb ]; then
  d="$(bundle JarvisOrb com.jarvis.orb)"; T2="$(mktemp -d)"; cp orb.swift "$T2/main.swift"; swiftc -O -target "$T" "$T2/main.swift" ear.swift look.swift -o "$d/Contents/MacOS/JarvisOrb"; install_app "$d"; echo "built JarvisOrb.app"; fi
if [ "${1:-}" = launcher ]; then
  d="$(bundle Jarvis com.jarvis.launcher)"
  printf '#!/bin/bash\nexport PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"\nexec /usr/bin/python3 "%s/mc.py" launch >"%s/launch.log" 2>&1\n' "$HERE" "$HERE" > "$d/Contents/MacOS/Jarvis"
  chmod +x "$d/Contents/MacOS/Jarvis"; install_app "$d"; echo "built Jarvis.app"; fi
