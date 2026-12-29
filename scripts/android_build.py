from pathlib import Path
import os, subprocess, secrets, zipfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sdk = Path(os.getenv("ANDROID_TOOL_DIR", "build/android/android-14")).resolve()
jar = Path(os.getenv("ANDROID_PLATFORM_JAR", "build/android/android-34/android.jar")).resolve()
jdk = Path(os.environ["JAVA_HOME"]) / "bin"
out = root / "build/apk"
out.mkdir(exist_ok=True, parents=True)


def run(*args):
    subprocess.run(list(map(str, args)), check=True)


run(sdk / "aapt2.exe", "compile", "--dir", "mobile/res", "-o", out / "resources.zip")
run(
    sdk / "aapt2.exe",
    "link",
    "-I",
    jar,
    "--manifest",
    "mobile/AndroidManifest.xml",
    "--java",
    out,
    "-o",
    out / "base.apk",
    out / "resources.zip",
)
run(
    jdk / "javac.exe",
    "-encoding",
    "UTF-8",
    "-source",
    "8",
    "-target",
    "8",
    "-bootclasspath",
    str(sdk / "core-lambda-stubs.jar") + os.pathsep + str(jar),
    "-d",
    out,
    "mobile/MainActivity.java",
    out / "cn/whalemate/companion/R.java",
)
run(
    jdk / "java.exe",
    "-cp",
    sdk.parent / "r8.jar",
    "com.android.tools.r8.D8",
    "--lib",
    jar,
    "--min-api",
    "26",
    "--output",
    out,
    *out.rglob("*.class"),
)
with zipfile.ZipFile(out / "base.apk", "a") as apk:
    apk.write(out / "classes.dex", "classes.dex")
run(sdk / "zipalign.exe", "-f", "4", out / "base.apk", out / "aligned.apk")
folder = Path(os.environ["LOCALAPPDATA"]) / "WhaleMateBuild"
folder.mkdir(exist_ok=True)
key = folder / "android.p12"
password = folder / "signing.txt"
if not key.exists():
    password.write_text(secrets.token_hex(24), "ascii")
    run(
        jdk / "keytool.exe",
        "-genkeypair",
        "-keystore",
        key,
        "-storepass:file",
        password,
        "-alias",
        "whalemate",
        "-keyalg",
        "RSA",
        "-keysize",
        "3072",
        "-validity",
        "10000",
        "-dname",
        "CN=WhaleMate",
    )
apk = root / "WhaleMate-V2.2.1-Android.apk"
sign = [jdk / "java.exe", "-jar", sdk / "lib/apksigner.jar"]
run(
    *sign,
    "sign",
    "--ks",
    key,
    "--ks-pass",
    "file:" + str(password),
    "--out",
    apk,
    out / "aligned.apk",
)
run(*sign, "verify", "--verbose", apk)
