#!/bin/zsh
# Builds SttarkClaudeKit.app into ./build. Runs on Apple Silicon and Intel Macs, macOS 14 or later.
# The version is 1.<number of commits>, so every build of main is numbered higher than the last.
# It's signed with a "Sttark Effort Signing" certificate when this Mac has one,
# which lets an update check the new copy came from the same signer. Without it the build is signed
# ad hoc, and macOS asks again for any permission the Chrome approver was given after each install.
set -e
cd "$(dirname "$0")"
command -v swiftc >/dev/null || { echo "Needs Apple's command line tools. Run: xcode-select --install"; exit 1; }
APP=build/SttarkClaudeKit.app
# the hooks run on macOS's own Python (3.9), which rejects some newer syntax
for f in Resources/hooks/*.py; do /usr/bin/python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$f" || exit 1; done
# the working rules reach a session whole only in parts under Claude Code's 10,000 characters per hook, and the
# Sttark skills install as they should (both in tools/working-rules-test.py); and the secret scan, a git pre-push hook
# for every repo, on a temp repo and home folder. TESTED=1 (the release): these are among the tests that ran already
if [[ -z $TESTED ]]; then
  for t in working-rules-test git-pre-push-test; do
    /usr/bin/python3 tools/$t.py >/dev/null || { /usr/bin/python3 tools/$t.py | grep FAIL; exit 1; }
  done
fi
BUILD=${BUILD:-$(git rev-list --count HEAD 2>/dev/null || echo 0)}
rm -rf build
mkdir -p $APP/Contents/MacOS $APP/Contents/Resources
SIGN_ID=${SIGN_ID:-$(security find-identity -v -p codesigning 2>/dev/null | awk '/"Sttark Effort Signing"/ {print $2; exit}')}
SIGN=${SIGN_ID:--}
[[ -n $SIGN_ID ]] || echo "No Sttark Effort Signing certificate here, so this build is signed ad hoc."

# The three programs, each for Apple Silicon and Intel in one file: the app; the Chrome approver, a separate small program
# the app starts at login when its switch is on; and kit-ldb, which sets where new sessions in the Claude desktop app
# start (Helpers/kit-ldb, desktop-default.py).
# With KEEP=<folder> (the release) each program that was built stays in that folder, and a build with the same source and
# the same compiler takes it from there, as the compile is nearly all of the time. A program is kept signed with our
# certificate, with the hash of all that goes into it as its identifier, and it is taken only when that signature is
# right. So a program that something else put in the folder is never in a release.
both() { # <output> <Swift files>
  local out=$1 arch; shift
  for arch in arm64 x86_64; do   # one after the other: each uses every core
    swiftc -O -swift-version 5 -j $(sysctl -n hw.ncpu) -target $arch-apple-macos14.0 "$@" -o $out-$arch
  done
  lipo -create $out-arm64 $out-x86_64 -output $out
  rm $out-arm64 $out-x86_64
}
COMPILER=$(swiftc --version 2>&1; clang --version; xcrun --show-sdk-build-version)
USED=()
program() { # <name in the app> <its source files>
  local name=$1 out=$PWD/$APP/Contents/MacOS/$1 id; shift
  id=build.$name.$({ echo $COMPILER; shasum -a 256 build.sh "$@"; } | shasum -a 256 | cut -c1-32)
  if [[ -n $KEEP && -n $SIGN_ID ]]; then
    USED+=$id
    if codesign --verify --strict -R="identifier \"$id\" and certificate leaf = H\"$SIGN_ID\"" $KEEP/$id 2>/dev/null; then
      echo "$name: from an earlier build"
      cp $KEEP/$id $out
      return
    fi
  fi
  echo "$name: built now"
  if [[ $name == kit-ldb ]]; then Helpers/kit-ldb/build.sh $out; else both $out "$@"; fi
  if [[ -n $KEEP && -n $SIGN_ID ]]; then
    mkdir -p $KEEP
    cp $out $KEEP/$id
    codesign --force --sign $SIGN_ID --identifier $id $KEEP/$id
  fi
}
program SttarkClaudeKit Sources/*.swift
program SttarkChromeApprover Helpers/ChromeApprover.swift
program kit-ldb Helpers/kit-ldb/*
if [[ -n $KEEP ]]; then   # the programs of older source go
  for f in $KEEP/build.*(N); do (( ${USED[(Ie)${f:t}]} )) || rm $f; done
fi
cp Info.plist $APP/Contents/Info.plist
cp -R Resources/* $APP/Contents/Resources/
# What's new: the notes and pictures, each with the build that first shipped it (tools/whats-new.py)
BUILD=$BUILD /usr/bin/python3 tools/whats-new.py build $APP/Contents/Resources/whats-new
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $BUILD" -c "Set :CFBundleShortVersionString 1.$BUILD" $APP/Contents/Info.plist
# the helper first: it has its own identity, which is what macOS's Accessibility permission is tied to
codesign --force --sign $SIGN --identifier com.sttark.chrome-approver $APP/Contents/MacOS/SttarkChromeApprover
codesign --force --sign $SIGN --identifier com.sttark.kit-ldb $APP/Contents/MacOS/kit-ldb
codesign --force --sign $SIGN --identifier com.sttark.sttark-claude-kit $APP
echo "built $APP, version 1.$BUILD"
