package us.l20j45.mifamilia;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import androidx.annotation.Nullable;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import java.io.IOException;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.TimeUnit;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Conexión persistente al WebSocket de Mi Familia para mostrar notificaciones
 * nativas sin Firebase. El usuario ve una notificación fija mientras está activo.
 */
public class NativePushService extends Service {

    public static final String PREFS = "native_push";
    private static final String CHANNEL_SERVICE = "mi_familia_service";
    public static final String CHANNEL_ALERTS = "mi_familia_alertas";
    private static final int SERVICE_NOTIFICATION_ID = 7400;

    private static volatile boolean running = false;

    private OkHttpClient client;
    private WebSocket webSocket;
    private Handler handler;
    private boolean connecting = false;
    private long retryDelayMs = 3000;
    private int nextNotificationId = 7500;
    private String serverUrl = "";
    private String token = "";
    private int memberId = 0;
    private volatile boolean stopping = false;

    public static boolean isRunning() {
        return running;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        running = true;
        handler = new Handler(Looper.getMainLooper());
        client = new OkHttpClient.Builder()
                .connectTimeout(15, TimeUnit.SECONDS)
                .readTimeout(0, TimeUnit.MILLISECONDS)
                .pingInterval(30, TimeUnit.SECONDS)
                .build();
        createChannels();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        SharedPreferences prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!prefs.getBoolean("enabled", false)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        serverUrl = prefs.getString("serverUrl", "");
        token = prefs.getString("token", "");
        memberId = prefs.getInt("memberId", 0);
        if (serverUrl.isEmpty() || token.isEmpty() || memberId == 0) {
            stopSelf();
            return START_NOT_STICKY;
        }
        stopping = false;
        startForegroundCompat(serviceNotification());
        if (webSocket == null && !connecting) {
            connect();
        }
        return START_STICKY;
    }

