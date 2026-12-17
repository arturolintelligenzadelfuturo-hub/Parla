import java.net.URI
import java.security.MessageDigest

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// sherpa-onnx (Apache-2.0): the speech engine that runs Parakeet on the phone.
// The build downloads the official Android library once and refuses it if its SHA-256 changes.
val sherpaVersion = "2.0.4"
val sherpaSha256 = "1a0408dd0b315e20c2f7a340476c56e5581e923f44e0dc38e9f7750640905efc"
val sherpaAar = file("libs/sherpa-onnx-$sherpaVersion.aar")

fun sha256(f: File): String = MessageDigest.getInstance("SHA-256").let { md ->
    f.inputStream().use { input ->
        val buf = ByteArray(1 shl 16)
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            md.update(buf, 0, n)
        }
    }
    md.digest().joinToString("") { "%02x".format(it) }
}

if (!sherpaAar.isFile || sha256(sherpaAar) != sherpaSha256) {
    sherpaAar.parentFile.mkdirs()
    val url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/v$sherpaVersion/sherpa-onnx-$sherpaVersion.aar"
    logger.lifecycle("Downloading $url")
    val part = File(sherpaAar.path + ".part")
    URI(url).toURL().openStream().use { input -> part.outputStream().use { input.copyTo(it) } }
    val got = sha256(part)
    if (got != sherpaSha256) {
        part.delete()
        throw GradleException("sherpa-onnx $sherpaVersion: checksum mismatch ($got)")
    }
    part.renameTo(sherpaAar)
}

android {
    namespace = "ca.arturo.parla"
    compileSdk = 35

    // ./gradlew connectedAndroidTest -PreleaseTests: the device tests run on the release-signed
    // app, to check the update's signature reading on a real Android version.
    if (project.hasProperty("releaseTests")) testBuildType = "release"

    defaultConfig {
        applicationId = "ca.arturo.parla"
        minSdk = 26
        targetSdk = 35
        versionCode = 4
        versionName = "0.15.0-android4"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk {
            // Phones of the last ten years. For the emulator on a PC: ./gradlew assembleDebug -Pemulator
            abiFilters += listOf("arm64-v8a")
            if (project.hasProperty("emulator")) abiFilters += listOf("x86_64")
        }
    }

    // Release signing key: the same for every version, or Android refuses the update.
    // Kept outside the repository; given by environment variables (see README.md).
    val keystore = System.getenv("PARLA_KEYSTORE")
    signingConfigs {
        if (keystore != null) create("release") {
            storeFile = file(keystore)
            storePassword = System.getenv("PARLA_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("PARLA_KEY_ALIAS") ?: "parla"
            keyPassword = System.getenv("PARLA_KEY_PASSWORD") ?: System.getenv("PARLA_KEYSTORE_PASSWORD")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (keystore != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }

    packaging {
        jniLibs {
            // Only the JNI library and ONNX Runtime are loaded; the C/C++ APIs are not used.
            excludes += listOf("**/libsherpa-onnx-c-api.so", "**/libsherpa-onnx-cxx-api.so")
            // Stored uncompressed and page-aligned: loaded straight from the APK.
            useLegacyPackaging = false
        }
    }

    // The desktop cleanup cases also run on the device (Android's own regex engine).
    sourceSets["androidTest"].assets.srcDir("src/test/resources")

    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    implementation(files(sherpaAar))
    // Unpacks the model archive (.tar.bz2) on the phone.
    implementation("org.apache.commons:commons-compress:1.27.1")
    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("junit:junit:4.13.2")
}
