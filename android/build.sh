#!/bin/bash
set -eu
S="$PWD/.build/sdk"
T="$S/android-15"
A="$S/android-35/android.jar"
D="$PWD/build/mobile"
mkdir -p "$D/classes" dist
"$T/aapt2" compile --dir android/res -o "$D/res.zip"
"$T/aapt2" link -I "$A" --manifest android/AndroidManifest.xml -o "$D/base.apk" "$D/res.zip"
javac --release 8 -encoding UTF-8 -classpath "$A:$S/*" -d "$D/classes" android/*.java
"$T/d8" --min-api 26 --lib "$A" --output "$D" "$D"/classes/com/linkdesk/viewer/*.class "$S"/*.jar
(cd "$D" && zip -q base.apk classes.dex)
"$T/zipalign" -f 4 "$D/base.apk" "$D/aligned.apk"
K="$HOME/.linkdesk-signing"
mkdir -p -m 700 "$K"
if [ ! -e "$K/android.p12" ]; then
 (umask 077; openssl rand -hex 32 > "$K/password")
 keytool -genkeypair -alias linkdesk -dname 'CN=LinkDesk' -keyalg RSA -keysize 3072 -validity 10000 -keystore "$K/android.p12" -storepass:file "$K/password"
fi
"$T/apksigner" sign --ks "$K/android.p12" --ks-pass "file:$K/password" --out dist/LinkDesk.apk "$D/aligned.apk"
"$T/apksigner" verify --verbose dist/LinkDesk.apk