    private void startForegroundCompat(Notification notification) {
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(
                    SERVICE_NOTIFICATION_ID,
                    notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING);
        } else {
            startForeground(SERVICE_NOTIFICATION_ID, notification);
        }
    }

    private Notification serviceNotification() {
        return new NotificationCompat.Builder(this, CHANNEL_SERVICE)
                .setSmallIcon(R.drawable.ic_stat_notify)
                .setContentTitle("Mi Familia conectada")
                .setContentText("Recibiendo avisos de la familia")
                .setOngoing(true)
                .setPriority(NotificationCompat.PRIORITY_LOW)
                .setCategory(NotificationCompat.CATEGORY_SERVICE)
                .setContentIntent(openAppIntent())
                .build();
    }

    /** Abre la app en la pantalla indicada (mifamilia://open/<ruta>) al tocar un aviso. */
    public static PendingIntent openRouteIntent(Context context, String route) {
        String safe = (route != null && route.matches("[a-z]+")) ? route : "dashboard";
        Intent intent = new Intent(context, MainActivity.class);
        intent.setAction(Intent.ACTION_VIEW);
        intent.setData(Uri.parse("mifamilia://open/" + safe));
        intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
        return PendingIntent.getActivity(context, safe.hashCode(), intent, flags);
    }

    private PendingIntent openAppIntent() {
        Intent intent = new Intent(this, MainActivity.class);
        intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
        return PendingIntent.getActivity(this, 0, intent, flags);
    }

    private void createChannels() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;
        NotificationChannel serviceChannel = new NotificationChannel(
                CHANNEL_SERVICE,
                "Conexión de Mi Familia",
                NotificationManager.IMPORTANCE_LOW);
        serviceChannel.setDescription("Aviso fijo mientras la app recibe notificaciones de la familia");
        serviceChannel.setShowBadge(false);
        nm.createNotificationChannel(serviceChannel);

        NotificationChannel alertsChannel = new NotificationChannel(
                CHANNEL_ALERTS,
                "Avisos de Mi Familia",
                NotificationManager.IMPORTANCE_HIGH);
        alertsChannel.setDescription("Mensajes, listas, gastos y recordatorios de la familia");
        nm.createNotificationChannel(alertsChannel);
    }

    private void connect() {
        if (stopping || connecting || webSocket != null) return;
        SharedPreferences prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!prefs.getBoolean("enabled", false)) return;
        connecting = true;
        try {
            String base = serverUrl.trim();
            while (base.endsWith("/")) base = base.substring(0, base.length() - 1);
            String wsBase;
            if (base.startsWith("https://")) {
                wsBase = "wss://" + base.substring(8);
            } else if (base.startsWith("http://")) {
                wsBase = "ws://" + base.substring(7);
            } else {
                wsBase = "ws://" + base;
            }
            String url = wsBase + "/api/ws?token="
                    + URLEncoder.encode(token, StandardCharsets.UTF_8.name());
            Request request = new Request.Builder().url(url).build();
            webSocket = client.newWebSocket(request, new WebSocketListener() {
                @Override
                public void onOpen(WebSocket ws, Response response) {
                    connecting = false;
                    retryDelayMs = 3000;
                }

                @Override
                public void onMessage(WebSocket ws, String text) {
                    handleMessage(text);
                }

                @Override
                public void onClosing(WebSocket ws, int code, String reason) {
                    ws.close(1000, null);
                    webSocket = null;
                    connecting = false;
                    scheduleReconnect();
                }

                @Override
                public void onClosed(WebSocket ws, int code, String reason) {
                    webSocket = null;
                    connecting = false;
                    scheduleReconnect();
                }

                @Override
                public void onFailure(WebSocket ws, Throwable t, @Nullable Response response) {
                    webSocket = null;
                    connecting = false;
                    scheduleReconnect();
                }
            });
        } catch (Exception e) {
            connecting = false;
            webSocket = null;
            scheduleReconnect();
        }
    }

    private void scheduleReconnect() {
        if (stopping || handler == null) return;
        SharedPreferences prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!prefs.getBoolean("enabled", false)) return;
        long delay = retryDelayMs;
        retryDelayMs = Math.min(retryDelayMs * 2, 30000);
        handler.removeCallbacksAndMessages(null);
        handler.postDelayed(() -> {
            if (stopping) return;
            String freshToken = getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("token", "");
            if (!freshToken.isEmpty()) token = freshToken;
            connect();
        }, delay);
    }

    private void handleMessage(String text) {
        try {
            JSONObject root = new JSONObject(text);
            if (!"notify".equals(root.optString("type"))) return;
            JSONObject payload = root.optJSONObject("payload");
            if (payload == null) return;
            JSONArray targets = payload.optJSONArray("targets");
            boolean mine = targets == null;
            if (targets != null) {
                for (int i = 0; i < targets.length(); i++) {
                    if (targets.optInt(i) == memberId) {
                        mine = true;
                        break;
                    }
                }
            }
            if (!mine) return;
            String title = payload.optString("title", "Mi Familia");
            String body = payload.optString("body", "");
            String route = payload.optString("route", "dashboard");
            showAlert(title, body, route);
        } catch (Exception ignored) {
            // mensaje irrelevante o malformado
        }
    }

    private void showAlert(String title, String body, String route) {
        Notification notification = new NotificationCompat.Builder(this, CHANNEL_ALERTS)
                .setSmallIcon(R.drawable.ic_stat_notify)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_MESSAGE)
                .setDefaults(NotificationCompat.DEFAULT_ALL)
                .setContentIntent(openRouteIntent(this, route))
                .build();
        try {
            NotificationManagerCompat.from(this).notify(nextNotificationId++, notification);
        } catch (SecurityException ignored) {
            // sin permiso POST_NOTIFICATIONS
        }
    }

    @Override
    public void onDestroy() {
        stopping = true;
        running = false;
        if (handler != null) handler.removeCallbacksAndMessages(null);
        if (webSocket != null) {
            try {
                webSocket.close(1000, "servicio detenido");
            } catch (Exception ignored) {
            }
            webSocket = null;
        }
        if (client != null) {
            client.dispatcher().executorService().shutdown();
            client.connectionPool().evictAll();
        }
        super.onDestroy();
    }

    @Nullable
    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
