package net.seisstation.android

import android.app.Application

class SeisApp : Application() {
    lateinit var engine: Engine
        private set

    override fun onCreate() {
        super.onCreate()
        engine = Engine(this)
        engine.logbook.open()
        Alerts.createChannel(this)
        Alerts.schedule(this, engine.settings.value.alertsOn)
    }
}
