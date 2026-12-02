package net.seisstation.android

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import net.seisstation.core.AlertRules
import net.seisstation.core.Detection
import net.seisstation.core.Geo
import net.seisstation.core.Http
import net.seisstation.core.Quake
import net.seisstation.core.Usgs
import java.util.concurrent.TimeUnit

object Alerts {
    private const val CHANNEL = "quakes"
    private const val WORK = "quake-check"
    private const val LOCAL = "detections"

    fun createChannel(context: Context) {
        val channel = NotificationChannel(CHANNEL, context.getString(R.string.channel_quakes),
            NotificationManager.IMPORTANCE_HIGH)
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(channel)
        manager.createNotificationChannel(NotificationChannel(LOCAL, "Detections on your Shake",
            NotificationManager.IMPORTANCE_HIGH))
    }

    /** Tells you that your own Shake detected something. It is not a confirmed earthquake. */
    fun local(context: Context, detection: Detection) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (!manager.areNotificationsEnabled()) return
        val open = PendingIntent.getActivity(
            context, 1, Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val notification = Notification.Builder(context, LOCAL)
            .setSmallIcon(R.drawable.ic_alert)
            .setContentTitle("Detection on your Shake")
            .setContentText("%s, STA/LTA %.1f. Not a confirmed earthquake.".format(detection.nslc, detection.peakRatio))
            .setWhen((detection.start * 1000).toLong())
            .setShowWhen(true)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        manager.notify(("detection" + detection.id).hashCode(), notification)
    }

    /** Checks about every 15 minutes while the app is closed; Android may delay it further. */
    fun schedule(context: Context, on: Boolean) {
        val work = WorkManager.getInstance(context)
        if (!on) {
            work.cancelUniqueWork(WORK)
            return
        }
        val request = PeriodicWorkRequestBuilder<QuakeWorker>(15, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        work.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, request)
    }

    /** Starts over, so turning alerts on does not announce old earthquakes. */
    fun forget(context: Context) {
        context.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().clear().apply()
    }

    /** Posts a notification for each new earthquake that passes the rules, and returns them. */
    @Synchronized
    fun check(context: Context, quakes: List<Quake>, settings: Settings): List<Quake> {
        if (!settings.alertsOn) return emptyList()
        val prefs = context.getSharedPreferences("alerts", Context.MODE_PRIVATE)
        val seen = prefs.getStringSet("seen", null)?.toSet()
        val rules = AlertRules(settings.alertNearby, settings.radiusKm, settings.alertWorld)
        val (fresh, remember) = rules.select(quakes, seen, settings.home, System.currentTimeMillis() / 1000.0)
        prefs.edit().putStringSet("seen", remember).apply()
        fresh.take(5).forEach { post(context, it, settings) }
        return fresh
    }

    private fun post(context: Context, quake: Quake, settings: Settings) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (!manager.areNotificationsEnabled()) return
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val distance = settings.home?.let {
            Geo.distanceKm(it.latitude, it.longitude, quake.latitude, quake.longitude)
        }
        val text = quake.place + (distance?.let { " · %.0f km away".format(it) } ?: "")
        val notification = Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_alert)
            .setContentTitle("M %.1f earthquake (USGS)".format(quake.magnitude))
            .setContentText(text)
            .setWhen((quake.time * 1000).toLong())
            .setShowWhen(true)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        manager.notify(quake.id.hashCode(), notification)
    }
}

class QuakeWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        try {
            Alerts.check(applicationContext, Usgs.parse(Http.get(Usgs.DAY_FEED)), Settings.load(applicationContext))
        } catch (_: Exception) {
            // the next run tries again
        }
        Result.success()
    }
}
