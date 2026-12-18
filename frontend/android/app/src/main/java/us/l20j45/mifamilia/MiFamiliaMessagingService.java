package us.l20j45.mifamilia;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/** Recibe los avisos de Firebase Cloud Messaging y los muestra como notificación. */
public class MiFamiliaMessagingService extends FirebaseMessagingService {

    private static final AtomicInteger NOTE_ID = new AtomicInteger(7600);

    @Override
    public void onMessageReceived(RemoteMessage message) {
        Map<String, String> data = message.getData();
        String title = data.get("title");
        String body = data.get("body");
        RemoteMessage.Notification notif = message.getNotification();
        if ((title == null || title.isEmpty()) && notif != null) {
            title = notif.getTitle();
            if (body == null || body.isEmpty()) body = notif.getBody();
        }
        if (title == null || title.isEmpty()) title = "Mi Familia";
        if (body == null) body = "";
        ensureChannel();
        Intent intent = new Intent(this, MainActivity.class);
        intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
        PendingIntent pending = PendingIntent.getActivity(this, 0, intent, flags);
        Notification notification = new NotificationCompat.Builder(this, NativePushService.CHANNEL_ALERTS)
                .setSmallIcon(R.drawable.ic_stat_notify)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_MESSAGE)
                .setDefaults(NotificationCompat.DEFAULT_ALL)
                .setContentIntent(pending)
                .build();
        try {
            NotificationManagerCompat.from(this).notify(NOTE_ID.incrementAndGet(), notification);
        } catch (SecurityException ignored) {
            // falta permiso POST_NOTIFICATIONS
        }
    }

    @Override
    public void onNewToken(String token) {
        if (token == null || token.isEmpty()) return;
        getSharedPreferences(NativePushService.PREFS, Context.MODE_PRIVATE)
                .edit()
                .putString("fcm_token", token)
                .apply();
    }

    private void ensureChannel() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;
        if (nm.getNotificationChannel(NativePushService.CHANNEL_ALERTS) == null) {
            NotificationChannel alerts = new NotificationChannel(
                    NativePushService.CHANNEL_ALERTS,
                    "Avisos de Mi Familia",
                    NotificationManager.IMPORTANCE_HIGH);
            alerts.setDescription("Mensajes, listas, gastos y recordatorios de la familia");
            nm.createNotificationChannel(alerts);
        }
    }
}
