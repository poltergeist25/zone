#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
POSTURE_BUILD_ROOT="${POSTURE_BUILD_ROOT:-$PWD/build}"
POSTURE_SIGN_IDENTITY="${POSTURE_SIGN_IDENTITY:--}"
mkdir -p "$POSTURE_BUILD_ROOT"
python3 tools/localization_catalog.py
python3 -m unittest discover -s Tests -p test_localization_catalog.py
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Tests/LocalizationChecks.swift -o "$POSTURE_BUILD_ROOT/localization-checks"
"$POSTURE_BUILD_ROOT/localization-checks" Resources Tests/fixtures/CLDR49-CARDINALS-LANGUAGES50.json
xcrun swiftc -swift-version 5 -O -target arm64-apple-macos14.0 Sources/Localization.swift Sources/Engine.swift Sources/AnalysisCadence.swift Tests/main.swift -o "$POSTURE_BUILD_ROOT/engine-checks"
"$POSTURE_BUILD_ROOT/engine-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/Preferences.swift Tests/LandmarkHeightChecks.swift -o "$POSTURE_BUILD_ROOT/landmark-height-checks"
"$POSTURE_BUILD_ROOT/landmark-height-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Tests/ReclineDepthChecks.swift -o "$POSTURE_BUILD_ROOT/recline-depth-checks"
"$POSTURE_BUILD_ROOT/recline-depth-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/LiveScore.swift Tests/LiveScoreScheduleChecks.swift -o "$POSTURE_BUILD_ROOT/live-score-schedule-checks"
"$POSTURE_BUILD_ROOT/live-score-schedule-checks"
xcrun swiftc -swift-version 5 -O -DPOSTURE_RENDER -parse-as-library -target arm64-apple-macos14.0 Sources/*.swift Tests/CaptureCountdownChecks.swift -o "$POSTURE_BUILD_ROOT/capture-countdown-checks" -framework SwiftUI -framework AppKit -framework AVFoundation -framework Vision -framework VideoToolbox
"$POSTURE_BUILD_ROOT/capture-countdown-checks"
xcrun swiftc -swift-version 5 -O -DPOSTURE_RENDER -parse-as-library -target arm64-apple-macos14.0 Sources/*.swift Tests/ColdPathCaptureChecks.swift -o "$POSTURE_BUILD_ROOT/cold-path-capture-checks" -framework SwiftUI -framework AppKit -framework AVFoundation -framework Vision -framework VideoToolbox
"$POSTURE_BUILD_ROOT/cold-path-capture-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/AnalysisCadence.swift Tests/AnalysisCadenceChecks.swift -o "$POSTURE_BUILD_ROOT/analysis-cadence-checks"
"$POSTURE_BUILD_ROOT/analysis-cadence-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/FaceContinuity.swift Tests/FaceContinuityChecks.swift -o "$POSTURE_BUILD_ROOT/face-continuity-checks"
"$POSTURE_BUILD_ROOT/face-continuity-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/FaceContinuity.swift Tests/ReturnAnchorChecks.swift -o "$POSTURE_BUILD_ROOT/return-anchor-checks"
"$POSTURE_BUILD_ROOT/return-anchor-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/FaceContinuity.swift Tests/HeadTurnChecks.swift -o "$POSTURE_BUILD_ROOT/head-turn-checks"
"$POSTURE_BUILD_ROOT/head-turn-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/LandmarkPatchTracker.swift Tests/LandmarkPatchTrackerChecks.swift -o "$POSTURE_BUILD_ROOT/patch-checks" -framework CoreVideo -framework CoreGraphics
for radius in 7 10 12; do "$POSTURE_BUILD_ROOT/patch-checks" "$radius"; done
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/TrackingPerformance.swift Tests/TrackerAblationChecks.swift -o "$POSTURE_BUILD_ROOT/tracker-ablation-checks"
"$POSTURE_BUILD_ROOT/tracker-ablation-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/FaceContinuity.swift Sources/LandmarkPatchTracker.swift Sources/SeatedPose.swift Tests/SeatedDetection.swift -o "$POSTURE_BUILD_ROOT/seated-checks" -framework Vision
"$POSTURE_BUILD_ROOT/seated-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/Preferences.swift Tests/PreferencesTests.swift -o "$POSTURE_BUILD_ROOT/preferences-checks"
"$POSTURE_BUILD_ROOT/preferences-checks"
# Progress uses each user's local time zone, including DST and travel; profiles stay separate.
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/DailyProgress.swift Tests/DailyProgressChecks.swift -o "$POSTURE_BUILD_ROOT/daily-progress-checks"
"$POSTURE_BUILD_ROOT/daily-progress-checks"
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/Preferences.swift Sources/DailyProgress.swift Sources/PassiveLearning.swift Tests/LocalTimeZoneChecks.swift -o "$POSTURE_BUILD_ROOT/local-time-zone-checks"
"$POSTURE_BUILD_ROOT/local-time-zone-checks"
# Passive learning: synthetic sidecar checks (Swift/Python fixture parity, epochs, 16 KB cap,
# coalesced writes, disabled candidate) and the real CameraModel resume/receive/stop hook.
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/Preferences.swift Sources/PassiveLearning.swift Tests/PassiveLearningChecks.swift -o "$POSTURE_BUILD_ROOT/passive-learning-checks"
"$POSTURE_BUILD_ROOT/passive-learning-checks" ../tests/passive-learning-traces.json
# Movement-aware learning: real engine + learner on the shared synthetic traces
# (../benchmarks/movement-traces.json, also consumed by windows/tests/test_movement_learning.py).
xcrun swiftc -swift-version 5 -O -parse-as-library Sources/Localization.swift Sources/Engine.swift Sources/Preferences.swift Sources/PassiveLearning.swift Tests/MovementLearningChecks.swift -o "$POSTURE_BUILD_ROOT/movement-learning-checks"
"$POSTURE_BUILD_ROOT/movement-learning-checks" ../benchmarks/movement-traces.json
xcrun swiftc -swift-version 5 -O -DPOSTURE_RENDER -DPOSTURE_LEARNING_INTEGRATION -parse-as-library -target arm64-apple-macos14.0 Sources/*.swift Tests/PassiveLearningPerformance.swift -o "$POSTURE_BUILD_ROOT/passive-learning-integration" -framework SwiftUI -framework AppKit -framework AVFoundation -framework Vision -framework VideoToolbox
"$POSTURE_BUILD_ROOT/passive-learning-integration"
xcrun swiftc -swift-version 5 -O -DPOSTURE_RENDER -parse-as-library -target arm64-apple-macos14.0 Sources/*.swift Tests/PassiveInsightChecks.swift -o "$POSTURE_BUILD_ROOT/passive-insight-checks" -framework SwiftUI -framework AppKit -framework AVFoundation -framework Vision -framework VideoToolbox
"$POSTURE_BUILD_ROOT/passive-insight-checks" Resources
APP="$POSTURE_BUILD_ROOT/Zone.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
xcrun swiftc -swift-version 5 -O -whole-module-optimization -parse-as-library -target arm64-apple-macos14.0 Sources/*.swift -o "$APP/Contents/MacOS/PostureZone" -framework SwiftUI -framework AppKit -framework AVFoundation -framework Vision -framework VideoToolbox
cp -X Info.plist "$APP/Contents/Info.plist"
python3 tools/localization_catalog.py --stage "$APP/Contents/Resources"
# A distinct icon resource invalidates old AppIcon cache entries.
cp -X AppIcon.icns "$APP/Contents/Resources/ZoneIcon.icns"
rm -f "$APP/Contents/Resources/AppIcon.icns"
# Preserve a fresh bundle modification time through the canonical updater.
touch "$APP"
codesign --force --sign "$POSTURE_SIGN_IDENTITY" --timestamp=none --options runtime --entitlements PostureZone.entitlements "$APP"
codesign --verify --strict --verbose=2 "$APP"
printf '%s\n' "$APP"
