#!/bin/bash
# Build a local, unsigned Store-channel preview. No credentials or upload.
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(mktemp -d "${TMPDIR:-/tmp}/zone-store.XXXXXXXX")
mkdir -p "$out/Sources"
cp Sources/*.swift "$out/Sources/"
cp store/Sources/*.swift "$out/Sources/"
target=arm64-apple-macos14.0
xcrun swiftc -swift-version 5 -O -parse-as-library -target "$target" -DZONE_APP_STORE \
  "$out"/Sources/{Localization,DistributionChannel,TrackingPerformance,UpdateResume}.swift \
  Tests/StoreChannelChecks.swift -o "$out/channel-check"
"$out/channel-check"
app="$out/Zone.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources"
xcrun swiftc -swift-version 5 -O -whole-module-optimization -parse-as-library -DZONE_APP_STORE -target "$target" \
  "$out"/Sources/*.swift -o "$app/MacOS/PostureZone" \
  -framework SwiftUI -framework AppKit -framework AVFoundation -framework Vision -framework VideoToolbox
cp -X Info.plist "$app/Info.plist"
plutil -replace CFBundleVersion -string 96 "$app/Info.plist"
plutil -remove ZoneUpdateResumeVersion "$app/Info.plist"
plutil -insert ZoneDistributionChannel -string AppStore "$app/Info.plist"
plutil -insert LSApplicationCategoryType -string public.app-category.productivity "$app/Info.plist"
plutil -insert ITSAppUsesNonExemptEncryption -bool NO "$app/Info.plist"
plutil -insert CFBundleSupportedPlatforms -json '["MacOSX"]' "$app/Info.plist"
python3 tools/localization_catalog.py --stage "$app/Resources"
cp -X AppIcon.icns "$app/Resources/ZoneIcon.icns"
cp -X store/PrivacyInfo.xcprivacy "$app/Resources/"
echo "$out/Zone.app"
