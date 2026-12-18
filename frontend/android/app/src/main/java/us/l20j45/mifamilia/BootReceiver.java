package us.l20j45.mifamilia;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

/** Reanuda el servicio de notificaciones tras reiniciar el teléfono si estaba activo. */
public class BootReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        SharedPreferences prefs = context.getSharedPreferences(NativePushService.PREFS, Context.MODE_PRIVATE);
        if (!prefs.getBoolean("enabled", false)) return;
        if (prefs.getString("token", "").isEmpty()
                || prefs.getString("serverUrl", "").isEmpty()
                || prefs.getInt("memberId", 0) == 0) {
            return;
        }
        Intent service = new Intent(context, NativePushService.class);
        if (Build.VERSION.SDK_INT >= 26) {
            context.startForegroundService(service);
        } else {
            context.startService(service);
        }
    }
}
