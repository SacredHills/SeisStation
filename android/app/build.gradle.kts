plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// the maps are shared with the desktop program
val mapAssets = layout.buildDirectory.dir("generated/maps")
val copyMaps = tasks.register<Sync>("copyMaps") {
    from(rootProject.file("../assets/maps")) {
        include("world_countries_50m.geojson", "detail.json", "faults.geojson")
    }
    into(mapAssets.map { it.dir("maps") })
}

android {
    namespace = "net.seisstation.android"
    compileSdk = 37

    defaultConfig {
        applicationId = "net.seisstation.android"
        minSdk = 26
        targetSdk = 36
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "0.1." + (System.getenv("GITHUB_RUN_NUMBER") ?: "0")
    }
    // the same program twice: for phones and tablets, and for Android TV, Fire TV and NVIDIA Shield
    flavorDimensions += "device"
    productFlavors {
        create("phone") {
            dimension = "device"
            buildConfigField("boolean", "TV", "false")
        }
        create("tv") {
            dimension = "device"
            applicationIdSuffix = ".tv"
            versionNameSuffix = "-tv"
            buildConfigField("boolean", "TV", "true")
        }
    }
    buildTypes {
        release {
            // for installing by hand; a store release would need a private signing key
            signingConfig = signingConfigs.getByName("debug")
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    sourceSets.getByName("main") { assets.srcDir(mapAssets.get().asFile) }
}

tasks.named("preBuild") { dependsOn(copyMaps) }

dependencies {
    implementation(project(":core"))
    val compose = platform("androidx.compose:compose-bom:2026.09.00")
    implementation(compose)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.work:work-runtime-ktx:2.10.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
}
